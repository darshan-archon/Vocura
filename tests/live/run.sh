#!/usr/bin/env bash
# Run the live evaluation on a throwaway copy of the stack, leaving your own data untouched.
#
#   tests/live/run.sh text          every scenario as text (no speech credits used)
#   tests/live/run.sh speech        every caller line spoken (Sarvam TTS) and heard back (Sarvam STT) first
#   tests/live/run.sh keep ...      as above, but leave the evaluation containers and databases up afterwards
#
# Speech is only bought once: lines already in tests/live/out/heard.json with the same wording are not spoken again.
# REUSE_TTS=1 reuses tests/live/out/tts.json (the speech synthesis timings) instead of measuring them again.
#
# Needs the normal stack running (docker compose up -d). It makes two fresh databases (vocura_eval, hospital_eval),
# a fresh hospital (same fixed seed as a new install) and a second API connected to it, both on the compose network
# without the service names, so the running app never talks to them. Results land in tests/live/out/.
set -euo pipefail
cd "$(dirname "$0")/../.."
KEEP=0; [ "${1:-}" = keep ] && { KEEP=1; shift; }
MODE=${1:-text}
OUT=tests/live/out; mkdir -p "$OUT"
export MSYS_NO_PATHCONV=1

teardown() {
  docker stop vocura-eval-api vocura-eval-hospital >/dev/null 2>&1 || true
  docker compose exec -T db sh -c 'dropdb -U postgres --if-exists vocura_eval; dropdb -U postgres --if-exists hospital_eval' >/dev/null 2>&1 || true
}
teardown
[ $KEEP = 1 ] || trap teardown EXIT
docker compose build api hospital >/dev/null
docker compose exec -T db createdb -U postgres -O vocura_app vocura_eval
docker compose exec -T db createdb -U postgres -O hospital_app hospital_eval
docker compose run -d --rm --name vocura-eval-hospital -e HOSPITAL_DB=hospital_eval hospital >/dev/null
until docker logs vocura-eval-hospital 2>&1 | grep -q "startup complete"; do sleep 1; done
docker compose run -d --rm --no-deps --name vocura-eval-api -e PGDATABASE=vocura_eval \
  -e HOSPITAL_SYSTEM_URL=http://vocura-eval-hospital:8100 tools -m uvicorn main:app --host 0.0.0.0 --port 8000 >/dev/null
until docker logs vocura-eval-api 2>&1 | grep -q "startup complete"; do sleep 1; done
docker cp tests/live/. vocura-eval-api:/eval
docker exec -w /eval vocura-eval-api python run_eval.py plan --hospital-db hospital_eval --out /eval/plan.json
docker cp vocura-eval-api:/eval/plan.json "$OUT/plan.json"

HEARD=""
if [ "$MODE" = speech ]; then
  docker compose cp tests/live/speech.py voice:/tmp/speech.py
  docker compose cp "$OUT/plan.json" voice:/tmp/plan.json
  [ -f "$OUT/heard.json" ] && docker compose cp "$OUT/heard.json" voice:/tmp/heard.json
  docker compose exec -T voice python /tmp/speech.py lines /tmp/plan.json /tmp/heard.json
  docker compose cp voice:/tmp/heard.json "$OUT/heard.json"
  docker cp "$OUT/heard.json" vocura-eval-api:/eval/heard.json
  HEARD="--transcripts /eval/heard.json"
fi
docker exec -w /eval vocura-eval-api python run_eval.py run --hospital-db hospital_eval --plan /eval/plan.json $HEARD \
  --out /eval/results-$MODE.json
docker cp vocura-eval-api:/eval/results-$MODE.json "$OUT/results-$MODE.json"
if [ "$MODE" = speech ]; then
  if [ "${REUSE_TTS:-0}" != 1 ] || [ ! -f "$OUT/tts.json" ]; then
    docker compose cp "$OUT/results-$MODE.json" voice:/tmp/results.json
    docker compose exec -T voice python /tmp/speech.py tts /tmp/results.json /tmp/tts.json --sample 40
    docker compose cp voice:/tmp/tts.json "$OUT/tts.json"
  fi
  docker cp "$OUT/tts.json" vocura-eval-api:/eval/tts.json
  docker exec -w /eval vocura-eval-api python run_eval.py report --results /eval/results-$MODE.json \
    --speech /eval/heard.json --tts /eval/tts.json --out /eval/report-$MODE.md
else
  docker exec -w /eval vocura-eval-api python run_eval.py report --results /eval/results-$MODE.json --out /eval/report-$MODE.md
fi
docker cp vocura-eval-api:/eval/report-$MODE.md "$OUT/report-$MODE.md"
