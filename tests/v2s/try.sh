#!/usr/bin/env bash
# Quick checks of the working tree inside the running lab. Builds, starts and stops nothing. Run in WSL as root:
#   bash tests/v2s/try.sh <lane> api   test_module[.Class[.test]] ...
#   bash tests/v2s/try.sh <lane> voice test_module ...
#   bash tests/v2s/try.sh <lane> bench [run.py options]    # --mode real and record wait for the GPU
# A lane is a short name of your own (m6, m7). Each lane has its own copy of the source in the container.
# This is for work in progress. Only `v2s.sh build`, `test all` and `release` prove a release.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SPEECH_DIR=/mnt/g/Vocura-local/Vocura/.runtime/speech-models
API=vocura-v2s-api-1
# These look at locks or connections of the whole database server, so they cannot run beside other lanes.
ALONE=" test_audit test_booking_outcomes test_day_wait test_model_pipeline "

LANE="${1:-}" KIND="${2:-}"
[[ "$LANE" =~ ^[a-z0-9]{1,8}$ && "$KIND" =~ ^(api|voice|bench)$ ]] || { sed -n 2,7p "$0"; exit 2; }
shift 2
for word in "$@"; do
  [[ "$word" =~ ^[A-Za-z0-9_.-]+$ ]] || { echo "Refused argument: $word"; exit 2; }
done

busy() { echo "BUSY: $1 Go on with other work, then try again."; exit 75; }
exec 7>"/tmp/v2s-try-$LANE.lock" 8>/tmp/v2s-full.lock 9>/tmp/v2s-gpu.lock
exec 6>/tmp/v2s-gate.lock   # a waiting full run holds this, so new quick tests queue behind it
flock -w 500 7 || busy "this lane is already running something."
flock -w 1200 6 || busy "a full run is waiting for the lab."
flock -s -w 1200 8 || busy "a full run is using the lab."
exec 6>&-

copy() {   # copy <source> <directory in the API container>
  docker exec "$API" rm -rf "$2" && docker exec "$API" mkdir -p "$2" \
    && tar -C "$1" --exclude=__pycache__ --exclude='locked*' -cf - . | docker exec -i "$API" tar -xf - -C "$2"
}

DIR="/tmp/try-$LANE"
case "$KIND" in
  api)
    [[ $# -gt 0 ]] || { echo "Name the test modules."; exit 2; }
    for word in "$@"; do
      [[ "$ALONE" != *" ${word%%.*} "* ]] || { echo "${word%%.*} only runs in v2s.sh test api."; exit 2; }
    done
    copy "$ROOT/services/api" "$DIR" || exit 1
    # As in the full run: tests of the event engine choose it themselves.
    docker exec -w "$DIR" -e V2S_ENGINE=legacy -e V2S_NATURAL_REPLIES=0 -e MAX_ACTIVE_CALLS=500 -e MAX_CALLS_PER_MINUTE=500 "$API" \
      timeout 540 python -B -W ignore -m unittest "$@" 2>&1 | tail -n 200 ;;
  voice)
    [[ $# -gt 0 ]] || { echo "Name the test modules."; exit 2; }
    docker run --rm --network none -v "$ROOT/services/voice:/app:ro" -v "$SPEECH_DIR:/models:ro" \
      -e SPEECH_MODELS=/models -e SERVICE_TOKEN=test -e LIVEKIT_API_KEY=test \
      -e LIVEKIT_API_SECRET=testtesttesttesttesttesttesttest -e LIVEKIT_URL=ws://127.0.0.1:7880 \
      vocura-v2s-voice timeout 540 python -B -W ignore -m unittest "$@" 2>&1 | tail -n 200 ;;
  bench)
    [[ " $* " != *" locked "* && " $* " != *" --final "* ]] || { echo "The locked set is not for tuning."; exit 2; }
    if [[ " $* " == *" real "* || " $* " == *" record "* ]]; then
      flock -w 500 9 || busy "the GPU is in use."
    fi
    copy "$ROOT/services/api" "$DIR" && copy "$ROOT/tests/benchmarks" "$DIR-bench" || exit 1
    docker exec "$API" rm -rf "$DIR-out"
    docker exec -w "$DIR" -e PYTHONPATH="$DIR:$DIR-bench" -e BENCH_OUT="$DIR-out" "$API" \
      python -B -W ignore "$DIR-bench/run.py" "$@" 2>&1 | tail -n 400
    code=$?
    mkdir -p "$ROOT/.runtime/v2s"; rm -rf "$ROOT/.runtime/v2s/try-$LANE"
    docker cp "$API:$DIR-out" "$ROOT/.runtime/v2s/try-$LANE" >/dev/null 2>&1 && echo "Results: .runtime/v2s/try-$LANE"
    exit "$code" ;;
esac
