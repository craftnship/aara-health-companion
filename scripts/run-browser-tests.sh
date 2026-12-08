#!/usr/bin/env bash
# Run Aara's browser regression tests against a production build, with no API key and no .env.
#
#   scripts/run-browser-tests.sh            # hosted-demo mode (as on Vercel: per-visitor sessions, uploads off)
#   AARA_E2E_HOSTED=0 scripts/run-browser-tests.sh   # Docker/local mode
#
# Needs: python3, Node.js/npm, and the backend virtualenv (backend/.venv with backend/requirements.txt installed).
# Creates e2e/.venv with Playwright (pinned in e2e/requirements.txt) and downloads headless Chromium on first run.
# Ports: backend 8000 (the Vite preview proxy target), frontend preview 3100. The script refuses to start if either
# port is busy and only stops the processes it started. Evidence: e2e/evidence/ (screenshots + results.json).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
E2E="$ROOT/e2e"
WORK="$(mktemp -d)"
EVIDENCE="${AARA_E2E_EVIDENCE:-$E2E/evidence}"
PIDS=()
# Stop only what this script started, and WAIT for it to exit so its ports are free when the script returns
# (a following run, e.g. the next CI step, would otherwise find port 8000 still bound).
cleanup() {
  for p in "${PIDS[@]:-}"; do [ -n "$p" ] && kill "$p" 2>/dev/null || true; done
  for p in "${PIDS[@]:-}"; do [ -n "$p" ] && wait "$p" 2>/dev/null || true; done
  rm -rf "$WORK" 2>/dev/null || true
}
trap cleanup EXIT

# Refuse to run if another process holds a port; allow a just-stopped server a few seconds to release it.
for port in 8000 3100; do
  for attempt in $(seq 1 15); do
    (exec 3<>/dev/tcp/127.0.0.1/$port) 2>/dev/null || break
    [ "$attempt" = 15 ] && { echo "Port $port is already in use; stop that process first." >&2; exit 2; }
    sleep 1
  done
done

if [ ! -x "$E2E/.venv/bin/python" ]; then
  python3 -m venv "$E2E/.venv"
  "$E2E/.venv/bin/pip" install -q -r "$E2E/requirements.txt"
fi
# CI runners also need Chromium's system libraries.
if [ -n "${CI:-}" ]; then "$E2E/.venv/bin/python" -m playwright install --with-deps chromium >/dev/null
else "$E2E/.venv/bin/python" -m playwright install chromium >/dev/null; fi

if [ ! -x "$ROOT/backend/.venv/bin/uvicorn" ]; then
  python3 -m venv "$ROOT/backend/.venv"
  "$ROOT/backend/.venv/bin/pip" install -q -r "$ROOT/backend/requirements.txt"
fi

(cd "$ROOT/frontend" && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run build >/dev/null)

HOSTED="${AARA_E2E_HOSTED:-1}"
(cd "$ROOT/backend" && exec env -u GEMINI_API_KEY -u AARA_AI_PROVIDER AARA_HOSTED_DEMO="$HOSTED" \
   AARA_DEMO_SESSION_DIR="$WORK/sessions" AARA_DB_PATH="$WORK/aara.db" \
   .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 >"$WORK/backend.log" 2>&1) & PIDS+=($!)
# exec: $! is the server process itself, so cleanup stops exactly what this script started.
(cd "$ROOT/frontend" && exec node node_modules/.bin/vite preview --host 127.0.0.1 --port 3100 --strictPort >"$WORK/frontend.log" 2>&1) & PIDS+=($!)

for _ in $(seq 1 60); do
  curl -fsS http://127.0.0.1:3100/api/health >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS http://127.0.0.1:3100/api/health >/dev/null || { echo "App did not start"; cat "$WORK/backend.log"; exit 1; }

echo "== Browser tests (hosted demo mode: $HOSTED; no API key)"
set +e
"$E2E/.venv/bin/python" "$E2E/browser_tests.py" --base-url http://127.0.0.1:3100 --evidence "$EVIDENCE" "$@"
status=$?
set -e
if grep -qiE "traceback|GEMINI_API_KEY=[^n]" "$WORK/backend.log"; then echo "Backend log contains errors:"; cat "$WORK/backend.log"; status=1; fi
exit $status
