# AGENTS.md — infra-keycloak

## Ownership and delivery

This repository owns the Keycloak image, the realm configuration and the job that applies it. `infra-ansible` owns manifests, secrets, networks and the sync hook; `infra-postgres` owns the tenant database; `infra-edge` owns TLS and access rules. README holds the runtime contract. Update it, `docs/rollout.md` and the consumers together.

CI signs and promotes only from protected `main`; a merge is a production release. The executor needs: workflow `ci.yml`, SHA tag equal to `latest`, a keyless cosign signature, the label `org.opencontainers.image.revision`, and a single manifest (`provenance: false`, `sbom: false`). CI never connects to the server. The GHCR packages must be public.

## Rules

- The repository is public. No personal data and no secrets, not even examples that look real. Secrets enter YAML only as `$(env:NAME)`, and `entrypoint.sh` must list each one in `require_secret`.
- Never declare people in realm files. Only service accounts belong under `users`.
- Keep every `import.managed.*` setting at `no-delete`. Removing something from YAML must never remove a user's role, client or passkey.
- `master` and `uye-internal` share one MFA block; edit both. `tests/lint_realms.py` compares them.
- The MFA flow must refuse a password alone, also for an account that has only a passkey. Do not replace `browser-mfa` with a flow that offers TOTP setup to such an account.
- A password reset must ask for an existing second factor and open no session. `reset-credentials-mfa` is the same in all three realms; the built-in reset flow also resets TOTP.
- `master` gets no mail server, no reset and no email verification.
- Any new client: exact `https` redirect URIs, PKCE S256, `fullScopeAllowed: false` with explicit scope mappings, no password grant.
- Do not change `webAuthnPolicyPasswordlessRpId`; every passkey depends on it.
- `bootstrap` must stay repeatable. The temporary account is deleted last. Secrets never reach argv or output.
- Build options (`KC_DB`, features, health, metrics, event metrics) go in the builder stage; runtime options go in the final stage. `start --optimized` exits if a build option differs at runtime.
- Both `FROM` lines in `docker/keycloak/Dockerfile` use one digest.

## Checks

```bash
make lint            # Compose, shellcheck, realm rules, promotion rules; needs Docker
tests/stack.sh       # bootstrap, interruption, idempotence, drift, logins; about 3 minutes
tests/upgrade.sh     # previous release to working tree; skips when there is no release
```

Tests use their own Compose project, ports 18016 and 18025, so run one at a time (`TEST_KEYCLOAK_PORT`, `TEST_MAILPIT_PORT`), random secrets and a throwaway volume. `tests/keycloak_client.py` acts as the browser, the TOTP app and the passkey, with the Python standard library and `openssl`. A new login rule needs a check in `tests/checks.py` that fails without it.

Use Conventional Commits without attribution to tools. Never push to `main`.
