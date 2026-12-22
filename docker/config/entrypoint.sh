#!/usr/bin/env bash
# Applies the baked realm files and handles the one-time first run.
# Secrets come from the environment only and never reach argv or the output.
set -euo pipefail

KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak:8080}"
WAIT_SECONDS="${WAIT_SECONDS:-180}"
REALMS=/config/realms
CONFIG_CLIENT=uye-config

usage() {
  cat <<'USAGE'
usage: keycloak-config <command>
  apply         apply master, uye and uye-internal as the permanent uye-config client
  bootstrap     create uye-config with the temporary account if needed, apply, remove the
                temporary account; safe to repeat, equals `apply` once finished
  create-admin  create the human admin in master and uye-internal; existing users are untouched
USAGE
}

log() { printf 'keycloak-config: %s\n' "$*"; }
die() { printf 'keycloak-config: %s\n' "$*" >&2; exit 1; }

require() {
  local name
  for name in "$@"; do
    [ -n "${!name:-}" ] || die "missing environment variable: $name"
  done
}

# The secrets are generated with `openssl rand -hex 32`; anything else is a wiring mistake.
require_secret() {
  local name
  require "$@"
  for name in "$@"; do
    [[ "${!name}" =~ ^[0-9a-f]{64}$ ]] || die "$name must be 64 lowercase hex characters"
  done
}

wait_ready() {
  local deadline=$((SECONDS + WAIT_SECONDS))
  until curl -sf -m 5 -o /dev/null "$KEYCLOAK_URL/realms/master"; do
    [ "$SECONDS" -lt "$deadline" ] || die "Keycloak is not reachable at $KEYCLOAK_URL"
    sleep 2
  done
}

# login <client-id> <name of the variable with the secret>; sets TOKEN, fails if refused.
login() {
  local response
  TOKEN=''
  response="$(LOGIN_ID="$1" LOGIN_SECRET="${!2}" jq -rn \
      '"grant_type=client_credentials&client_id=\(env.LOGIN_ID|@uri)&client_secret=\(env.LOGIN_SECRET|@uri)"' \
    | curl -sf -m 20 --data @- "$KEYCLOAK_URL/realms/master/protocol/openid-connect/token")" || return 1
  TOKEN="$(jq -er .access_token <<< "$response")"
}

# api <method> <path below /admin/realms> [json body]
api() {
  local args=(-sS --fail -m 30 -X "$1")
  [ $# -lt 3 ] || args+=(-H 'Content-Type: application/json' --data @-)
  # The substitution must be opened by curl itself: its descriptor closes with the command.
  curl "${args[@]}" --config <(printf 'header = "Authorization: Bearer %s"\n' "$TOKEN") \
    "$KEYCLOAK_URL/admin/realms/$2" <<< "${3:-}"
}

# The client can exist without its admin role if an earlier first run was interrupted.
config_client_works() {
  login "$CONFIG_CLIENT" UYE_CONFIG_CLIENT_SECRET && api GET master/clients >/dev/null 2>&1
}

# import <client-id> <secret variable> <file>...
# Nothing is ever deleted: dropping an entity from YAML must not remove users' roles or logins.
import() {
  local client="$1" secret="${!2}" files entity args=()
  shift 2
  files="$(IFS=,; printf '%s' "$*")"
  for entity in authentication-flow group required-action client-scope scope-mapping \
    client-scope-mapping component sub-component identity-provider identity-provider-mapper \
    role client client-authorization-resources client-authorization-policies \
    client-authorization-scopes message-bundles workflow; do
    args+=("--import.managed.$entity=no-delete")
  done
  # No checksum cache: every run also repairs manual drift in the declared settings.
  KEYCLOAK_URL="$KEYCLOAK_URL" KEYCLOAK_LOGINREALM=master \
    KEYCLOAK_GRANTTYPE=client_credentials KEYCLOAK_CLIENTID="$client" KEYCLOAK_CLIENTSECRET="$secret" \
    IMPORT_VARSUBSTITUTION_ENABLED=true IMPORT_CACHE_ENABLED=false IMPORT_FILES_LOCATIONS="$files" \
    java -jar /app/keycloak-config-cli.jar "${args[@]}"
}

apply() {
  log 'applying realms'
  import "$CONFIG_CLIENT" UYE_CONFIG_CLIENT_SECRET \
    "$REALMS/master.yaml" "$REALMS/uye.yaml" "$REALMS/uye-internal.yaml"
  log 'realms applied'
}

cmd_apply() {
  require_secret UYE_CONFIG_CLIENT_SECRET GRAFANA_CLIENT_SECRET LEXIKON_CLIENT_SECRET
  wait_ready
  config_client_works || die "$CONFIG_CLIENT cannot use the Admin API; run bootstrap"
  apply
}

cmd_bootstrap() {
  local id
  require KC_BOOTSTRAP_ADMIN_CLIENT_ID
  require_secret KC_BOOTSTRAP_ADMIN_CLIENT_SECRET UYE_CONFIG_CLIENT_SECRET GRAFANA_CLIENT_SECRET LEXIKON_CLIENT_SECRET
  [ "$KC_BOOTSTRAP_ADMIN_CLIENT_ID" != "$CONFIG_CLIENT" ] || die 'the temporary client needs its own ID'
  wait_ready

  if ! config_client_works; then
    login "$KC_BOOTSTRAP_ADMIN_CLIENT_ID" KC_BOOTSTRAP_ADMIN_CLIENT_SECRET \
      || die "neither $CONFIG_CLIENT nor the temporary account can log in; see README, Recovery"
    log "creating $CONFIG_CLIENT with the temporary account"
    import "$KC_BOOTSTRAP_ADMIN_CLIENT_ID" KC_BOOTSTRAP_ADMIN_CLIENT_SECRET "$REALMS/master.yaml"
    config_client_works || die "$CONFIG_CLIENT was created but cannot use the Admin API"
  fi

  apply

  # Last step, so an interrupted run always keeps a working way in.
  login "$CONFIG_CLIENT" UYE_CONFIG_CLIENT_SECRET || die "$CONFIG_CLIENT cannot log in"
  id="$(api GET master/clients | jq -r '.[] | select(.clientId == env.KC_BOOTSTRAP_ADMIN_CLIENT_ID) | .id')"
  if [ -n "$id" ]; then
    api DELETE "master/clients/$id"
    log 'temporary account removed'
  fi
  log 'bootstrap complete'
}

# create_user <realm> <group>: one atomic request, so a retry never finds a half-made user.
create_user() {
  local users body
  users="$(api GET "$1/users?exact=true&username=$(jq -rn 'env.UYE_ADMIN_USERNAME|@uri')")"
  if [ "$(jq length <<< "$users")" -ne 0 ]; then
    log "$1: user already exists, left unchanged"
    return
  fi
  body="$(GROUP="$2" jq -n '{
    username: env.UYE_ADMIN_USERNAME, email: env.UYE_ADMIN_EMAIL, emailVerified: true, enabled: true,
    groups: [env.GROUP],
    credentials: [{type: "password", value: env.UYE_ADMIN_TEMP_PASSWORD, temporary: true}],
    requiredActions: ["UPDATE_PASSWORD", "CONFIGURE_TOTP", "CONFIGURE_RECOVERY_AUTHN_CODES"]
  }')"
  api POST "$1/users" "$body"
  log "$1: user created; password change and MFA setup are required at first login"
}

cmd_create_admin() {
  require UYE_ADMIN_USERNAME UYE_ADMIN_EMAIL UYE_ADMIN_TEMP_PASSWORD
  require_secret UYE_CONFIG_CLIENT_SECRET
  wait_ready
  config_client_works || die "$CONFIG_CLIENT cannot use the Admin API; run bootstrap"
  create_user master /platform-admins
  create_user uye-internal /grafana-admins
}

case "${1:-}" in
  apply) cmd_apply ;;
  bootstrap) cmd_bootstrap ;;
  create-admin) cmd_create_admin ;;
  -h | --help | help) usage ;;
  *) usage >&2; exit 2 ;;
esac
