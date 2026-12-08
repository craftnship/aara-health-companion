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
cleanup() { docker rm -f "${PROJECT}-hosted-check" >/dev/null 2>&1 || true; compose down -v --remove-orphans >/dev/null 2>&1 || true; }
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

echo "== Prescription intelligence (bundled synthetic PDF, local extraction, no key)"
py() { python3 -c "import sys,json; d=json.load(sys.stdin); $1"; }
api() { curl -fsS --max-time 20 -X "$1" "$BASE$2" -H 'Content-Type: application/json' ${3:+-d "$3"}; }
RX=$(api POST /api/prescriptions/sample)
RID=$(echo "$RX" | field "['prescription']['id']")
[ "$(echo "$RX" | field "['prescription']['extraction']['status']")" = "extracted" ] && [ "$(echo "$RX" | field "['prescription']['extraction']['method']")" = "pdf-text" ] \
  && pass "sample PDF read locally (pypdf) inside the container" || fail "sample extraction: $RX"
[ "$(echo "$RX" | py "print(','.join(f\"{i['name']}@{i['time']}\" for i in d['prescription']['items']))")" = "Metformin@20:30,Amlodipine@08:00,Pantoprazole@None" ] \
  && pass "candidates match the document; illegible Pantoprazole time left empty" || fail "candidates: $RX"
item() { echo "$RX" | py "print(next(i['id'] for i in d['prescription']['items'] if i['name']=='$1'))"; }
MET=$(item Metformin); AML=$(item Amlodipine); PAN=$(item Pantoprazole)
D=$(api PUT "/api/prescriptions/$RID/items/$PAN" '{"time":"21:00"}')
[ "$(echo "$D" | py "i=next(x for x in d['items'] if x['name']=='Pantoprazole'); print(i['time'], i['extracted']['time'], i['correctedFields'], i['openFlags'])")" = "21:00 None ['time'] []" ] \
  && pass "patient correction recorded separately from the extracted value" || fail "correction: $D"
for I in $MET $AML $PAN; do D=$(api PUT "/api/prescriptions/$RID/items/$I" '{"decision":"accepted"}'); done
TOKEN=$(echo "$D" | field "['plan']['planToken']")
[ "$(echo "$D" | py "print(sorted((c['name'], c['kinds'][0]) for c in d['plan']['classifications']))")" = "[('Amlodipine', 'unchanged'), ('Metformin', 'changed_timing'), ('Pantoprazole', 'new')]" ] \
  && pass "reconciliation classified (changed timing / unchanged / new)" || fail "plan: $D"
curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/api/prescriptions/$RID/activate" -H 'Content-Type: application/json' \
  -d "{\"confirm\":true,\"planToken\":\"$TOKEN\"}" | grep -q 400 && pass "activation refused without the clinician acknowledgement" || fail "ack not required"
ACT="{\"confirm\":true,\"planToken\":\"$TOKEN\",\"acknowledgeClinicianConfirmation\":true}"
A1=$(api POST "/api/prescriptions/$RID/activate" "$ACT"); A2=$(api POST "/api/prescriptions/$RID/activate" "$ACT")
[ "$(echo "$A1" | field "['result']['alreadyActivated']")" = "False" ] && [ "$(echo "$A2" | field "['result']['alreadyActivated']")" = "True" ] \
  && pass "explicit confirmation applied once; repeated activation is a no-op" || fail "activation: $A1 / $A2"
[ "$(get /api/medications | py "m={x['id']:x for x in d['medications']}; print(m['metformin']['time'], m['atorvastatin']['status'], any(x['name']=='Pantoprazole' and x['time']=='21:00' for x in d['medications']))")" = "20:30 active True" ] \
  && pass "schedule updated (Metformin 20:30, Pantoprazole added); omitted Atorvastatin still active" || fail "schedule"
[ "$(get /api/medications/history | py "print(sorted(h['change'] for h in d['history']), all(h['prescriptionId']=='$RID' for h in d['history']))")" = "['added', 'updated'] True" ] \
  && pass "history recorded once per change, linked to the source prescription" || fail "history"
C3=$(chat '{"message":"When should I take Metformin?","language":"en-IN"}')
C4=$(chat "{\"message\":\"When was that changed?\",\"language\":\"en-IN\",\"conversation_id\":\"$(echo "$C3" | field "['conversation_id']")\"}")
echo "$C3" | grep -q "20:30" && echo "$C4" | grep -q "Synthetic sample prescription (PDF)" && pass "chat answers from the updated record and its source" || fail "chat: $C3 / $C4"
REF=$(chat '{"message":"What are the side effects of Metformin?","language":"en-IN"}')
echo "$REF" | grep -q "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=" && echo "$REF" | grep -q "cannot show whether Metformin caused" \
  && pass "side-effect answer is source-linked (DailyMed) with no causation claim" || fail "reference: $REF"
SUM=$(get /api/consultation-summary | field "['text']")
echo "$SUM" | grep -q "Metformin 500 mg at 20:30" && echo "$SUM" | grep -q "Pantoprazole 40 mg at 21:00" && echo "$SUM" | grep -q "Synthetic sample prescription (PDF)" \
  && pass "consultation summary includes the updated medicines and source" || fail "summary: $SUM"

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
[ "$(get /api/medications | py "print({x['id']:x['time'] for x in d['medications']}['metformin'])")" = "20:30" ] && \
  [ "$(get /api/prescriptions | field "['prescriptions'][0]['status']")" = "activated" ] && pass "confirmed prescription and updated schedule persisted" || fail "rx persistence"

echo "== Hosted demo restrictions (same image, temporary container in hosted mode)"
HOSTED_NAME="${PROJECT}-hosted-check"
docker run -d --rm --name "$HOSTED_NAME" -e AARA_HOSTED_DEMO=1 -p 127.0.0.1:8011:8000 "${PROJECT}-backend" >/dev/null || fail "hosted container"
for _ in $(seq 1 60); do curl -fsS http://127.0.0.1:8011/api/health >/dev/null 2>&1 && break; sleep 1; done
H=http://127.0.0.1:8011
[ "$(curl -fsS $H/api/features | py "print(d['deployment']['hostedDemo'], d['deployment']['uploadsEnabled'], d['assistant']['provider'])")" = "True False local" ] \
  && pass "hosted mode: uploads off, external AI off" || fail "hosted features"
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST "$H/api/prescriptions/upload?filename=rx.pdf" -H 'Content-Type: application/pdf' --data-binary '%PDF-1.4')" = "403" ] \
  && pass "hosted mode: arbitrary uploads rejected (403)" || fail "hosted upload not blocked"
[ "$(curl -fsS -X POST $H/api/prescriptions/sample | field "['prescription']['extraction']['status']")" = "extracted" ] \
  && pass "hosted mode: bundled sample still extracted" || fail "hosted sample"
docker rm -f "$HOSTED_NAME" >/dev/null 2>&1 || true

echo "== Secrets"
compose logs 2>&1 | grep -qiE "sk-[a-z0-9]|api_key=[^ns]" && fail "possible secret in logs" || pass "no secret values in container logs"

echo "ALL DOCKER CHECKS PASSED"
