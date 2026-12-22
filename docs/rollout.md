# Rollout log

Short handoff between stages. README holds the contract; this file records state and decisions.

## Stage 1A: infra-keycloak

Status: merged, released and installed on `uye-home` at `2d8fef8`.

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

- Overwrite the forwarding headers listed in README, "keycloak". Keycloak trusts them from any peer.

### For infra-observability

- Grafana values: README, "Grafana". Example mapping: `contains(roles[*], 'admin') && 'Admin' || contains(roles[*], 'editor') && 'Editor' || contains(roles[*], 'viewer') && 'Viewer'` with `role_attribute_strict = true`. Tested with Grafana 13.2.4 in stage 1C.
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

Status: done. [infra-postgres#9](https://github.com/uye-ltd/infra-postgres/pull/9), [infra-ansible#10](https://github.com/uye-ltd/infra-ansible/pull/10) and [infra-ansible#11](https://github.com/uye-ltd/infra-ansible/pull/11) are merged. The group `infra-keycloak` is `ok`, the three realms answer on `127.0.0.1:8016` and the temporary account is gone.

### What was added

- The `keycloak` tenant, and the direct-connection exception in the tenant contract.
- Group `infra-keycloak`, networks `auth-net` and `keycloak-egress`, the manifest, secrets, `playbooks/keycloak.yml` and the hook `uye-keycloak-sync`. Details are in the infra-ansible README, "Keycloak".
- `tasks/postgres.yml` provisions tenants before the PgBouncer check. Without this, any new tenant failed `postgres.yml` while the pooled runtime was on.

### Install order, for a new host

1. Tenant in infra-postgres, `postgres.yml`, `edge-prepare.yml`, `wireguard.yml`, then `keycloak.yml` in a terminal; it prompts for the first administrator. Run each with `--check --diff` first. On a first `--check`, `keycloak.yml` skips its own release step.
2. Playbooks copy files from the local checkouts of infra-postgres, infra-mongodb and infra-rabbitmq, so keep those on an up-to-date `main`.
3. `uye_deploy_keycloak_enabled: true` in infra-ansible `host_vars` right after the install (done for `uye-home`). Without it any other `uye_deploy` playbook drops the group from `targets.json`.

### Decisions beyond the plan

- Keycloak joins `telemetry-net` as well, as the telemetry contract requires.
- The hook passes values with `docker run --env NAME`, not `--env-file`; the file is validated first.
- The hook deletes its success record before each run, so a failed change followed by a revert runs again.
- After restoring the database, use `-e keycloak_force_bootstrap=true`; the hook cannot notice a restore.

## Stage 1C: infra-edge, Grafana login, metrics

Status: pull requests open, nothing merged or run: [infra-edge#10](https://github.com/uye-ltd/infra-edge/pull/10), [infra-ansible#12](https://github.com/uye-ltd/infra-ansible/pull/12), [infra-observability#8](https://github.com/uye-ltd/infra-observability/pull/8), [infra-telemetry#8](https://github.com/uye-ltd/infra-telemetry/pull/8).

### Order

1. Merge the infra-keycloak pull request with this entry first or much later. Every merge here releases new images and restarts Keycloak.
2. Merge infra-edge#10 and wait for `ok`. `https://auth.uye.rocks` must work before Grafana sends anyone there. The edge container is recreated: all sites pause for a few seconds.
3. Merge infra-ansible#12, update the checkout and run `observability.yml` (`--check --diff` first). It installs the new Grafana manifest and secret mapping; the running Grafana is not touched.
4. Merge infra-observability#8. The new image makes the executor recreate Grafana with that manifest. In the opposite order Grafana would show the Keycloak button without the secret and the network, and would stay so until the next image. The other three services of that repository are recreated too.
5. infra-telemetry#8 at any time.

Then check: login with the first administrator, the local `admin` login, 403 for `auth.uye.rocks` from outside LAN and VPN, `up{job="keycloak"} == 1` in Prometheus.

### Decisions beyond the plan

- **No linking by email.** `oauth_allow_insecure_email_lookup` stays off; Grafana links accounts by Keycloak user ID. With the lookup on, whoever controls an address in Keycloak would take over the Grafana account with that address, including the local admin. A Keycloak user with the username `admin` or the email of an existing Grafana user is therefore refused. Do not name the first administrator `admin`.
- **Refresh tokens are on.** Disabling a user or ending the session in Keycloak ends the Grafana session within about 5 minutes. In return, a refresh that fails while Keycloak restarts logs the user out; the Keycloak session survives, so one click brings them back. A removed role applies at the next login; end the Keycloak session too.
- Grafana checks the ID token signature against the JWKS on `auth-net`.
- Keycloak also trusts `X-Forwarded-Prefix`, which the contract did not mention. The edge clears it.
- The edge never logs query strings of `auth.uye.rocks` and of Grafana's login callback. Upstream errors of both appear only in the access log. **A new login callback, such as uye-gate's `/auth/callback` in stage 3, needs a line in both maps of `nginx/conf.d/logging.conf` and `error_log ... crit`.**
- `cookie_samesite = strict` in Grafana works, because both hosts are the same site.

### For later stages

- `infra-observability/tests/login.sh` pins the Keycloak images and a commit of this repository, whose Compose file and `tests/keycloak_client.py` and `tests/checks.py` it uses. Update the pins after changing the realm.
- Stage 4 opens only parts of `auth.uye.rocks`; today `private-sites-access.conf` covers the whole site.
