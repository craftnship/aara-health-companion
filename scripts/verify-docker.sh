#!/usr/bin/env bash
# Live no-key verification of `docker compose up` for Aara.
# Usage: scripts/verify-docker.sh            (host port 3000)
#        AARA_PORT=3300 scripts/verify-docker.sh
# Uses its own compose project and removes only its own containers/volume afterwards.
set -euo pipefail
cd "$(dirname "$0")/.."

PROJECT="${VERIFY_PROJECT:-aara-verify}"
export AARA_PORT="${AARA_PORT:-3000}"
BASE="http://localhost:${AARA_PORT}"
compose() { env -u GEMINI_API_KEY docker compose -p "$PROJECT" "$@"; }   # prove it works with no key set
pass() { echo "  ✔ $*"; }
fail() { echo "  ✖ $*"; compose ps || true; compose logs --tail=80 || true; exit 1; }
cleanup() { compose down -v --remove-orphans >/dev/null 2>&1 || true; }
trap cleanup EXIT

[ -f .env ] && echo "note: a .env file exists; compose may read it (verification still unsets GEMINI_API_KEY)"

echo "== Starting Aara (project=$PROJECT, port=$AARA_PORT, no .env/API key required)"
compose up -d --build --wait --wait-timeout 240 || fail "containers did not become healthy"
pass "backend and frontend containers healthy"

get()  { curl -fsS --max-time 10 "$BASE$1"; }
ask()  { curl -fsS --max-time 10 -X POST "$BASE/api/ask" -H 'Content-Type: application/json' -d "$1"; }
field() { python3 -c "import sys,json; d=json.load(sys.stdin); print(d$1)"; }

echo "== Frontend on configured port $AARA_PORT"
get / | grep -q '<div id="root">' && pass "GET / serves the Aara app" || fail "frontend page"
[ "$(get /healthz)" = "ok" ] && pass "GET /healthz -> ok" || fail "nginx /healthz"

echo "== Backend health through the frontend proxy"
H=$(get /api/health)
[ "$(echo "$H" | field "['status']")" = "ok" ] || fail "health status: $H"
[ "$(echo "$H" | field "['database']")" = "ready" ] || fail "database not ready: $H"
[ "$(echo "$H" | field "['api_key_required']")" = "False" ] || fail "api key required?: $H"
[ "$(echo "$H" | field "['demoData']['medications']")" = "3" ] || fail "demo data: $H"
pass "/api/health: ok, database ready, 3 synthetic medications, api_key_required=false"
F=$(get /api/features)
echo "$F" | field "['features']['ai_language_assistant']['message']" | grep -q "GEMINI_API_KEY not set" \
  && pass "/api/features: optional AI integration reported as not configured" || fail "features: $F"

echo "== No-key medication workflow"
M=$(ask '{"text":"என் அடுத்த மாத்திரை எப்போ?","language":"ta-IN"}')
[ "$(echo "$M" | field "['intent']")" = "next_medication" ] || fail "medication intent: $M"
echo "$M" | field "['reply']" | grep -q "வணக்கம் மீனாட்சி அம்மா" && pass "friendly Tamil medication answer" || fail "medication reply"
MID=$(echo "$M" | field "['medicine_id']")
curl -fsS --max-time 10 -X POST "$BASE/api/confirm" -H 'Content-Type: application/json' \
  -d "{\"medicine_id\":\"$MID\",\"explicitly_confirmed\":true}" | grep -q confirmed_by_patient && pass "dose confirmation saved ($MID)" || fail "confirm"

echo "== Ask Aara chat (/api/chat, local provider, no key)"
F2=$(get /api/features)
[ "$(echo "$F2" | field "['assistant']['provider']")" = "local" ] && pass "/api/features: assistant provider is local (external AI off)" || fail "provider: $F2"
chat() { curl -fsS --max-time 10 -X POST "$BASE/api/chat" -H 'Content-Type: application/json' -d "$1"; }
C1=$(chat '{"message":"When should I take Metformin?","language":"en-IN"}')
CHAT_ID=$(echo "$C1" | field "['conversation_id']")
[ "$(echo "$C1" | field "['intent']")" = "MEDICINE_INFORMATION" ] && [ "$(echo "$C1" | field "['provider_used']")" = "local" ] \
  && pass "/api/chat answers a medicine question locally" || fail "chat 1: $C1"
C2=$(chat "{\"message\":\"When was that changed?\",\"language\":\"en-IN\",\"conversation_id\":\"$CHAT_ID\"}")
[ "$(echo "$C2" | field "['intent']")" = "MEDICATION_HISTORY" ] && echo "$C2" | field "['answer']" | grep -q "Metformin" \
  && pass "follow-up 'When was that changed?' resolved to Metformin" || fail "chat 2: $C2"
[ "$(get /api/chat/$CHAT_ID | field "['turns'].__len__()")" = "4" ] && pass "chat session restorable (4 turns)" || fail "chat session"
curl -fsS --max-time 10 -X POST "$BASE/api/chat/$CHAT_ID/reset" | grep -q '"removed":true' && pass "chat session reset" || fail "chat reset"

echo "== No-key symptom conversation"
S1=$(ask '{"text":"எனக்கு லைட்டா தல சுத்துற மாதிரி இருக்கு","language":"ta-IN"}')
CID=$(echo "$S1" | field "['conversationId']")
[ "$(echo "$S1" | field "['questionType']")" = "onset" ] || fail "symptom start: $S1"
pass "dizziness conversation started ($CID)"
S2=$(ask "{\"text\":\"அரை மணி நேரமா\",\"language\":\"ta-IN\",\"conversationId\":\"$CID\"}")
[ "$(echo "$S2" | field "['questionType']")" = "red_flags" ] && pass "context kept: warning-sign question asked" || fail "turn 2: $S2"
S3=$(ask "{\"text\":\"இல்லை\",\"language\":\"ta-IN\",\"conversationId\":\"$CID\"}")
[ "$(echo "$S3" | field "['questionType']")" = "save_summary" ] && pass "guidance given, summary offered" || fail "turn 3: $S3"
E=$(ask '{"text":"நெஞ்சு வலிக்குது","language":"ta-IN"}')
[ "$(echo "$E" | field "['safetyLevel']")" = "urgent" ] && pass "emergency warning sign escalated" || fail "emergency: $E"

echo "== Persistence across backend restart"
compose restart backend >/dev/null && compose up -d --wait --wait-timeout 120 >/dev/null
get /api/medications | field "[\"medications\"]" | grep -q "'confirmed_at': '" && pass "confirmation persisted in SQLite volume" || fail "persistence"

echo "== Secrets"
compose logs 2>&1 | grep -qiE "sk-[a-z0-9]|api_key=[^ns]" && fail "possible secret in logs" || pass "no secret values in container logs"

echo "ALL DOCKER CHECKS PASSED"
