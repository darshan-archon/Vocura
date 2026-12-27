#!/usr/bin/env bash
# phone.sh setup|on|open|address|fresh|status|close: the Exotel phone line of the lab (project vocura-v2s), used by Phone.cmd. In WSL as root.
# "on" listens on this PC only. "open" makes a temporary public address, and only after the word OPEN is typed.
set -uo pipefail
S="$(cd "$(dirname "$0")" && pwd)"; F=/root/vocura-v2s.env; T=vocura-v2s-phone-tunnel; G=vocura-v2s-exotel-inbound-1
IN=vocura-v2s-phone-in OUT=vocura-v2s-phone-out   # the lab has no way out. Only the tunnel gets one, and it can reach only the phone program
value() { sed -n "s/^$1=//p" "$F" | tail -1; }
running() { [ "$(docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null)" = true ]; }
host() { docker logs --since "$(docker inspect -f '{{.State.StartedAt}}' $T)" $T 2>&1 | grep -oE '[a-z0-9-]+\.trycloudflare\.com' | grep -v '^api\.' | tail -1; }
dead() { docker logs --since "$(docker inspect -f '{{.State.StartedAt}}' $T)" $T 2>&1 | grep -E 'Registered tunnel connection|Tunnel not found' | tail -1 | grep -q 'not found'; }   # after an internet break the temporary address can be gone for good
GONE="The public address has STOPPED WORKING, so phone calls are cut. Choose 3 for a new one, then paste it into Exotel."
address() {   # with its password, so only to the clipboard, never on the screen
  running $T || { echo "The public address is not open. Choose 3 first."; return 1; }
  dead && { echo "$GONE"; return 1; }
  h=$(host); [ -n "$h" ] || { echo "No address yet. Wait ten seconds and choose 4."; return 1; }
  printf 'wss://vocura:%s@%s/phone/media' "$(value EXOTEL_STREAM_SECRET)" "$h" | /mnt/c/Windows/System32/clip.exe \
    && echo "The address is on the clipboard. Paste it into the Voicebot of Exotel. It holds a password: paste it nowhere else."
}
close() { running $T && docker stop $T >/dev/null; docker rm $T >/dev/null 2>&1; docker network disconnect -f $IN $G >/dev/null 2>&1; docker network rm $IN $OUT >/dev/null 2>&1; ! running $T && echo "Public address: closed."; }
case "${1:-}" in
  setup)
    read -rp "Exotel account SID (Exotel dashboard, API settings): " sid
    [[ $sid =~ ^[A-Za-z0-9_-]{3,64}$ ]] || { echo "That is not an account SID. Nothing was saved."; exit 1; }
    old=$(value EXOTEL_STREAM_SECRET)
    ( umask 077; grep -vE '^EXOTEL_(ACCOUNT_SID|STREAM_SECRET)=' "$F" > "$F.phone"; { echo "EXOTEL_ACCOUNT_SID=$sid"; echo "EXOTEL_STREAM_SECRET=${old:-$(openssl rand -hex 32)}"; } >> "$F.phone" )
    chmod 600 "$F.phone" && mv "$F.phone" "$F" && echo "Saved in the private file of the lab. A password for the line was made too.";;
  on)
    [ -n "$(value EXOTEL_ACCOUNT_SID)" ] || { echo "Choose 1 first."; exit 1; }
    bash "$S/v2s.sh" phone-on >/tmp/phone-on.log 2>&1 || { tail -4 /tmp/phone-on.log; exit 1; }
    echo "The phone program runs, on this PC only. Nobody outside can reach it yet.";;
  open)
    running $G || { echo "Choose 2 first."; exit 1; }
    echo "This makes a temporary public address on the internet for the phone program (not for the staff or hospital pages)."
    read -rp "Type OPEN to go on: " word; [ "$word" = OPEN ] || { echo "Nothing was opened."; exit 1; }
    close >/dev/null
    docker network create --internal $IN >/dev/null && docker network create $OUT >/dev/null && docker network connect --alias phone $IN $G || exit 1
    docker create --name $T --network $OUT --cap-drop ALL --security-opt no-new-privileges cloudflare/cloudflared:latest \
      tunnel --no-autoupdate --protocol http2 --url http://phone:8090 >/dev/null || exit 1
    docker network connect $IN $T && docker start $T >/dev/null || exit 1
    for n in $(seq 40); do [ -n "$(host)" ] || ! running $T && break; sleep 1; done
    running $T || { echo "The address could not be opened. The reason:"; docker logs $T 2>&1 | tail -2; exit 1; }
    address;;
  address) address;;
  fresh)   # an urgent caller whom no staff member answered goes back to staff for 2 hours. Between test calls that is in the way
    docker exec -i vocura-v2s-api-1 python -B - <<'PY'
import psycopg
with psycopg.connect() as db:
    n = db.execute("""UPDATE handoffs SET resolved_by='test',resolution='Test call',resolved_at=now()
        WHERE resolved_at IS NULL AND ended_at IS NOT NULL AND call_id IN (SELECT id FROM calls WHERE closed_at IS NOT NULL AND NOT seeded)""").rowcount
print(f"{n} unanswered staff requests of finished calls are closed. The next call starts normally.")
PY
    ;;
  close) close; bash "$S/v2s.sh" phone-off >/tmp/phone-off.log 2>&1; running $G && { tail -3 /tmp/phone-off.log; exit 1; }; echo "Phone program: stopped.";;
  status)
    [ -n "$(value EXOTEL_ACCOUNT_SID)" ] && echo "Exotel account: saved" || echo "Exotel account: not saved (choose 1)"
    running $G && echo "Phone program: running" || echo "Phone program: stopped"
    running $T && dead && { echo "$GONE"; exit 0; }
    running $T && echo "PUBLIC ADDRESS: OPEN. Choose 5 when the test is over." || echo "Public address: closed";;
  *) sed -n 2p "$0"; exit 2;;
esac
