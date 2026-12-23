#!/usr/bin/env bash
# Our themes in a real browser: every login flow in every theme, against the real Keycloak.
# TEST_SHOTS=<directory> keeps a picture of every page at both widths and in every colour scheme.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

# Passkeys need a secure context, and localhost is one without TLS.
export KC_HOSTNAME="http://localhost:$KEYCLOAK_PORT" WEBAUTHN_RP_ID=localhost
unset LOGIN_THEME

step 'build and start'
compose --profile job build --quiet
compose up -d --wait >/dev/null 2>&1
job bootstrap > "$tmp/job.log" 2>&1
export TEST_INVITED_EMAIL=guest@example.com
UYE_INVITE_EMAIL="$TEST_INVITED_EMAIL" job invite > "$tmp/job.log" 2>&1

# browser <projects> [arguments]: --pass-with-no-tests, because a filter can leave one part empty.
browser() { (cd "$root/theme" && pnpm exec playwright test --pass-with-no-tests "$@"); }

step 'as released, without the keys of Cloudflare and Google'
browser --project=released "$@"

step 'with the keys and open registration'
turnstile_on
google_on
with_realm "$open_registration" apply
browser --project=themes --project=switches "$@"
