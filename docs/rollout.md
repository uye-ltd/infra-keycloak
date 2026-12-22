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

## Stage 1B: infra-postgres and infra-ansible

Status: pull requests [infra-postgres#9](https://github.com/uye-ltd/infra-postgres/pull/9) and [infra-ansible#10](https://github.com/uye-ltd/infra-ansible/pull/10) open; no playbook has run. Stage 1A is merged and both images are published.

### What was added

- The `keycloak` tenant, and the direct-connection exception in the tenant contract.
- Group `infra-keycloak`, networks `auth-net` and `keycloak-egress`, the manifest, secrets, `playbooks/keycloak.yml` and the hook `uye-keycloak-sync`. Details are in the infra-ansible README, "Keycloak".
- `tasks/postgres.yml` provisions tenants before the PgBouncer check. Without this, any new tenant failed `postgres.yml` while the pooled runtime was on.

### Order

1. Merge infra-ansible#10 (no effect on the server) and infra-postgres#9 (new images: the executor restarts Postgres). Wait until `/run/uye-deploy/status.json` shows `ok` for `infra-postgres` with the new SHA.
2. Update the local `main` of infra-ansible and infra-postgres; infra-mongodb and infra-rabbitmq must be on an up-to-date `main` too, because playbooks copy files from them.
3. `postgres.yml`, `edge-prepare.yml`, `wireguard.yml`, then `keycloak.yml` in a terminal; it prompts for the first administrator. Before each, run it with `--check --diff`. On a first `--check`, `keycloak.yml` skips its own release step.
4. **Follow-up:** set `uye_deploy_keycloak_enabled: true` in infra-ansible `host_vars` right after the first install. Until then any other `uye_deploy` playbook drops the group from `targets.json`.
5. infra-edge and infra-observability.

### For infra-edge

- Upstream `127.0.0.1:8016`. The certificate must include `auth.uye.rocks` before the site is merged. Overwrite the forwarded headers as described in stage 1A.

### For infra-observability and Grafana

- The secret is `/etc/uye-deploy/secrets/grafana-oauth-client-secret`. Map it in `uye_deploy_group_observability` `secrets` as `GRAFANA_OAUTH_CLIENT_SECRET` or similar, and pass it as a Compose secret like the other two.
- In infra-ansible `files/compose/grafana.yml`, add the external network `auth-net`, keep `observability-net`, and require `uye_deploy_keycloak_enabled`, because the secret and the network exist only then.
- The executor recreates a service only when its image changes. Install the new manifest first (`observability.yml`), then merge the infra-observability image change.

### For infra-telemetry

- Keycloak's metrics are not scraped yet. `discovery.docker` in `docker/alloy-node/config.alloy` keeps only the alphabetically first network of a container, here `auth-net`. It needs `match_first_network = false`; the existing `telemetry-net` rule then selects the right target. Login events reach Loki without this.

### Decisions beyond the plan

- Keycloak joins `telemetry-net` as well, as the telemetry contract requires.
- The hook passes values with `docker run --env NAME`, not `--env-file`; the file is validated first.
- The hook deletes its success record before each run, so a failed change followed by a revert runs again.
- After restoring the database, use `-e keycloak_force_bootstrap=true`; the hook cannot notice a restore.
