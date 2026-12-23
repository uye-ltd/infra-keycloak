#!/usr/bin/env bash
# First run, interruption, idempotence and login behaviour on a disposable stack.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

quiet_job() { job "$@" > "$tmp/job.log" 2>&1; }
refused() { if quiet_job "$@"; then fail "'$*' should have failed"; fi; }

# interrupt <what must exist first>: kill a real bootstrap run as soon as that object appears.
interrupt() {
  local name="$project-interrupted"
  compose run -d -T --name "$name" config bootstrap >/dev/null 2>&1
  check wait-partial "$1"
  docker kill "$name" >/dev/null || fail "the run finished before it could be interrupted"
  [ "$(docker inspect -f '{{.State.ExitCode}}' "$name")" = 137 ] || fail 'the run was not interrupted'
  docker rm "$name" >/dev/null
  echo "  bootstrap killed after $1 appeared"
}

step 'build and start'
compose --profile job build --quiet
compose up -d --wait >/dev/null 2>&1

step 'runtime contract'
keycloak="$(compose ps -q keycloak)"
[ "$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}}' "$keycloak")" = true ] || fail 'root filesystem is writable'
[ "$(docker port "$keycloak")" = "8080/tcp -> 127.0.0.1:$KEYCLOAK_PORT" ] || fail 'unexpected published ports'
docker exec "$keycloak" keycloak-healthcheck
docker exec "$keycloak" bash -c 'exec 3<>/dev/tcp/127.0.0.1/9000
  printf "GET /metrics HTTP/1.0\r\n\r\n" >&3; grep -q -m1 "^jvm_" <&3' || fail 'no metrics on 9000'
code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$KEYCLOAK_PORT/metrics")"
[ "$code" = 404 ] || fail 'metrics are reachable on the main port'
if compose logs keycloak | grep -q 'JGroups'; then fail 'clustering is on'; fi
echo '  ok: read-only root, one loopback port, health and metrics on 9000 only, no cluster'

step 'refusals before the first run'
refused apply
grep -q 'run bootstrap' "$tmp/job.log" || fail 'unclear message before bootstrap'
GRAFANA_CLIENT_SECRET='' refused bootstrap
grep -q 'missing environment variable: GRAFANA_CLIENT_SECRET' "$tmp/job.log" || fail 'missing secret not reported'
GRAFANA_CLIENT_SECRET=short refused bootstrap
LEXIKON_CLIENT_SECRET='' refused bootstrap
grep -q 'missing environment variable: LEXIKON_CLIENT_SECRET' "$tmp/job.log" || fail 'missing Lexikon secret not reported'
echo '  ok: apply before bootstrap, a missing secret and a malformed secret are refused'

step 'interrupted bootstrap resumes'
check temporary-works
interrupt uye-config
check temporary-works
interrupt uye-internal
check temporary-works
quiet_job bootstrap
grep -q 'temporary account removed' "$tmp/job.log" || fail 'temporary account was not removed'
check temporary-gone
check config-works
check settings

step 'human admin is created once'
quiet_job create-admin
[ "$(grep -c 'user created' "$tmp/job.log")" = 2 ] || fail 'admin not created in both realms'
UYE_ADMIN_TEMP_PASSWORD=another-password quiet_job create-admin
[ "$(grep -c 'left unchanged' "$tmp/job.log")" = 2 ] || fail 'existing admin was touched'
check human-admin

step 'second apply changes nothing'
check manual-state
check snapshot "$tmp/before.json"
quiet_job apply
check snapshot "$tmp/after.json"
diff -u "$tmp/before.json" "$tmp/after.json" || fail 'apply is not idempotent'
[ "$(wc -c < "$tmp/before.json")" -gt 100000 ] || fail 'snapshot is suspiciously small'
quiet_job bootstrap
check snapshot "$tmp/after.json"
diff -u "$tmp/before.json" "$tmp/after.json" || fail 'repeated bootstrap is not idempotent'
echo '  ok: apply and a repeated bootstrap leave an identical snapshot'

step 'apply repairs drift'
check snapshot "$tmp/before.json" --no-flow-ids
check drift
check snapshot "$tmp/after.json" --no-flow-ids
if cmp -s "$tmp/before.json" "$tmp/after.json"; then fail 'the snapshot does not see changes'; fi
quiet_job apply
check snapshot "$tmp/after.json" --no-flow-ids
diff -u "$tmp/before.json" "$tmp/after.json" || fail 'drift was not repaired'
echo '  ok: every manual change to a declared setting was reverted'
check manual-survives

step 'logins'
check grafana-client
check mfa
check password-grant
check registration
check uye-login
check lexikon-client
check verify-email
check reset

step 'invitation'
# invite <step of the check> <line expected in the output>: run the job, then look at the result.
invite() {
  quiet_job invite || { cat "$tmp/job.log"; fail 'invite failed'; }
  grep -q "$2" "$tmp/job.log" || { cat "$tmp/job.log"; fail "'$2' was not reported"; }
  if grep -qiE "${UYE_INVITE_EMAIL%@*}|${UYE_INVITE_LAST_NAME:-no-name}" "$tmp/job.log"; then fail 'personal data in the output of the job'; fi
  check invited "$1"
}
UYE_INVITE_EMAIL='' refused invite
UYE_INVITE_EMAIL='not an address' refused invite
# "Guest" in Cyrillic letters, as bytes: the names must survive whatever the locale is.
UYE_INVITE_LAST_NAME="$(printf '\320\223\320\276\321\201\321\202\321\214')"
export UYE_INVITE_EMAIL=New.Person@example.com UYE_INVITE_FIRST_NAME="O'Hara" UYE_INVITE_LAST_NAME
invite new 'invitation sent'
invite again 'invitation sent'
invite finished 'can log in already, no mail sent'
export UYE_INVITE_EMAIL=nameless@example.com UYE_INVITE_FIRST_NAME='' UYE_INVITE_LAST_NAME=''
invite nameless 'invitation sent'
check invite-seed
export UYE_INVITE_EMAIL=password-only@example.com
invite password-only 'invitation sent'
UYE_INVITE_EMAIL=disabled@example.com refused invite
grep -q 'the user is disabled, left unchanged' "$tmp/job.log" || fail 'a disabled user was not reported'
check invited disabled
compose stop mailpit >/dev/null 2>&1
UYE_INVITE_EMAIL=no-mail@example.com refused invite
grep -q 'could not send the mail' "$tmp/job.log" || fail 'a lost mail was not reported'
compose up -d --wait mailpit >/dev/null 2>&1
export UYE_INVITE_EMAIL=no-mail@example.com
invite no-mail 'invitation sent'

step 'restart'
compose restart keycloak >/dev/null 2>&1
compose up -d --wait >/dev/null 2>&1
check temporary-gone
compose logs --no-color keycloak > "$tmp/keycloak.log"
grep -q 'type="LOGIN"' "$tmp/keycloak.log" || fail 'successful logins are not logged'
grep -q 'operationType="CREATE"' "$tmp/keycloak.log" || fail 'admin events are not logged'
job apply > "$tmp/job.log" 2>&1
for name in KC_DB_PASSWORD KC_BOOTSTRAP_ADMIN_CLIENT_SECRET UYE_CONFIG_CLIENT_SECRET GRAFANA_CLIENT_SECRET \
  LEXIKON_CLIENT_SECRET; do
  if grep -qF "${!name}" "$tmp/keycloak.log" "$tmp/job.log"; then fail "$name is in a log"; fi
done
echo '  ok: login and admin events are logged, secrets are not'

step 'recovery with a new uye-config secret'
compose stop keycloak >/dev/null 2>&1
UYE_CONFIG_CLIENT_SECRET="$(secret)"
compose run --rm -T keycloak bootstrap-admin service --optimized \
  --client-id:env=KC_BOOTSTRAP_ADMIN_CLIENT_ID \
  --client-secret:env=KC_BOOTSTRAP_ADMIN_CLIENT_SECRET > "$tmp/job.log" 2>&1
compose up -d --wait >/dev/null 2>&1
check config-refused
quiet_job bootstrap
check config-works
check temporary-gone
check manual-survives

echo
echo 'stack checks passed'
