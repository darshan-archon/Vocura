#!/bin/sh
# Backups of both databases, run by the `backup` service (compose.yaml).
#   loop            dump now, then every BACKUP_EVERY_HOURS (default 24); keep the newest BACKUP_KEEP (default 14)
#   once            dump now
#   verify          restore the newest dump of each database into a scratch database, check it, then drop it
#   restore DB FILE replace database DB with FILE (stops nothing: stop api/hospital first). Needs CONFIRM=yes.
# Dumps are pg_dump custom format in /backups (./backups on the host). They are not encrypted: keep that folder on
# an encrypted disk and copy it off the machine.
set -eu
DIR=/backups
KEEP="${BACKUP_KEEP:-14}"
EVERY="${BACKUP_EVERY_HOURS:-24}"
DATABASES="vocura ${HOSPITAL_DB:-hospital}"

dump() {
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  for db in $DATABASES; do
    pg_dump -Fc -d "$db" -f "$DIR/.$db-$stamp.partial"
    mv "$DIR/.$db-$stamp.partial" "$DIR/$db-$stamp.dump"   # a dump only appears once it is complete
    ls -1t "$DIR/$db"-*.dump | tail -n +"$((KEEP + 1))" | xargs -r rm --
    echo "Backed up $db to $db-$stamp.dump"
  done
}

verify() {
  for db in $DATABASES; do
    latest=$(ls -1t "$DIR/$db"-*.dump 2>/dev/null | head -n 1)
    [ -n "$latest" ] || { echo "No backup of $db yet"; exit 1; }
    scratch="restore_check_$db"
    dropdb --if-exists "$scratch"
    createdb "$scratch"
    pg_restore --no-owner --exit-on-error -d "$scratch" "$latest"
    tables=$(psql -X -At -d "$scratch" -c "SELECT count(*) FROM pg_tables WHERE schemaname='public'")
    live=$(psql -X -At -d "$db" -c "SELECT count(*) FROM pg_tables WHERE schemaname='public'")
    dropdb "$scratch"
    [ "$tables" = "$live" ] || { echo "$db: restored $tables tables, live has $live"; exit 1; }
    echo "$db: $(basename "$latest") restores cleanly ($tables tables)"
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
    while true; do
      dump || echo "Backup failed; trying again next round"
      sleep "$((EVERY * 3600))"
    done ;;
  *) echo "Use loop, once, verify or restore"; exit 2 ;;
esac
