#!/usr/bin/env bash
# The 65 scripted calls (tests/live) as text, on the lab's images and the demo's engine. Run in WSL as root, with the lab up:
#   bash tests/v2s/eval65.sh [scenario ids]
# Uses its own two databases and two containers of the project vocura-v2s, and removes them. Local model only.
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"; OUT="$R/.runtime/v2s/eval65"; mkdir -p "$OUT"
dc() { docker compose -p vocura-v2s --project-directory "$R" --env-file /root/vocura-v2s.env -f "$R/compose.yaml" -f "$R/tests/v2s/compose.v2s.yaml" "$@"; }
exec 8>/tmp/v2s-full.lock 9>/tmp/v2s-gpu.lock; flock -n 8 && flock -n 9 || { echo "The lab is busy. Try again later."; exit 75; }
down() {
  docker rm -f vocura-v2s-eval-api vocura-v2s-eval-hospital >/dev/null 2>&1 || true
  for name in vocura_eval hospital_eval; do dc exec -T db dropdb -U postgres --if-exists "$name" </dev/null >/dev/null 2>&1 || true; done
}
up() { for _ in $(seq 90); do docker logs "$1" 2>&1 | grep -q "startup complete" && return; sleep 1; done; docker logs "$1" 2>&1 | tail -15; exit 1; }
down; trap down EXIT
dc exec -T db createdb -U postgres -O vocura_app vocura_eval </dev/null
dc exec -T db createdb -U postgres -O hospital_app hospital_eval </dev/null
dc run -d --no-deps --name vocura-v2s-eval-hospital -e HOSPITAL_DB=hospital_eval hospital </dev/null >/dev/null
up vocura-v2s-eval-hospital
dc run -d --no-deps --name vocura-v2s-eval-api -e PGDATABASE=vocura_eval -e V2S_ENGINE=event -e V2S_NATURAL_REPLIES=1 \
  -e HOSPITAL_SYSTEM_URL=http://vocura-v2s-eval-hospital:8100 -e HOSPITAL_PGUSER=hospital_app \
  -e HOSPITAL_PGPASSWORD="$(sed -n 's/^HOSPITAL_DB_PASSWORD=//p' /root/vocura-v2s.env)" api </dev/null >/dev/null
up vocura-v2s-eval-api
docker cp "$R/tests/live/." vocura-v2s-eval-api:/tmp/eval >/dev/null
E="docker exec -w /tmp/eval vocura-v2s-eval-api python -B run_eval.py"
$E plan --hospital-db hospital_eval --out /tmp/eval/plan.json
$E run --hospital-db hospital_eval --plan /tmp/eval/plan.json --receipts --out /tmp/eval/results.json ${1:+--only "$@"}
$E report --results /tmp/eval/results.json --out /tmp/eval/report.md
for f in plan.json results.json report.md; do docker cp "vocura-v2s-eval-api:/tmp/eval/$f" "$OUT/$f" >/dev/null; done
echo "Results: $OUT"
