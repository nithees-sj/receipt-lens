#!/usr/bin/env bash
# Serves the app for the end-to-end tests: a fresh local backend, then the production build of the
# website pointed at it, served with the Content-Security-Policy CloudFront will send.
# Ports differ from `make dev`, so both can run at once.
set -euo pipefail
cd "$(dirname "$0")/../.."

API_PORT=5201
MOTO_PORT=5301
WEB_PORT=4174

# Reads take 3 seconds, like a real model, so "still reading" states can be seen and tested.
# Guest limits are raised because every test starts its own guest session from one address.
FAKE_READER_MODE=slow api/.venv/bin/python -m receipt_lens.local.server \
  --port "$API_PORT" --moto-port "$MOTO_PORT" --web-origin "http://127.0.0.1:$WEB_PORT" \
  --env-file web/.env.e2e.local \
  --set guests_per_ip_per_hour=1000 --set guests_per_hour=1000 --set guests_per_day=1000 &
children=("$!")
stop() {
  kill "${children[@]}" 2>/dev/null || true
}
trap stop EXIT
trap 'exit 143' INT TERM

for _ in $(seq 60); do
  curl -sf "http://127.0.0.1:$API_PORT/api/health" >/dev/null && break
  sleep 0.5
done

export API_TARGET="http://127.0.0.1:$API_PORT"
npm run build --workspace web -- --mode e2e --logLevel warn
# In the background and waited for, so a stop signal reaches this script at once.
(cd web && exec ../node_modules/.bin/vite preview --mode e2e --host 127.0.0.1 --port "$WEB_PORT") &
children+=("$!")
wait "$!"
