#!/usr/bin/env bash
# Applies the baked realm files and handles the one-time first run.
# Secrets and personal data come from the environment only and never reach argv or the output.
set -euo pipefail

KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak:8080}"
WAIT_SECONDS="${WAIT_SECONDS:-180}"
REALMS=/config/realms
CONFIG_CLIENT=uye-config
INVITATION_SECONDS=259200 # 3 days

usage() {
  cat <<'USAGE'
usage: keycloak-config <command>
  apply         apply master, uye and uye-internal as the permanent uye-config client
  bootstrap     create uye-config with the temporary account if needed, apply, remove the
                temporary account; safe to repeat, equals `apply` once finished
  create-admin  create the human admin in master and uye-internal; existing users are untouched
  invite        create a user in uye if needed, grant access to Lexikon and let Keycloak mail a
                link that verifies the address and sets the password; safe to repeat. An account
                whose address was never verified is replaced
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

# optional_pair <variable> <variable>: true if both are set, false if none is, otherwise an error.
optional_pair() {
  local name
  if [ -z "${!1:-}${!2:-}" ]; then
    unset "$@" # an empty value would hide the default in the realm file
    return 1
  fi
  require "$@"
  for name in "$@"; do
    # The values go into YAML; the keys of Cloudflare and Google have nothing else in them.
    [[ "${!name}" =~ ^[A-Za-z0-9._-]+$ ]] || die "$name has unexpected characters"
  done
}

# What stays off in uye until its keys exist. Runs before the first change, so a server with open
# registration that loses the keys keeps its last configuration, which is the protected one.
optional_features() {
  unset RESET_FIRST_STEP GOOGLE_ENABLED
  if optional_pair TURNSTILE_SITE_KEY TURNSTILE_SECRET_KEY; then
    export RESET_FIRST_STEP=uye-reset-turnstile
    log 'Turnstile: on'
  elif grep -qx 'registrationAllowed: false' "$REALMS/uye.yaml"; then
    log 'Turnstile: off, no keys'
  else
    die 'registration is on, so TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY are required; nothing was changed'
  fi
  if optional_pair GOOGLE_CLIENT_ID GOOGLE_CLIENT_SECRET; then
    export GOOGLE_ENABLED=true
    log 'Google: on'
  else
    log 'Google: off, no keys'
  fi
  optional_client uyepress
  optional_client uyeradio
  optional_client uyecast
  optional_client uyecat
}

# optional_client <client-id>: a client that stays disabled until its secret exists.
optional_client() {
  local secret="${1^^}_CLIENT_SECRET" enabled="${1^^}_ENABLED"
  unset "$enabled"
  if [ -n "${!secret:-}" ]; then
    require_secret "$secret"
    export "$enabled=true"
    log "$1: on"
  else
    unset "$secret"
    log "$1: off, no secret"
  fi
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
  # The URL goes in there too, because it can contain an email address.
  curl "${args[@]}" --config <(printf 'url = "%s"\nheader = "Authorization: Bearer %s"\n' \
    "$KEYCLOAK_URL/admin/realms/$2" "$TOKEN") <<< "${3:-}"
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
  optional_features
  wait_ready
  config_client_works || die "$CONFIG_CLIENT cannot use the Admin API; run bootstrap"
  apply
}

cmd_bootstrap() {
  local id
  require KC_BOOTSTRAP_ADMIN_CLIENT_ID
  require_secret KC_BOOTSTRAP_ADMIN_CLIENT_SECRET UYE_CONFIG_CLIENT_SECRET GRAFANA_CLIENT_SECRET LEXIKON_CLIENT_SECRET
  [ "$KC_BOOTSTRAP_ADMIN_CLIENT_ID" != "$CONFIG_CLIENT" ] || die 'the temporary client needs its own ID'
  optional_features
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

find_by_email() { api GET "uye/users?exact=true&email=$(jq -rn 'env.UYE_INVITE_EMAIL|@uri')" | jq -c '.[0] // empty'; }

cmd_invite() {
  local user id client role logins links
  require UYE_INVITE_EMAIL
  require_secret UYE_CONFIG_CLIENT_SECRET
  export UYE_INVITE_EMAIL="${UYE_INVITE_EMAIL,,}" # Keycloak stores addresses in lower case
  [[ "$UYE_INVITE_EMAIL" =~ ^[^@[:space:]]+@[^@[:space:]]+$ ]] || die 'UYE_INVITE_EMAIL is not an email address'
  wait_ready
  config_client_works || die "$CONFIG_CLIENT cannot use the Admin API; run bootstrap"

  user="$(find_by_email)"
  # Somebody disabled this account on purpose.
  [ "$(jq .enabled <<< "$user")" != false ] || die 'uye: the user is disabled, left unchanged'
  # Nobody could log in to an account before its address was verified, and anybody could have
  # registered it. So nothing it has is trusted: not a password, a second factor or a linked identity.
  # Users cannot get back into that state themselves; see editUsernameAllowed in the realm file.
  if [ "$(jq .emailVerified <<< "$user")" = false ]; then
    api DELETE "uye/users/$(jq -er .id <<< "$user")"
    log 'uye: removed the account with this address, which was never verified'
    user=''
  fi
  if [ -n "$user" ]; then
    log 'uye: user already exists'
  else
    api POST uye/users "$(jq -n '{
      username: env.UYE_INVITE_EMAIL, email: env.UYE_INVITE_EMAIL, emailVerified: false, enabled: true
    }')" || die 'uye: Keycloak refused the address'
    log 'uye: user created'
    user="$(find_by_email)"
  fi
  id="$(jq -er .id <<< "$user")"

  client="$(api GET 'uye/clients?clientId=lexikon' | jq -er '.[0].id')" || die 'uye: no client lexikon; run bootstrap'
  role="$(api GET "uye/clients/$client/roles/access" | jq -c '[.]')"
  api POST "uye/users/$id/role-mappings/clients/$client" "$role"
  log 'uye: access to lexikon granted'

  # Whoever can log in already keeps everything. For the others opening the link verifies the address.
  logins="$(api GET "uye/users/$id/credentials" | jq '[.[] | select(.type == "password" or (.type | startswith("webauthn")))] | length')"
  links="$(api GET "uye/users/$id/federated-identity" | jq length)"
  if [ "$((logins + links))" -ne 0 ]; then
    log 'uye: the user can log in already, no mail sent'
    return
  fi
  # With the client the last page links to its site.
  api PUT "uye/users/$id/execute-actions-email?client_id=lexikon&lifespan=$INVITATION_SECONDS" '["VERIFY_EMAIL", "UPDATE_PASSWORD"]' \
    || die 'uye: Keycloak could not send the mail; repeat this command'
  log "uye: invitation sent, the link works for $((INVITATION_SECONDS / 86400)) days"
}

case "${1:-}" in
  apply) cmd_apply ;;
  bootstrap) cmd_bootstrap ;;
  create-admin) cmd_create_admin ;;
  invite) cmd_invite ;;
  -h | --help | help) usage ;;
  *) usage >&2; exit 2 ;;
esac
