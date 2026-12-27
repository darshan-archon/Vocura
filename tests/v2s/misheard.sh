#!/usr/bin/env bash
# misheard.sh: emergencies through the local speech recognizer and the fixed urgency rules. In WSL as root, with nobody on a call.
# Four readers side by side, in containers of their own; the lab is only asked for the rules. Result in .runtime/v2s/misheard.txt
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"; O="$R/.runtime/v2s"; N="${PARTS:-4}"; A=vocura-v2s-api-1
M="$(dirname "$R")/Vocura/.runtime/speech-models"; [ -d "$M" ] || M="$R/.runtime/speech-models"
pids=()
for i in $(seq 0 $((N - 1))); do
  docker run --rm --network none -v "$R/services/voice:/app:ro" -v "$R/tests/v2s/misheard.py:/tmp/misheard.py:ro" -v "$M:/models:ro" \
    -e SPEECH_MODELS=/models -e LOCAL_HINDI_MODEL=indic -e PYTHONPATH=/app -e PYTHONIOENCODING=utf-8 -e OMP_NUM_THREADS=2 -e ONLY="${ONLY:-}" \
    vocura-v2s-voice python -B -W ignore /tmp/misheard.py hear "$i" "$N" > "$O/misheard-$i.txt" 2>&1 & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p" || { tail -5 "$O"/misheard-?.txt; exit 1; }; done
docker exec "$A" sh -c 'rm -rf /tmp/misheard && mkdir /tmp/misheard'
tar -C "$R/services/api" --exclude=__pycache__ -cf - . | docker exec -i "$A" tar -xf - -C /tmp/misheard
docker cp "$R/tests/v2s/misheard.py" "$A:/tmp/misheard/misheard.py" >/dev/null
cat "$O"/misheard-?.txt | docker exec -i -w /tmp/misheard -e PYTHONIOENCODING=utf-8 "$A" python -B -W ignore misheard.py judge > "$O/misheard.txt"
tail -2 "$O/misheard.txt"
