#!/usr/bin/env bash
# engines.sh legacy|plain|natural|natural-old|shadow|hosted|combined|combined-stop|patient [combined]|last|login: manual testing, used by Test-Engines.cmd
S="$(cd "$(dirname "$0")" && pwd)"; R="$(cd "$S/../.." && pwd)"; C="$(dirname "$R")/Vocura-Combined"; F=/root/vocura-v2s.env; CE=/root/vocura-combined-test.env
lab() { docker compose -p vocura-v2s --project-directory "$R" --env-file "$T" -f "$R/compose.yaml" -f "$S/compose.v2s.yaml" "$@"; }
com() { docker compose -p vocura-combined --project-directory "$C" --env-file $CE -f "$C/compose.yaml" -f "$C/.runtime/combined/lab.yaml" "$@"; }
busy() {   # a restart would cut off a call or a test run
  flock -n /tmp/v2s-full.lock true || { echo "The full tests are running on this PC. Try again when they have finished."; exit 1; }
  n=$(docker exec vocura-v2s-api-1 python -B -c "
import psycopg
with psycopg.connect() as db: print(db.execute('''SELECT count(*) FROM calls c WHERE closed_at IS NULL AND EXISTS(SELECT 1 FROM turns t WHERE t.call_id=c.id AND t.at>now()-interval '2 minutes')''').fetchone()[0])" 2>/dev/null)
  [ "${n:-0}" = 0 ] || { echo "A call is open. End it on the patient page, then choose again."; exit 1; }
}
switch() {   # switch <engine> <natural>
  docker inspect vocura-v2s-api-1 >/dev/null 2>&1 || { echo "The 2.0-S lab is not there. Run Start-V2S.cmd first."; exit 1; }
  busy; T=/root/vocura-v2s-try.env; ( umask 077; { cat $F; echo; echo V2S_ENGINE=$1; echo V2S_NATURAL_REPLIES=$2; echo V2S_FEWER_FALSE_ALARMS=${FEWER:-$2}; } > $T )
  echo "Switching, about a minute..."
  lab up -d --no-deps --wait --wait-timeout 200 api >/tmp/try-switch.log 2>&1 || { tail -5 /tmp/try-switch.log; exit 1; }
  docker stop vocura-v2s-groq-relay-1 >/dev/null 2>&1   # without Groq there is no way out of the lab
  docker exec vocura-v2s-api-1 python -c 'import model_gate; model_gate.warm()' >/dev/null 2>&1
  docker exec vocura-v2s-api-1 sh -c 'echo "NOW RUNNING: engine=$V2S_ENGINE natural=$V2S_NATURAL_REPLIES fewer false alarms=$V2S_FEWER_FALSE_ALARMS"'
  patient vocura-v2s; logins vocura-v2s; echo "Patient http://localhost:6173/   Staff http://localhost:6173/staff   Hospital http://localhost:9100/"
}
logins() { docker exec -i $1-api-1 python -B -W ignore - < "$S"/try_logins.py || echo "The simple logins were not added."; }
patient() {   # gives back what earlier test calls booked, then a person nobody used yet, and the free eye times
  out=$(docker exec -i -e DRY="$DRY" $1-hospital-1 python -B - < "$S"/try_patient.py) || { echo "No test patient: is the hospital running?"; return 1; }
  ids=$(echo "$out" | sed -n 's/^IDS://p'); echo "$out" | grep -v '^IDS:'
  [ "$1" = vocura-v2s ] && [ -z "$DRY" ] && docker exec -i -e IDS="$ids" vocura-v2s-api-1 python -B -c '
import os,psycopg
with psycopg.connect() as db: db.execute("UPDATE bookings SET starts=NULL,cancelled_at=coalesce(cancelled_at,now()) WHERE his_appointment=ANY(%s) AND starts IS NOT NULL",([int(i) for i in os.environ["IDS"].split(",") if i],))'
}
case "$1" in
  legacy) switch legacy 0;; plain) switch event 0;; natural) switch event 1;; natural-old) FEWER=0 switch event 1;; shadow) switch shadow 0;;
  hosted) switch event 1   # the same engine, with Groq for what the rules cannot read. Invented callers only
    bash "$S/v2s.sh" hosted-on >/tmp/try-hosted.log 2>&1 || { tail -5 /tmp/try-hosted.log; echo "Groq is not on. Choose 3."; exit 1; }
    docker exec vocura-v2s-api-1 python -c 'import model_gate; model_gate.warm()' >/dev/null 2>&1
    docker exec vocura-v2s-api-1 python -B -c 'import hosted; print("GROQ:", "on" if hosted.ready() else "not ready, the local AI answers")';;
  combined) [ -f "$C/.runtime/combined/lab.yaml" ] && [ -f $CE ] || { echo "Combined is not set up here. Run Setup-Laptop.cmd."; exit 1; }
    echo "Starting Combined. The first time takes a few minutes..."
    com up -d --no-build --wait --wait-timeout 420 >/tmp/try-combined.log 2>&1
    [ "$(docker inspect -f '{{.State.Health.Status}}' vocura-combined-web-1 2>/dev/null)" = healthy ] \
      || { tail -8 /tmp/try-combined.log; com ps -a --format '{{.Service}} {{.Status}}'; echo "Combined did not start."; exit 1; }
    docker exec vocura-combined-api-1 python -c 'import model_gate; model_gate.warm()' >/dev/null 2>&1
    docker exec vocura-combined-api-1 sh -c 'echo "NOW RUNNING: Combined, engine=$VOCURA_CONVERSATION_ENGINE control=$VOCURA_CONTROL model=$VOCURA_MODEL"'
    patient vocura-combined; logins vocura-combined; echo "Patient http://localhost:7173/   Staff http://localhost:7173/staff   Hospital http://localhost:10100/";;
  combined-stop) com stop 2>&1 | tail -2; echo "Combined is stopped. Its data is kept.";;
  patient) [ "$2" = combined ] && patient vocura-combined || patient vocura-v2s;;
  last) docker exec -i vocura-v2s-api-1 python -B - < "$S"/try_last.py;;
  logins) logins vocura-v2s;;
  login) logins vocura-v2s; for f in $F $CE; do echo "== $f"; grep -E '^RECEPTION_(LOGIN|PASSWORD)=' $f; done;;
  *) sed -n 2p "$0"; exit 2;;
esac
