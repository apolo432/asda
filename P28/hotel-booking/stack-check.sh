#!/usr/bin/env bash
# stack-check.sh - the whole stack in containers, checked end to end with curl.
# Run from this folder (Git Bash on Windows):  bash stack-check.sh
# It empties the databases (down -v), builds and starts everything, runs the tests in the image, then the
# scenarios below. At the end the stack keeps running with the default settings, for your own curl.
set -u
cd "$(dirname "$0")"
export MSYS_NO_PATHCONV=1
API=http://localhost:5080
J='Content-Type: application/json'
passed=0; failed=0

app() { docker compose --profile app "$@"; }
check() {  # check "what" expected actual
    if [ "$2" = "$3" ]; then echo "PASS  $1"; passed=$((passed + 1))
    else echo "FAIL  $1: expected [$2], got [$3]"; failed=$((failed + 1)); fi
}
body() { printf '{"guestName":"%s","guestEmail":"%s@example.com","room":"%s","checkIn":"2026-11-%s","checkOut":"2026-11-%s"}' \
    "$1" "$(echo "$1" | tr 'A-Z' 'a-z')" "$2" "$3" "$4"; }
book() {  # book NAME ROOM IN OUT [curl options] -> prints "CODE BODY"
    local out code
    out=$(curl -s -w '\n%{http_code}' "$API/reservations" -H "$J" "${@:5}" -d "$(body "$1" "$2" "$3" "$4")")
    code=${out##*$'\n'}; echo "$code ${out%$'\n'*}"
}
field() { sed -n "s/.*\"$1\":\"\([^\"]*\)\".*/\1/p"; }
hotel_sql() { docker compose exec -T db psql -U hotel -d hotel -Atc "$1" | tr -d '\r'; }
pending() { curl -s "$API/stats" | sed -n 's/.*"pendingNotifications":{"count":\([0-9]*\).*/\1/p'; }

echo "== 1. Build and start (about 1-2 minutes the first time)"
docker compose --profile app --profile notify down -v --remove-orphans >/dev/null 2>&1
HOTEL_SLOW_STEP=0.5 app up -d --build --wait || { echo "The stack did not start: docker compose --profile app logs"; exit 1; }
app ps --format '{{.Service}} {{.Status}}'

echo; echo "== 2. Tests and import contracts, inside the image"
app run --rm --no-deps app python -m unittest 2>&1 | tail -n 1 | tr -d '\r' | { read -r line; check "98 tests" "OK" "$line"; }
app run --rm --no-deps app lint-imports 2>&1 | grep -o "[0-9]* kept, [0-9]* broken" | { read -r line; check "import contracts" "3 kept, 0 broken" "$line"; }

echo; echo "== 3. The final room: Maya and Omar ask for R7, 12-14 Nov, at the same moment"
book Maya R7 12 14 > /tmp/stack-maya & book Omar R7 12 14 > /tmp/stack-omar & wait
codes=$(cut -d' ' -f1 /tmp/stack-maya /tmp/stack-omar | sort | tr '\n' ' ')
check "one 201 and one 409" "201 409 " "$codes"
check "one reservation of R7 in the database" "1" "$(hotel_sql "SELECT count(*) FROM reservations WHERE room = 'R7'")"

echo; echo "== 4. A lost reply, repeated with the same Idempotency-Key"
first=$(book Omar R8 20 21 -H 'Idempotency-Key: k-omar-1' -m 0.3)
check "the first reply is lost (the client waits 0.3 s)" "000" "${first%% *}"
sleep 2
again=$(book Omar R8 20 21 -H 'Idempotency-Key: k-omar-1')
check "the repeat answers 201" "201" "${again%% *}"
omar=$(echo "$again" | field id); token=$(echo "$again" | field manageToken)
check "one reservation of R8 on 20-21 Nov" "1" "$(hotel_sql "SELECT count(*) FROM reservations WHERE room = 'R8' AND check_in = '2026-11-20'")"
check "the key points at $omar" "$omar" "$(hotel_sql "SELECT reservation_id FROM idempotency_keys WHERE key = 'k-omar-1'")"
other=$(book Omar R7 20 21 -H 'Idempotency-Key: k-omar-1')
check "the same key for another request: 422" "422" "${other%% *}"

echo; echo "== 5. Money and the manage token"
ali=$(book Ali R8 12 14)
check "Ali's card is declined: 402" "402" "${ali%% *}"
check "cancel without the token: 403" "403" "$(curl -s -o /dev/null -w '%{http_code}' -X DELETE "$API/reservations/$omar")"
check "cancel with the token: 204" "204" "$(curl -s -o /dev/null -w '%{http_code}' -X DELETE "$API/reservations/$omar" -H "Reservation-Token: $token")"
check "$omar is Cancelled" "Cancelled" "$(curl -s "$API/reservations/$omar" | field status)"

echo; echo "== 6. The notification fails: the broker is stopped"
app stop broker >/dev/null 2>&1
maya=$(book Maya R8 24 25)
check "the booking is still confirmed: 201" "201" "${maya%% *}"
id=$(echo "$maya" | field id)
sleep 2
check "one confirmation owed (GET /stats)" "1" "$(pending)"
check "the outbox note is not sent" "f" "$(hotel_sql "SELECT sent FROM outbox WHERE reservation_id = '$id'")"
app start broker >/dev/null 2>&1
for _ in $(seq 1 30); do [ "$(pending)" = "0" ] && break; sleep 1; done
check "after the broker is back: nothing owed" "0" "$(pending)"
check "one email for $id" "1" "$(hotel_sql "SELECT count(*) FROM emails WHERE reservation_id = '$id'")"

echo; echo "== 7. The read side (reporting service, :5081)"
sleep 2
nights=$(curl -s http://localhost:5081/occupancy | grep -o '"night"' | wc -l | tr -d ' ')
check "occupancy: 4 nights (R7 12-14, R8 20-21 - cancelled, still counted: no BookingCancelled -, R8 24-25)" "4" "$nights"

echo; echo "== 8. The rate limit: 12 bookings at once"
for i in $(seq 1 12); do
    curl -s -o /dev/null -w '%{http_code}\n' "$API/reservations" -H "$J" \
        -d "{\"guestName\":\"G\",\"guestEmail\":\"guest${i}R7@example.com\",\"room\":\"R7\",\"checkIn\":\"2026-11-$((i + 15))\",\"checkOut\":\"2026-11-$((i + 16))\"}" &
done > /tmp/stack-burst; wait
limited=$(grep -c 429 /tmp/stack-burst)
[ "$limited" -ge 1 ] && check "at least one 429" "yes" "yes" || check "at least one 429" "yes" "no ($(sort /tmp/stack-burst | uniq -c | tr '\n' ' '))"

echo; echo "== 9. The extracted notification service (HOTEL_EMAILS_IN_APP=0, --profile notify)"
HOTEL_EMAILS_IN_APP=0 docker compose --profile app --profile notify up -d --wait app notifications >/dev/null 2>&1
nora=$(book Nora R8 27 28)
id=$(echo "$nora" | field id)
for _ in $(seq 1 20); do [ "$(pending)" = "0" ] && break; sleep 1; done
check "nothing owed" "0" "$(pending)"
check "the email is recorded in notify-db" "1" "$(docker compose exec -T notify-db psql -U notify -d notifications -Atc "SELECT count(*) FROM emails WHERE reservation_id = '$id'" | tr -d '\r')"
check "and not in the app's database" "0" "$(hotel_sql "SELECT count(*) FROM emails WHERE reservation_id = '$id'")"

echo; echo "== Back to the default settings"
docker compose --profile notify stop notifications >/dev/null 2>&1
app up -d --wait app >/dev/null 2>&1
echo "The stack is running: curl $API/stats   curl http://localhost:5081/occupancy"
echo "Stop: docker compose --profile app --profile notify down -v"
echo; echo "PASSED $passed, FAILED $failed"
[ "$failed" -eq 0 ]
