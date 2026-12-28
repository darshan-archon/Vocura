#!/bin/bash
# Encrypted pair, independent of existing unsealed development backups.
set -euo pipefail
umask 077
: "${BACKUP_KEY_FILE:?Mount a private random passphrase file}"
out=${SEALED_DIR:-/backups}
keep=${BACKUP_KEEP:-14}
hours=${BACKUP_EVERY_HOURS:-24}
[[ $hours =~ ^[1-9][0-9]{0,2}$ && $keep =~ ^[1-9][0-9]{0,3}$ ]] || exit 2
[[ -r $BACKUP_KEY_FILE && -d $out ]] || exit 2
head -n1 "$BACKUP_KEY_FILE" | grep -Eq '^[a-zA-Z0-9_-]{43,128}$' || exit 2
export GNUPGHOME
GNUPGHOME=$(mktemp -d /dev/shm/vocura.XXXXXXXX)
scratch=
cleanup() {
  if [[ -n $scratch ]]; then dropdb "$scratch" || echo "Scratch cleanup failed" >&2; fi
  gpgconf --kill gpg-agent || :
  rm -rf -- "$GNUPGHOME"
}
trap cleanup EXIT
crypt() {
  gpg --no-symkey-cache --batch --pinentry-mode loopback --passphrase-file "$BACKUP_KEY_FILE" "$@"
}
latest() {
  find "$out" -maxdepth 1 -type d -name 'sealed-????????T??????Z-????????' | sort -r | head -n1
}
backup() {
  local dir db tag
  dir=$(mktemp -d "$out/.pending.XXXXXXXX")
  tag="sealed-$(date -u +%Y%m%dT%H%M%SZ)-${dir##*.}"
  for db in vocura hospital; do
    pg_dump -Fc -d "$db" | crypt --symmetric --cipher-algo AES256 --compress-algo none -o "$dir/$db.gpg"
    crypt --decrypt -o "$GNUPGHOME/$db.dump" "$dir/$db.gpg"
    pg_restore --list "$GNUPGHOME/$db.dump" >/dev/null
  done
  (cd "$dir" && sha256sum vocura.gpg hospital.gpg > SHA256SUMS)
  [[ ! -e $out/$tag ]]
  mv -T "$dir" "$out/$tag"
  echo "Published $tag"
  # Rotate only after both streams verified. Never touch old unsealed files.
  find "$out" -maxdepth 1 -type d -name 'sealed-????????T??????Z-????????' | sort -r |
    tail -n "+$((keep+1))" | while read -r old; do
      [[ ${old##*/} =~ ^sealed-[0-9]{8}T[0-9]{6}Z-[a-zA-Z0-9]{8}$ ]] || exit 1
      rm -f -- "$old/vocura.gpg" "$old/hospital.gpg" "$old/SHA256SUMS"
      rmdir "$old"
    done
}
verify() {
  local dir db name check
  dir=$(latest)
  [[ -n $dir ]]
  (cd "$dir" && sha256sum vocura.gpg hospital.gpg | cmp - SHA256SUMS)
  for db in vocura hospital; do
    name="verify_$(date +%s)_$$_$db"
    createdb "$name"
    scratch=$name
    # Authenticate the complete archive before allowing SQL to be executed.
    crypt --decrypt -o "$GNUPGHOME/$db.dump" "$dir/$db.gpg"
    pg_restore --single-transaction --no-owner --exit-on-error -d "$scratch" "$GNUPGHOME/$db.dump"
    if [[ $db == vocura ]]; then
      check='SELECT count(*) FROM handoffs h LEFT JOIN calls c ON c.id=h.call_id WHERE c.id IS NULL'
    else
      check='SELECT count(*) FROM appointments a LEFT JOIN slots s ON s.id=a.slot_id LEFT JOIN patients p ON p.id=a.patient_id WHERE s.id IS NULL OR p.id IS NULL'
    fi
    [[ $(psql -X -v ON_ERROR_STOP=1 -At -d "$scratch" -c "$check") == 0 ]]
    dropdb "$scratch"
    scratch=
    echo "$db restore and relationship check passed"
  done
}
case "${1:-once}" in
  once) backup ;;
  verify) verify ;;
  health) dir=$(latest); [[ -n $dir && -s "$dir/SHA256SUMS" && $(( $(date +%s)-$(stat -c %Y "$dir/SHA256SUMS") )) -lt $(( (hours+1)*3600 )) ]] ;;
  loop) while true; do bash "$0" once || echo 'Encrypted backup failed' >&2; sleep "$((hours*3600))"; done ;;
  *) exit 2 ;;
esac
