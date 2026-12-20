#!/bin/sh
# Backups of both databases, run by the `backup` service (compose.yaml).
#   loop            dump now, then every BACKUP_EVERY_HOURS (default 24); keep the newest BACKUP_KEEP (default 14).
#                   After a failure, try again in BACKUP_RETRY_SECONDS (default 60, doubling up to an hour)
#   once            dump now
#   verify          restore the newest dump of each database into a scratch database, check it, then drop it
#   restore DB FILE replace database DB with FILE (stops nothing: stop api/hospital first). Needs CONFIRM=yes.
# Dumps are pg_dump custom format in /backups (./backups on the host). They are not encrypted: keep that folder on
# an encrypted disk and copy it off the machine.
set -eu
DIR=/backups
KEEP="${BACKUP_KEEP:-14}"
EVERY="${BACKUP_EVERY_HOURS:-24}"
RETRY="${BACKUP_RETRY_SECONDS:-60}"
DATABASES="vocura ${HOSPITAL_DB:-hospital}"

# A manifest is the commit marker. A failed pair never rotates a previous complete set.
umask 077
cd "$DIR"
dump() {
  stamp=$(date -u +%Y%m%dT%H%M%SZ)-$$
  for db in $DATABASES; do
    pg_dump -Fc -d "$db" -f ".$db-$stamp.partial" || return 1
    pg_restore --list ".$db-$stamp.partial" >/dev/null || return 1
  done
  for db in $DATABASES; do
    mv ".$db-$stamp.partial" "$db-$stamp.dump" || return 1
  done
  sha256sum ./*-"$stamp.dump" > ".$stamp.partial" || return 1
  mv ".$stamp.partial" "pair-$stamp.sha256" || return 1
  echo "Both databases backed up ($stamp)"
  [ "$KEEP" -ge 1 ] || return 1
  ls -1t pair-*.sha256 | tail -n +"$((KEEP+1))" | while read -r old; do
    tag=${old#pair-}
    tag=${tag%.sha256}
    for db in $DATABASES; do rm -f -- "$db-$tag.dump"; done
    rm -f -- "$old"
  done
}

verify() {
  manifest=$(ls -1t pair-*.sha256 2>/dev/null | head -n 1)
  [ -n "$manifest" ] || { echo "No complete pair. Run once first."; exit 1; }
  sha256sum -c "$manifest"
  tag=${manifest#pair-}
  tag=${tag%.sha256}
  for db in $DATABASES; do
    # Never drop a pre-existing database. Install cleanup only after successful creation.
    scratch="restore_check_$(date +%s)_$$"
    createdb "$scratch"
    trap 'dropdb "$scratch"' EXIT
    pg_restore --no-owner --exit-on-error -d "$scratch" "$db-$tag.dump"
    if [ "$db" = vocura ]; then
      check="SELECT count(*) FROM handoffs h LEFT JOIN calls c ON c.id=h.call_id WHERE c.id IS NULL"
    else
      check="SELECT count(*) FROM appointments a LEFT JOIN slots s ON s.id=a.slot_id LEFT JOIN patients p ON p.id=a.patient_id WHERE s.id IS NULL OR p.id IS NULL"
    fi
    broken=$(psql -X -v ON_ERROR_STOP=1 -At -d "$scratch" -c "$check")
    [ "$broken" = 0 ] || { echo "$db inconsistent"; exit 1; }
    dropdb "$scratch"
    trap - EXIT
    echo "$db: restored and checked $tag"
  done
}

case "${1:-loop}" in
  once) dump ;;
  verify) verify ;;
  restore)
    [ "${CONFIRM:-}" = yes ] || { echo "This replaces database $2 with $3. Run again with CONFIRM=yes."; exit 1; }
    pg_restore --clean --if-exists --exit-on-error -d "$2" "$DIR/$(basename "$3")"
    echo "Restored $2 from $(basename "$3")" ;;
  loop)
    # A restarted container can get here before PostgreSQL accepts connections. Never wait a whole round for that.
    wait=$RETRY
    while true; do
      if dump; then
        wait=$RETRY
        sleep "$((EVERY * 3600))"
      else
        rm -f -- .*-"$stamp.partial" ".$stamp.partial"
        echo "Backup failed; trying again in $wait seconds"
        sleep "$wait"
        wait=$((wait * 2))
        [ "$wait" -le 3600 ] || wait=3600
      fi
    done ;;
  *) echo "Use loop, once, verify or restore"; exit 2 ;;
esac
