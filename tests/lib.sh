# shellcheck shell=bash
# A disposable stack: own Compose project, ports, volume and random secrets.
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
project="keycloak-test-$$"

secret() { openssl rand -hex 32; }
# --env-file /dev/null keeps the developer's docker/.env out of the tests.
compose() {
  docker compose --env-file /dev/null -p "$project" -f "$root/docker/docker-compose.yml" \
    -f "$root/tests/docker-compose.yml" "$@"
}
job() { compose run --rm -T config "$@"; }
check() { python3 "$root/tests/checks.py" "$@"; }
# The two lines of uye.yaml that are switches; see README, "Registration, Turnstile and Google". The
# job gets the file $tmp/uye.yaml, where both are off whatever is released. So a release can change
# either line without a change in the tests, which cover both positions.
# shellcheck disable=SC2034
open_registration='s/^registrationAllowed: false$/registrationAllowed: true/'
# shellcheck disable=SC2034
password_on_page='s/^\( *always_set_password_on_register_form\): "false"$/\1: "true"/'
switches_off() {
  sed -e 's/^registrationAllowed: true$/registrationAllowed: false/' \
    -e 's/^\( *always_set_password_on_register_form\): "true"$/\1: "false"/' "$@" > "$tmp/uye.yaml"
}
# with_realm <sed expression> <command of the job>: run the job with a changed uye.yaml.
with_realm() {
  local status=0
  mv "$tmp/uye.yaml" "$tmp/uye.off.yaml"
  sed "$1" "$tmp/uye.off.yaml" > "$tmp/uye.yaml"
  if cmp -s "$tmp/uye.yaml" "$tmp/uye.off.yaml"; then fail "'$1' changes nothing"; fi
  shift
  job "$@" > "$tmp/job.log" 2>&1 || status=$?
  mv "$tmp/uye.off.yaml" "$tmp/uye.yaml"
  return "$status"
}
# With the end of the build log on failure; --quiet would hide why Maven or pnpm stopped.
build() {
  compose --profile job --progress plain build > "$tmp/build.log" 2>&1 \
    || { tail -n 60 "$tmp/build.log"; fail 'the images do not build'; }
}
step() { printf '\n== %s\n' "$*"; }
fail() { printf 'FAILED: %s\n' "$*" >&2; exit 1; }

cleanup() {
  local status=$?
  if [ "$status" -ne 0 ]; then
    [ ! -s "$tmp/job.log" ] || { echo '--- last job output'; tail -n 40 "$tmp/job.log"; }
    echo '--- keycloak warnings'
    compose logs --no-color keycloak 2>/dev/null | grep -E 'WARN|ERROR' \
      | grep -v 'full-scope-allowed' | tail -n 8 | cut -c1-400 || true
  fi
  compose --profile job down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$tmp"
  exit "$status"
}
trap cleanup EXIT

switches_off "$root/docker/config/realms/uye.yaml"

export KEYCLOAK_PORT="${TEST_KEYCLOAK_PORT:-18016}" MAILPIT_PORT="${TEST_MAILPIT_PORT:-18025}"
export KC_HOSTNAME=https://auth.uye.rocks WEBAUTHN_RP_ID=uye.rocks
# The checks read plain HTML forms, which our themes build in the browser; tests/browser.sh tests those.
export LOGIN_THEME=keycloak.v2
export KC_BOOTSTRAP_ADMIN_CLIENT_ID=uye-bootstrap
KC_DB_PASSWORD="$(secret)"
KC_BOOTSTRAP_ADMIN_CLIENT_SECRET="$(secret)"
UYE_CONFIG_CLIENT_SECRET="$(secret)"
GRAFANA_CLIENT_SECRET="$(secret)"
LEXIKON_CLIENT_SECRET="$(secret)"
UYEPRESS_CLIENT_SECRET="$(secret)"
UYERADIO_CLIENT_SECRET="$(secret)"
UYECAST_CLIENT_SECRET="$(secret)"
UYECAT_CLIENT_SECRET="$(secret)"
export KC_DB_PASSWORD KC_BOOTSTRAP_ADMIN_CLIENT_SECRET UYE_CONFIG_CLIENT_SECRET GRAFANA_CLIENT_SECRET LEXIKON_CLIENT_SECRET UYEPRESS_CLIENT_SECRET UYERADIO_CLIENT_SECRET UYECAST_CLIENT_SECRET UYECAT_CLIENT_SECRET
# Quotes and $ prove that the password is passed on literally.
# shellcheck disable=SC2016
export UYE_ADMIN_USERNAME=first-admin UYE_ADMIN_EMAIL=first-admin@example.com UYE_ADMIN_TEMP_PASSWORD='temp "pass" $word'

# Cloudflare and Google, see tests/outside.py. The job gets their
# values only after turnstile_on and google_on.
export TEST_DIR="$tmp" OUTSIDE_TURNSTILE_SITE_KEY=test-site-key
OUTSIDE_GOOGLE_CLIENT_ID="$(secret).apps.googleusercontent.com"
OUTSIDE_TURNSTILE_SECRET_KEY="$(secret)"
OUTSIDE_GOOGLE_CLIENT_SECRET="$(secret)"
export OUTSIDE_GOOGLE_CLIENT_ID OUTSIDE_TURNSTILE_SECRET_KEY OUTSIDE_GOOGLE_CLIENT_SECRET
cp "$root/tests/outside.py" "$tmp/"
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=outside -keyout "$tmp/outside.key" -out "$tmp/outside.pem" \
  -addext 'subjectAltName=DNS:challenges.cloudflare.com,DNS:*.google.com,DNS:*.googleapis.com' 2>/dev/null
chmod 0644 "$tmp"/outside.*
turnstile_on() {
  export TURNSTILE_SITE_KEY="$OUTSIDE_TURNSTILE_SITE_KEY" TURNSTILE_SECRET_KEY="$OUTSIDE_TURNSTILE_SECRET_KEY"
}
google_on() {
  export GOOGLE_CLIENT_ID="$OUTSIDE_GOOGLE_CLIENT_ID" GOOGLE_CLIENT_SECRET="$OUTSIDE_GOOGLE_CLIENT_SECRET"
}
