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
build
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

# As on a server that has no secret for uyepress, uyeradio, uyecast and uyecat yet.
uyepress_secret="$UYEPRESS_CLIENT_SECRET" uyeradio_secret="$UYERADIO_CLIENT_SECRET" uyecast_secret="$UYECAST_CLIENT_SECRET" uyecat_secret="$UYECAT_CLIENT_SECRET"
UYEPRESS_CLIENT_SECRET='' UYERADIO_CLIENT_SECRET='' UYECAST_CLIENT_SECRET='' UYECAT_CLIENT_SECRET=''

step 'refusals before the first run'
refused apply
grep -q 'run bootstrap' "$tmp/job.log" || fail 'unclear message before bootstrap'
GRAFANA_CLIENT_SECRET='' refused bootstrap
grep -q 'missing environment variable: GRAFANA_CLIENT_SECRET' "$tmp/job.log" || fail 'missing secret not reported'
GRAFANA_CLIENT_SECRET=short refused bootstrap
LEXIKON_CLIENT_SECRET='' refused bootstrap
grep -q 'missing environment variable: LEXIKON_CLIENT_SECRET' "$tmp/job.log" || fail 'missing Lexikon secret not reported'
UYEPRESS_CLIENT_SECRET=short refused bootstrap
grep -q 'UYEPRESS_CLIENT_SECRET must be 64' "$tmp/job.log" || fail 'malformed uyepress secret not reported'
UYERADIO_CLIENT_SECRET=short refused bootstrap
grep -q 'UYERADIO_CLIENT_SECRET must be 64' "$tmp/job.log" || fail 'malformed uyeradio secret not reported'
UYECAST_CLIENT_SECRET=short refused bootstrap
grep -q 'UYECAST_CLIENT_SECRET must be 64' "$tmp/job.log" || fail 'malformed uyecast secret not reported'
UYECAT_CLIENT_SECRET=short refused bootstrap
grep -q 'UYECAT_CLIENT_SECRET must be 64' "$tmp/job.log" || fail 'malformed uyecat secret not reported'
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
check without-keys
check optional-clients-off
UYEPRESS_CLIENT_SECRET="$uyepress_secret"
quiet_job apply
grep -q 'uyepress: on' "$tmp/job.log" || fail 'uyepress is off with its secret'
grep -q 'uyeradio: off, no secret' "$tmp/job.log" || fail 'uyeradio is on without its secret'
UYERADIO_CLIENT_SECRET="$uyeradio_secret"
quiet_job apply
grep -q 'uyecast: off, no secret' "$tmp/job.log" || fail 'uyecast is on without its secret'
UYECAST_CLIENT_SECRET="$uyecast_secret"
quiet_job apply
grep -q 'uyecat: off, no secret' "$tmp/job.log" || fail 'uyecat is on without its secret'
UYECAT_CLIENT_SECRET="$uyecat_secret"
quiet_job apply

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
check own-address
check lexikon-client
check uyepress-client
check uyeradio-client
check uyecast-client
check uyecat-client
check levels
check second-factor
check verify-email
check mail-themes
check reset

step 'invitation'
# invite <step of the check> <line expected in the output>: run the job, then look at the result.
invite() {
  quiet_job invite || { cat "$tmp/job.log"; fail 'invite failed'; }
  grep -q "$2" "$tmp/job.log" || { cat "$tmp/job.log"; fail "'$2' was not reported"; }
  if grep -qi "${UYE_INVITE_EMAIL%@*}" "$tmp/job.log"; then fail 'personal data in the output of the job'; fi
  check invited "$1"
}
UYE_INVITE_EMAIL='' refused invite
UYE_INVITE_EMAIL='not an address' refused invite
export UYE_INVITE_EMAIL=New.Person@example.com
# The helper of an older infra-ansible still passes names.
job() { compose run --rm -T -e UYE_INVITE_FIRST_NAME=Old -e UYE_INVITE_LAST_NAME=Helper config "$@"; }
invite new 'invitation sent'
job() { compose run --rm -T config "$@"; }
invite again 'invitation sent'
invite finished 'can log in already, no mail sent'
check invite-seed
export UYE_INVITE_EMAIL=squatter@example.com
invite squatter 'removed the account with this address, which was never verified'
for UYE_INVITE_EMAIL in member@example.com google-only@example.com; do
  invite "${UYE_INVITE_EMAIL%@*}" 'can log in already, no mail sent'
done
UYE_INVITE_EMAIL=disabled@example.com refused invite
grep -q 'the user is disabled, left unchanged' "$tmp/job.log" || fail 'a disabled user was not reported'
check invited disabled
compose stop mailpit >/dev/null 2>&1
UYE_INVITE_EMAIL=no-mail@example.com refused invite
grep -q 'could not send the mail' "$tmp/job.log" || fail 'a lost mail was not reported'
compose up -d --wait mailpit >/dev/null 2>&1
sleep 10 # Java remembers for that long that the name uye-mail did not exist
export UYE_INVITE_EMAIL=no-mail@example.com
invite no-mail 'invitation sent'

step 'Turnstile and Google switched on'
TURNSTILE_SITE_KEY=only-one refused apply
grep -q 'missing environment variable: TURNSTILE_SECRET_KEY' "$tmp/job.log" || fail 'half of the Turnstile keys was not reported'
GOOGLE_CLIENT_SECRET=only-one refused apply
grep -q 'missing environment variable: GOOGLE_CLIENT_ID' "$tmp/job.log" || fail 'half of the Google keys was not reported'
# shellcheck disable=SC2016
TURNSTILE_SITE_KEY='"$(env:PATH)' TURNSTILE_SECRET_KEY=x refused apply
grep -q 'TURNSTILE_SITE_KEY has unexpected characters' "$tmp/job.log" || fail 'a malformed key was not reported'
turnstile_on
quiet_job apply
grep -q 'Google: off' "$tmp/job.log" || fail 'Google is on without its keys'
google_on
quiet_job apply
check snapshot "$tmp/before.json"
quiet_job apply
check snapshot "$tmp/after.json"
diff -u "$tmp/before.json" "$tmp/after.json" || fail 'apply with the keys is not idempotent'
echo '  ok: half a pair and a malformed key are refused, one feature works without the other, apply is idempotent'
check turnstile-reset
check google-closed
check google-levels

step 'open registration'
keyless() { TURNSTILE_SITE_KEY='' TURNSTILE_SECRET_KEY='' with_realm "$open_registration" "$@"; }
check snapshot "$tmp/before.json"
for command in apply bootstrap; do
  if keyless "$command"; then fail "$command opened the registration without Turnstile"; fi
  grep -q 'registration is on, so TURNSTILE_SITE_KEY' "$tmp/job.log" || fail 'unclear message without Turnstile'
done
check snapshot "$tmp/after.json"
diff -u "$tmp/before.json" "$tmp/after.json" || fail 'the refused run changed something'
echo '  ok: the job refuses to open the registration without Turnstile and changes nothing'
with_realm "$open_registration" apply
check registration-open
check snapshot "$tmp/before.json"
if keyless apply; then fail 'the job accepted that the keys are gone'; fi
check snapshot "$tmp/after.json"
diff -u "$tmp/before.json" "$tmp/after.json" || fail 'Turnstile was switched off while the registration is on'
echo '  ok: when the keys disappear later, the job fails and Turnstile stays'
with_realm "$open_registration; $password_on_page" apply
check registration-password
quiet_job apply
check registration
TURNSTILE_SECRET_KEY="$(secret)" GOOGLE_CLIENT_SECRET="$(secret)" quiet_job apply
check rotated-keys
compose stop outside >/dev/null 2>&1
quiet_job apply
check turnstile-down
TURNSTILE_SITE_KEY='' TURNSTILE_SECRET_KEY='' GOOGLE_CLIENT_ID='' GOOGLE_CLIENT_SECRET='' UYEPRESS_CLIENT_SECRET='' UYERADIO_CLIENT_SECRET='' UYECAST_CLIENT_SECRET='' UYECAT_CLIENT_SECRET='' \
  quiet_job apply
check without-keys
check optional-clients-off
compose up -d --wait outside >/dev/null 2>&1

step 'restart'
compose restart keycloak >/dev/null 2>&1
compose up -d --wait >/dev/null 2>&1
check temporary-gone
compose logs --no-color keycloak > "$tmp/keycloak.log"
grep -q 'type="LOGIN"' "$tmp/keycloak.log" || fail 'successful logins are not logged'
grep -q 'operationType="CREATE"' "$tmp/keycloak.log" || fail 'admin events are not logged'
job apply > "$tmp/job.log" 2>&1
for name in KC_DB_PASSWORD KC_BOOTSTRAP_ADMIN_CLIENT_SECRET UYE_CONFIG_CLIENT_SECRET GRAFANA_CLIENT_SECRET \
  LEXIKON_CLIENT_SECRET UYEPRESS_CLIENT_SECRET UYERADIO_CLIENT_SECRET UYECAST_CLIENT_SECRET UYECAT_CLIENT_SECRET TURNSTILE_SECRET_KEY GOOGLE_CLIENT_SECRET; do
  if grep -qF "${!name}" "$tmp/keycloak.log" "$tmp/job.log"; then fail "$name is in a log"; fi
done
echo '  ok: login and admin events are logged, secrets are not'
[ "$(grep -c 'Turnstile refused: ' "$tmp/keycloak.log")" -gt 10 ] || fail 'refusals of Turnstile are not logged'
if grep 'rocks.uye.keycloak' "$tmp/keycloak.log" | grep -qE '@|success|192\.0\.2'; then fail 'a refusal logs too much'; fi
check console-export "$tmp/export.json"
for name in TURNSTILE_SECRET_KEY GOOGLE_CLIENT_SECRET; do
  if grep -qF "${!name}" "$tmp/export.json"; then fail "$name is in what the console shows"; fi
done
echo '  ok: refusals are logged without personal data, the keys are not in the console, the export and admin events'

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
