#!/usr/bin/env bash
# setup_laptop.sh [no-combined]: prepares a laptop for Test-Engines.cmd. Safe to run again; finished steps are skipped.
# Downloads images, the open speech models and the two language models. Uses no accounts and no paid services.
set -euo pipefail
S="$(cd "$(dirname "$0")" && pwd)"; R="$(cd "$S/../.." && pwd)"; C="$(dirname "$R")/Vocura-Combined"; CE=/root/vocura-combined-test.env
K="$(dirname "$R")"; [ -f "$K/images.tar.gz" ] || K=   # inside a Vocura-Kit folder: everything is here, nothing is downloaded but Docker
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  echo "Installing Docker in this WSL (needs internet)"
  apt-get update -q && apt-get install -yq docker.io docker-compose-v2 python3 openssl git
fi
for need in docker python3 openssl git; do command -v $need >/dev/null || { echo "Missing in this WSL: $need"; exit 1; }; done
docker info >/dev/null 2>&1 || service docker start || true
for _ in 1 2 3 4 5 6 7 8 9 10; do docker info >/dev/null 2>&1 && break; sleep 2; done
docker info >/dev/null 2>&1 || { echo "Docker is not running in this WSL."; exit 1; }
docker compose version >/dev/null || { echo "Docker Compose is missing."; exit 1; }
[ -e /dev/dxg ] || { echo "No graphics card is visible in WSL (/dev/dxg). The 2.0-S lab needs one."; exit 1; }

if [ -n "$K" ]; then
  [ -e "$R/tests/v2s/v2s.sh" ] || exit 1
  echo "1/4 Checking the copy"; ( cd "$K" && sha256sum --quiet -c SHA256.txt ) || { echo "The copy is damaged. Copy Vocura-Kit again."; exit 1; }
  echo "2/4 Models"; mkdir -p "$R/.runtime"; [ -d "$R/.runtime/speech-models" ] || cp -r "$K/speech-models" "$R/.runtime/speech-models"
  echo "3/4 Programs, a few minutes"; gunzip -c "$K/images.tar.gz" | docker load
  docker volume create vocura_models >/dev/null
  docker run --rm -i --network none -v vocura_models:/m --entrypoint tar ollama/ollama:latest -xf - -C /m < "$K/language-model.tar"
  echo "4/4 Start"; bash "$S/v2s.sh" init; bash "$S/v2s.sh" start; bash "$S/engines.sh" natural
  exit 0
fi

echo "1/4 Speech models"
M=/mnt/g/Vocura-local/Vocura/.runtime/speech-models; [ -d $M ] || M="$R/.runtime/speech-models"
[ -f "$M/hi_IN-pratham-medium-MODEL_CARD.txt" ] || python3 "$R/services/voice/prepare_models.py" --output "$M" --with-indic

model() {   # model <volume> <name>: download into the volume with a throwaway Ollama
  docker volume create "$1" >/dev/null
  docker run --rm -v "$1:/root/.ollama" --entrypoint sh ollama/ollama:latest -c \
    "ollama serve >/dev/null 2>&1 & until ollama list >/dev/null 2>&1; do sleep 1; done; ollama show $2 >/dev/null 2>&1 || ollama pull $2"
}
echo "2/4 Language model for 2.0-S"
docker image inspect ollama/ollama:latest >/dev/null 2>&1 || docker pull ollama/ollama:latest
model vocura_models qwen3.5:4b

echo "3/4 The 2.0-S lab"
bash "$S/v2s.sh" init; bash "$S/v2s.sh" build; bash "$S/v2s.sh" start

[ "${1:-}" = no-combined ] && { echo "Done. Open Test-Engines.cmd."; exit 0; }
echo "4/4 The Combined branch"
if [ ! -d "$C" ]; then
  echo "Not found: $C"; echo "In PowerShell, next to this folder, run:"
  echo "  git clone -b combined https://github.com/darshan-archon/Vocura.git Vocura-Combined"; echo "Then run Setup-Laptop.cmd again."; exit 1
fi
mkdir -p "$C/.runtime/combined"
for f in lab.yaml rtc.yaml; do [ -f "$C/.runtime/combined/$f" ] || cp "$S/combined/$f" "$C/.runtime/combined/$f"; done
r() { openssl rand -hex "${1:-24}"; }
[ -f $CE ] || ( umask 077; cat > $CE <<ENV
VOCURA_ENV=development
VOCURA_MEDIA_IP=127.0.0.1
STT_PROVIDER=local
LOCAL_HINDI_MODEL=indic
VOCURA_MODEL=qwen2.5:3b
VOCURA_CONTROL=on
OLLAMA_URL=http://host.docker.internal:11434
SPEECH_MODELS_DIR=$M
RECEPTION_LOGIN=trial1
RECEPTION_PASSWORD=$(r 12)
SUPERVISOR_LOGIN=trial2
SUPERVISOR_PASSWORD=$(r 12)
SERVICE_TOKEN=$(r)
HOSPITAL_API_KEY=$(r)
POSTGRES_PASSWORD=$(r)
VOCURA_DB_PASSWORD=isolated-$(r)
HOSPITAL_DB_PASSWORD=isolated-$(r)
LIVEKIT_API_KEY=combined
LIVEKIT_API_SECRET=$(r 32)
ENV
)
model vocura-combined_models qwen2.5:3b
docker compose -p vocura-combined --project-directory "$C" --env-file $CE -f "$C/compose.yaml" -f "$C/.runtime/combined/lab.yaml" build
echo "Done. Open Test-Engines.cmd."
