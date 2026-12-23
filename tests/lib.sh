# shellcheck shell=bash
# A disposable stack: own Compose project, ports, volume and random secrets.
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
project="keycloak-test-$$"

secret() { openssl rand -hex 32; }
# --env-file /dev/null keeps the developer's docker/.env out of the tests.
compose() { docker compose --env-file /dev/null -p "$project" -f "$root/docker/docker-compose.yml" "$@"; }
job() { compose run --rm -T config "$@"; }
check() { python3 "$root/tests/checks.py" "$@"; }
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
export KC_DB_PASSWORD KC_BOOTSTRAP_ADMIN_CLIENT_SECRET UYE_CONFIG_CLIENT_SECRET GRAFANA_CLIENT_SECRET LEXIKON_CLIENT_SECRET
# Quotes and $ prove that the password is passed on literally.
# shellcheck disable=SC2016
export UYE_ADMIN_USERNAME=first-admin UYE_ADMIN_EMAIL=first-admin@example.com UYE_ADMIN_TEMP_PASSWORD='temp "pass" $word'
