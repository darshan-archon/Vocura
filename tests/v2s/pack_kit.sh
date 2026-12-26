#!/usr/bin/env bash
# pack_kit.sh: copies everything a second laptop needs into ../Vocura-Kit, for a USB drive. Used by Make-Laptop-Kit.cmd.
# Reads images and model files only; the lab may be running, but not under test. No passwords, keys, databases or calls are copied.
set -euo pipefail
R="$(cd "$(dirname "$0")/../.." && pwd)"; K="$(dirname "$R")/Vocura-Kit"; P=vocura-v2s
M="$(dirname "$R")/Vocura/.runtime/speech-models"; [ -d "$M" ] || M="$R/.runtime/speech-models"
flock -n /tmp/v2s-full.lock true || { echo "The full tests are running on this PC. Try again when they have finished."; exit 1; }
cd "$R"
# A worktree made by Windows cannot be read by the git in WSL, so Windows' own git is used where WSL can start it.
g() { if command -v git.exe >/dev/null; then git.exe "$@" | tr -d '\r'; else git -c safe.directory='*' "$@"; fi; }
tarball() { if command -v git.exe >/dev/null; then git.exe archive "$@"; else git -c safe.directory='*' archive "$@"; fi; }
g rev-parse HEAD >/dev/null || { echo "Git cannot read this folder."; exit 1; }
[ -z "$(g status --porcelain --untracked-files=no)" ] || { echo "There are changes that are not committed. The kit holds committed code only."; exit 1; }
rm -rf "$K.part"; mkdir -p "$K.part"
echo "1/4 Code";          tarball --format=tar --prefix=Vocura-2.0-S/ HEAD | tar -xf - -C "$K.part"
g rev-parse --short HEAD > "$K.part/VERSION.txt"
echo "2/4 Speech models"; cp -r "$M" "$K.part/speech-models"
echo "3/4 Language model"; docker run --rm --network none -v vocura_models:/m:ro --entrypoint tar ollama/ollama:latest -cf - -C /m models > "$K.part/language-model.tar"
echo "4/4 Programs, the longest step"
docker save $P-api $P-voice $P-hospital $P-web postgres:16 livekit/livekit-server:v1.13.11 ollama/ollama:latest | gzip -1 > "$K.part/images.tar.gz"
( cd "$K.part" && sha256sum VERSION.txt language-model.tar images.tar.gz > SHA256.txt && find speech-models -type f -exec sha256sum {} + >> SHA256.txt )
rm -rf "$K"; mv "$K.part" "$K"; du -sh "$K"; echo "Done: copy the folder Vocura-Kit to a USB drive."
