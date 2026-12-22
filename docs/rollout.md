# Rollout log

Short handoff between stages. README holds the contract; this file records state and decisions.

## Stage 1A: infra-keycloak

Status: branch `feat/keycloak`, pull request open, nothing released or deployed.

### For infra-postgres

- Tenant `keycloak`: `CONNECTION_LIMIT=20`, no extensions. Keycloak migrates its own schema, so it connects directly as `keycloak_owner` with a pool of 15, not through PgBouncer.

### For infra-ansible

- Group `infra-keycloak`, repository `uye-ltd/infra-keycloak`, workflow `ci.yml`. Images: `keycloak` with a service, `keycloak-config` without one.
- Server container: environment, tmpfs, port `127.0.0.1:8016:8080` and memory limit from README, "Runtime contract". Copy the block as is; CI runs the same one. The first start needs up to 120 s for health, so check it against the executor's 180 s limit.
- Secrets, each `openssl rand -hex 32`, created once: `KC_BOOTSTRAP_ADMIN_CLIENT_SECRET`, `UYE_CONFIG_CLIENT_SECRET`, `GRAFANA_CLIENT_SECRET`. `KC_DB_PASSWORD` is the tenant's owner password.
- The server gets `KC_DB_PASSWORD` and `KC_BOOTSTRAP_ADMIN_CLIENT_SECRET` only. The job gets the three created secrets and `KC_BOOTSTRAP_ADMIN_CLIENT_ID=uye-bootstrap`. Use separate env files.
- Sync hook: always run `bootstrap` with the accepted digest, on `auth-net`. It covers the first run, an interrupted run and every later change. Run it when the digest or a secret changed, and record success only after exit code 0. Allow at least 300 s: 180 s of waiting plus about 30 s of work.
- `create-admin` belongs in the playbook, not in the hook. Its three `UYE_ADMIN_*` values come from the operator and must not be stored on the server. Repeating it is harmless.
- Changing `UYE_CONFIG_CLIENT_SECRET` alone breaks the job; see README, "Recovery". Changing the Grafana secret needs both sides and one `bootstrap`.
- Do not set `WEBAUTHN_RP_ID` or publish port 9000.

### For infra-edge

- Overwrite `X-Forwarded-For`, `X-Forwarded-Proto` and `X-Forwarded-Host`. Keycloak trusts them from any peer.

### For infra-observability

- Grafana values: README, "Grafana". Example mapping: `contains(roles[*], 'admin') && 'Admin' || contains(roles[*], 'editor') && 'Editor' || contains(roles[*], 'viewer') && 'Viewer'` with `role_attribute_strict = true`. This expression has not been tested with Grafana yet.
- `create-admin` puts the owner in `/grafana-admins`. Other users get a client role of `grafana` by hand in the console.
- Login events are in the container log (category `org.keycloak.events`) and counted in the metrics on port 9000.

### Decisions beyond the plan

- `browser-mfa` never offers TOTP setup to an account that has a passkey. The obvious flow, a required OTP step, would let a stolen password enrol a new device there.
- An account with no second factor can still enrol one after entering its password. New accounts are therefore protected by the temporary password until the first login.
- "Remember me" is on in `uye` and `uye-internal`; without it the browser drops the session cookie when it closes.
- The password grant is off for `admin-cli` in every realm, so `kcadm` needs a service account.
- The SCIM API, new and on by default in 26.8, is disabled in the build.
- Clustering is off (`KC_CACHE=local`): one node, sessions are in Postgres.
- keycloak-config-cli `6.6.0-26.8.1` is the newest build; there is none for 26.8.4. CI runs this pair.

### Left for later stages

- Stage 2: `smtpServer`, `verifyEmail`, `resetPasswordAllowed`. The reset flow in `uye-internal` must keep the second factor.
- Stage 4: registration, Google, Turnstile, themes. The Dockerfile marks where the jars go.
