#!/usr/bin/env bash
# Start the previous release, create real state, then upgrade to the working tree on the same
# database. Skips when nothing has been released. Override: PREVIOUS_KEYCLOAK_IMAGE and
# PREVIOUS_KEYCLOAK_CONFIG_IMAGE.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

pull() {
  docker image inspect "$1" >/dev/null 2>&1 && [[ "$1" != *:latest ]] && return 0
  docker pull -q "$1" >/dev/null 2> "$tmp/pull.err"
}

old_keycloak="${PREVIOUS_KEYCLOAK_IMAGE:-ghcr.io/uye-ltd/keycloak:latest}"
old_config="${PREVIOUS_KEYCLOAK_CONFIG_IMAGE:-ghcr.io/uye-ltd/keycloak-config:latest}"
for image in "$old_keycloak" "$old_config"; do
  if ! pull "$image"; then
    # GHCR answers "denied" for a package that does not exist or is not public.
    if [[ -z "${PREVIOUS_KEYCLOAK_IMAGE:-}" ]] && grep -qiE 'denied|unauthorized|not found|manifest unknown' "$tmp/pull.err"; then
      echo "::notice::upgrade test skipped: no public previous release at $image"
      exit 0
    fi
    cat "$tmp/pull.err" >&2
    fail "cannot pull $image"
  fi
done

step "previous release: $old_keycloak"
export KEYCLOAK_IMAGE="$old_keycloak" KEYCLOAK_CONFIG_IMAGE="$old_config"
docker run --rm --entrypoint cat "$old_config" /config/realms/uye.yaml > "$tmp/released.yaml"
switches_off "$tmp/released.yaml"
compose up -d --wait >/dev/null 2>&1
job bootstrap > "$tmp/job.log" 2>&1
job create-admin > "$tmp/job.log" 2>&1
check seed-release "$tmp/seed.json"

step 'upgrade to the working tree'
unset KEYCLOAK_IMAGE KEYCLOAK_CONFIG_IMAGE
switches_off "$root/docker/config/realms/uye.yaml"
build
compose up -d --wait >/dev/null 2>&1
check check-release "$tmp/seed.json"
job bootstrap > "$tmp/job.log" 2>&1
check config-works
check settings
check temporary-gone
check check-release "$tmp/seed.json"
check upgraded-profile
check upgraded-session "$tmp/seed.json"
# An administrator created by the previous release must not need mail to log in.
check human-admin

echo
echo 'upgrade checks passed'
