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

Status: merged and live: [infra-edge#10](https://github.com/uye-ltd/infra-edge/pull/10), [infra-ansible#12](https://github.com/uye-ltd/infra-ansible/pull/12), [infra-telemetry#8](https://github.com/uye-ltd/infra-telemetry/pull/8), [infra-observability#8](https://github.com/uye-ltd/infra-observability/pull/8) and [infra-observability#11](https://github.com/uye-ltd/infra-observability/pull/11).

Checked on the server: `auth.uye.rocks` answers on LAN and with 403 from outside, the edge log redacts query strings, Keycloak metrics are up, and Grafana's Keycloak button leads to the login form of `uye-internal`. The first administrator exists and has logged in to Grafana through Keycloak.

- infra-observability#11: Grafana replaced its bundled data source plugins from the internet at every start and could lose one when the 64 MB `/tmp` was full. This caused the unstable stack test. `preinstall_auto_update` is now `false`.
- The executor status `cosign failed (11)` means that the newest commit on `main` has no published image yet: CI is running or has failed. It clears after the release.

### Order used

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

## Stage 2: outgoing mail

Status: merged and live: [uye-mail#1](https://github.com/uye-ltd/uye-mail/pull/1), [infra-ansible#13](https://github.com/uye-ltd/infra-ansible/pull/13), [infra-keycloak#6](https://github.com/uye-ltd/infra-keycloak/pull/6), [infra-observability#12](https://github.com/uye-ltd/infra-observability/pull/12). Open: delivery of a real mail, the first check below.

### Order used

1. Protect `main` of uye-mail (required checks `lint` and `stack`) and merge uye-mail#1. Wait for CI, then make the GHCR package `uye-mail-relay` public. Nothing runs on the server yet.
2. Merge infra-ansible#13, update the checkout and run `uye-mail.yml` (`--check --diff` first) on the machine with the Keychain item `uye-mail-brevo-smtp`. It creates `mail-net`, installs Keycloak's new manifest and starts the relay. The running Keycloak is not touched.
3. Set `uye_deploy_uye_mail_enabled: true` in infra-ansible `host_vars`. Until then any other `uye_deploy` playbook drops the group from `targets.json`.
4. Merge the infra-keycloak pull request. The executor recreates a service only when its image changes, and here it does: Keycloak restarts with the new manifest, on `mail-net`, and only then the hook applies the realms. Logins pause for about a minute. Merged before step 2, Keycloak would run without `mail-net` and lose every mail until its next release.
5. infra-observability#12 at any time; it recreates the four services there.

Then check: a password reset in `uye-internal` arrives in Gmail with `dkim=pass` and `dmarc=pass`, `up{job="uye-mail"} == 1`, and the relay log shows `Verified TLS connection` and `status=sent`.

### Decisions beyond the plan

- **Own reset flow in all realms.** Keycloak's built-in flow resets TOTP by email. `reset-credentials-mfa` asks for an existing second factor first and opens no session. `uye` uses it too, because the uyepress administrator will live there.
- **`master` has no mail**, so mail trouble or a stolen mailbox cannot affect the server administrator.
- `mail-net` belongs to the infra-keycloak group in infra-ansible. Keycloak's manifest names the network, so it must exist even where uye-mail is not installed.
- `mail-net` has a fixed subnet, `172.22.2.0/24`: the relay listens on and trusts exactly this range.
- The relay accepts only `uye.rocks`, no subdomains, and refuses mail above 60 recipients an hour or 280 a day instead of queueing it.
- Recipients do not appear in the relay's log. Keycloak's own event log still contains usernames and addresses.

### For later stages

- Other senders join `mail-net` and use `uye-mail:25` with a sender at `uye.rocks`.
- Stage 4: anyone who can open the reset page can use up the hourly limit. Turnstile and the edge limits must cover it before the realm goes public.
- Update the Keycloak pins in `infra-observability/tests/login.sh` after this release.
- DMARC is `p=none`; tighten it after some weeks of clean reports.

## Stage 3A: uye-gate and the Lexikon client

Status: merged and live since stage 3C: [uye-gate#8](https://github.com/uye-ltd/uye-gate/pull/8) and [infra-keycloak#8](https://github.com/uye-ltd/infra-keycloak/pull/8). **Stage 3C holds the order that was used for all of stage 3.** The runtime contract of the gate is its [README](https://github.com/uye-ltd/uye-gate#runtime-contract); this entry holds the order and the decisions.

### Order

**Do not merge the infra-keycloak pull request before step 3.** Its job requires `LEXIKON_CLIENT_SECRET`. Without the value the hook fails, the group stays in error and no later realm change is applied. Keycloak itself keeps running.

1. Protect `main` of uye-gate and merge uye-gate#8. Wait for CI, then make the GHCR package `uye-gate` public. Nothing runs on the server yet.
2. infra-postgres: merge the tenant `uye-gate`, update the checkout, run `postgres.yml`.
3. infra-ansible: merge, update the checkout, run `keycloak.yml`. It adds `LEXIKON_CLIENT_SECRET` to the job's secrets and to the exact key list of `uye-keycloak-sync`. The current job image ignores the new value.
4. Merge the infra-keycloak pull request. Keycloak restarts, logins pause for about a minute, then the client exists.
5. Run the new gate playbook. `/ready` must answer on `127.0.0.1:8017`. Set the group's `uye_deploy` flag in `host_vars` right after.
6. Lexikon (3B): release a backend that accepts Keycloak tokens beside its present login, on the networks below.
7. Merge infra-edge together with the Lexikon web change: from then on `/auth/` and the browser's `/api/` go through the gate.
8. Give users the role `access` in the console; before step 7 for those who use Lexikon now.

Then check: a login, a request with and without the role, a logout, and that a logout in the Keycloak console ends the Lexikon session at once.

### For Lexikon (3B)

- Verify `Authorization: Bearer` as README, "Lexikon", says. A token without `aud` `lexikon-api` is refused, whoever sends it. Fetch the keys from `auth-net`, cache them, and fetch again for an unknown `kid`.
- `401` without a token, `403` without `access`. The gate never decides this; it forwards anonymous requests, so every route needs its own check.
- Link existing accounts to `sub` once, by a verified email, and use only `sub` afterwards.
- API tokens `lx_…` bypass the gate at the edge and stay the backend's own business.
- The backend's own cookies pass through the gate; its present session works until it is removed. `Authorization` from the browser does not.
- The web client starts a login by navigating to `/auth/login?next=<path>`, on `401` or on a button. `/?login_error=denied|expired|failed|unavailable` must show a message and must not start a login: that would loop.
- Logout is `POST /auth/logout`, answer `204`, then a reload. It ends the Keycloak session, and so the login of every UYE site in that browser.
- `503` with `type` `urn:uye-gate:identity-unavailable` or `urn:uye-gate:sessions-unavailable` means "try again", not "signed out". All types are listed in the gate's README.
- State-changing requests need the site's own origin, which `fetch` sends by itself. The body limit is 1 MiB.

### For infra-postgres, infra-ansible and infra-edge (3C)

- Tenant `uye-gate`: no extensions, `CONNECTION_LIMIT=20`. The service connects as `uye_gate_app` through PgBouncer, migrations run at container start as `uye_gate_owner` directly.
- Group for `uye-ltd/uye-gate`, workflow `deploy.yml`, image `ghcr.io/uye-ltd/uye-gate`, port `127.0.0.1:8017:8000`, health `/live`, metrics on port 8000. Variables: README of the gate, "Environment".
- Secrets: `APP_ENCRYPTION_KEY` and `LEXIKON_CLIENT_SECRET`, each `openssl rand -hex 32`, created once. The second goes to the config job and to the gate as `APP_SITES__LEXIKON__CLIENT_SECRET`. The running Keycloak container does not need it.
- Networks of the gate: `auth-net` with the alias `uye-gate`, `postgres-net`, `telemetry-net`, a new internal network shared with the Lexikon backend, and one that is not internal for the loopback port. The backend needs the alias `lexikon-api` on the shared network, and `auth-net` for the keys.
- Edge: `Authorization: Bearer lx_…` goes to the backend as before; `/auth/` and the rest of `/api/` go to port 8017. Never route `/internal/` or `/metrics`. `/auth/callback` needs its line in both maps of `nginx/conf.d/logging.conf` and `error_log ... crit`, see stage 1C.

### Decisions beyond the plan

- **Refresh token rotation stays off in the realm.** It is a setting of the whole realm and gives little for tokens that never leave the server. The gate is ready for it: its end-to-end test runs with rotation on, with two gate processes.
- **A Keycloak outage never signs anyone out.** Requests work until the access token expires, then answer `503`. Only a refused refresh token ends the session. A wrong client secret counts as an outage.
- The access token carries `aud` `lexikon-api`, the ID token `lexikon`. A backend that checks the audience cannot be given an ID token by mistake.
- Logout notices use the container network; the edge exposes no route for them.
- The gate's address in the realm file is a container name. A missing gate delays a logout in Keycloak by a failed request and does no other harm.

### For later stages

- A client for uyepress: README of uye-gate, "Add a site". Raise `MAX_BODY_BYTES` there and `client_max_body_size` at the edge for cover uploads.
- Update the Keycloak pins and the job's variables in `infra-observability/tests/login.sh` after this release; the job needs `LEXIKON_CLIENT_SECRET`.
- uye-gate's CI pins a commit of this repository for its end-to-end test. Raise it after changing the client.

## Stage 3B: Lexikon

Status: merged and live: [lexikon#1](https://github.com/rwrotson/lexikon/pull/1) (backend) and [lexikon#2](https://github.com/rwrotson/lexikon/pull/2) (web). The backend's contract is the section "Login through Keycloak" in its `backend/docs/deployment.md`.

### Order

**Every push to `main` of lexikon releases both images.** Only the time of the merge keeps the order, so lexikon#2 stays open until step 4.

1. Merge lexikon#1. The login through Keycloak is off without its variables; the migration `0007_oidc_subject` runs at the start of the container.
2. infra-ansible: add the variables and networks below. The gate runs by then (stage 3A, steps 1 to 5).
3. Give the role `access` to those who use Lexikon now. Their verified email in Keycloak must be the one in Lexikon.
4. Merge lexikon#2 and infra-edge together. Between the two nobody can start a login on the web; open sessions and the macOS app go on.

### For infra-ansible and infra-edge (3C)

- Variables of the backend: `APP_KEYCLOAK__ISSUER=https://auth.uye.rocks/realms/uye` and `APP_KEYCLOAK__INTERNAL_URL=http://keycloak:8080/realms/uye`. Both or none. No new secret.
- Networks of the backend: the present ones, `auth-net` for the keys, and the internal network shared with the gate, alias `lexikon-api`.
- Edge, on the Lexikon host: `/api/` with `Authorization: Bearer lx_…` to `127.0.0.1:8014`; `/auth/` and the rest of `/api/` to `127.0.0.1:8017`; everything else to `127.0.0.1:8015`. Keep `client_max_body_size 1m`.
- **Rolling the backend back needs a downgrade first.** An image from before lexikon#1 does not start on the migrated database, and this includes an automatic rollback by the executor; the macOS app is then down too. Run `alembic downgrade 0006_review_snapshots` with the new image as `lexikon_owner`, then start the old one. This drops only the links to Keycloak; the next login makes them again by email. To switch only the new login off, remove the two variables instead.
- Rolling back the web needs the old edge routes as well.

### Decisions beyond the plan

- **The password login of the backend still works.** The web form is gone, but `POST /api/v1/auth/login` gives anyone with a Lexikon password a session of 30 days, without Keycloak, second factor or role. Sessions opened before the change go on too. Remove it in a later release.
- The login page waits for a button and never starts a login by itself, so an error cannot loop.
- A first login links by verified email or creates an account, and needs the role. An email that belongs to an account linked to another `sub` is refused: a Keycloak account that was deleted and made again must be unlinked by hand in `users.oidc_subject`.
- A later change of the verified email in Keycloak is copied, unless another account has that address.
- API tokens are made by `lexikon-admin create-token`, also for accounts without a password. The macOS app has no password login and does not change.

### For later stages

- Taking the role away or disabling a Keycloak account does not revoke `lx_` tokens; there is no command for it yet, only a deletion from `api_tokens`.

## Stage 3C: the gate on the server, Lexikon behind it, invitations

Status: merged and live: [infra-postgres#10](https://github.com/uye-ltd/infra-postgres/pull/10), infra-ansible [#20](https://github.com/uye-ltd/infra-ansible/pull/20), [#22](https://github.com/uye-ltd/infra-ansible/pull/22), [#23](https://github.com/uye-ltd/infra-ansible/pull/23) and [#24](https://github.com/uye-ltd/infra-ansible/pull/24), [infra-keycloak#8](https://github.com/uye-ltd/infra-keycloak/pull/8), [uye-gate#11](https://github.com/uye-ltd/uye-gate/pull/11), [infra-edge#22](https://github.com/uye-ltd/infra-edge/pull/22), [lexikon#1](https://github.com/rwrotson/lexikon/pull/1) and [lexikon#2](https://github.com/rwrotson/lexikon/pull/2). The owner has an account by invitation. Open: a real login to Lexikon through Keycloak, the checks of steps 8 and 9 below.

### What was added

- infra-postgres: the tenant `uye-gate`.
- infra-ansible: the group `uye-gate` with `playbooks/uye-gate.yml`, the networks `gate-net` and `uye-gate-public`, `LEXIKON_CLIENT_SECRET`, the Keycloak settings and networks of the Lexikon backend, `playbooks/keycloak-invite.yml`. Details and the way back: its README, "uye-gate", "Keycloak" and "Lexikon and SHM releases".
- infra-edge: `/auth/` and `/api/` of Lexikon go to the gate, `/api/` with `Bearer lx_` to the backend.
- Here: the command `invite`; see README, "Invitations".

### Order used

Before every playbook: update the checkouts of infra-ansible, infra-postgres, infra-mongodb and infra-rabbitmq to `main`, and run it with `--check --diff` first. After every merge wait for `ok` of the group in `/run/uye-deploy/status.json`.

1. The group `lexikon` must be `ok` with lexikon#1 in it.
2. Merge infra-postgres#10. The merge recreates Postgres, the backup container and PgBouncer: every service with a database pauses for some seconds. Then run `postgres.yml`, still with infra-ansible without #20. Check: the playbook ends without a failure; it logs in to every tenant through PgBouncer.
3. Merge infra-ansible#20 and run `keycloak.yml`. It creates the client secret and applies the realms again with the present job image, which ignores the secret. **It also recreates the Lexikon backend**, so the API and the macOS app pause for up to a minute. Keycloak is not restarted. Check: `infra-keycloak` and `lexikon` are `ok`, `127.0.0.1:8014/ready` answers `200`, the macOS app works.
4. Merge the infra-keycloak pull request. Keycloak restarts and logins pause for about a minute; then the job creates the client. Check: `infra-keycloak` is `ok`, not `user sync failed`; the Grafana login works.
5. Run `uye-gate.yml`. Its first `--check` skips the release step. Check on the server: `127.0.0.1:8017/ready` answers `200`; with `Host: lexikon.uye.rocks`, `/auth/login` redirects to `auth.uye.rocks` and an anonymous request to the API gets the backend's `401`; `up{job="uye-gate"} == 1` in Prometheus.
6. Set `uye_deploy_uye_gate_enabled: true` in infra-ansible `host_vars` and merge it. Until then every other `uye_deploy` playbook stops, because it would drop the group.
7. Run `keycloak-invite.yml` in a terminal for the owner, with the address of the present Lexikon account. Open the link from the mail and set a password. Check: the output says `invitation sent`, the link leads to a page that names Lexikon.
8. Merge infra-edge#22. The edge container is recreated, all sites pause for a few seconds. Check: `https://lexikon.uye.rocks/auth/login` leads to Keycloak and back, the words of the old account are there; the macOS app works; `403` from outside LAN and VPN; no `code=` in the edge log.
9. Merge lexikon#2. It releases both images, so the backend restarts too. Check: login and logout with the new page; a user without the role gets the message about missing access; ending the session in the Keycloak console ends it in Lexikon at once.

### Way back

- After step 9: revert lexikon#2, then infra-edge#22. If the gate itself fails, revert infra-edge first.
- The login through Keycloak alone: `uye_deploy_lexikon_keycloak_login: false` in infra-ansible, then `uye-deploy.yml`.
- A Lexikon backend from before lexikon#1: keep the file of the migration `0007_oidc_subject` in the revert, or run `alembic downgrade 0006_review_snapshots` first; the commands are in the infra-ansible README.
- The infra-keycloak release: revert it; the older job ignores the secret. The client `lexikon` stays, because the job deletes nothing; disable it in the console.
- Do not remove `LEXIKON_CLIENT_SECRET` from the server and do not revert infra-ansible#20 without removing that line by hand: `uye-keycloak-sync` accepts exactly the keys it knows.

### Decisions beyond the plan

- **A changed manifest now reaches the running Lexikon backend and the gate.** The executor recreates a service only for a new image, and the playbooks recreated one with the manifest of the last image, so the new networks would have waited for the next release. infra-ansible `tasks/recreate.yml` puts the running digest into the current manifest. Other services keep the old behaviour.
- `gate-net` belongs to the Lexikon group: its manifest names the network, so it must exist also without the gate.
- infra-edge goes before the web client, not together with it. The present password form works through the gate; the new login button does not work without the routes.
- The edge matches exactly `Bearer lx_`. Any other spelling goes to the gate, which drops the header.
- All query strings under `/auth/` of Lexikon are redacted, not only the callback's.
- `invite` grants the role before the mail is sent, so a failed mail needs only a repetition. The service account `uye-config` already has the rights; nothing was added.

### Left for later stages

- Stage 4E removes the old password login of the backend, before Lexikon opens to the internet. `POST /api/v1/auth/login` gives a session of 30 days without Keycloak, a second factor or the role, and the gate forwards it.
- Done in stage 4C: `invite` must not trust an unverified account that the invited person did not create. Somebody could register the address first, with their own password, and wait for the invitation to verify it.
- An older unused invitation link stays valid for its 3 days and can set the password again. It opens no session and does not touch a second factor.
- infra-observability `tests/login.sh`: raise the Keycloak pins and give the job `LEXIKON_CLIENT_SECRET`. uye-gate: raise the pinned commit of this repository in its CI.

## Stage 4B: login themes

Status: merged: [infra-ansible#25](https://github.com/uye-ltd/infra-ansible/pull/25), [infra-keycloak#9](https://github.com/uye-ltd/infra-keycloak/pull/9). The mockups were approved in stage 4A.

### What was added

- `theme/`: the login themes `uye`, `lexikon` and `uyepress`, the account and mail themes `uye`. README, "Themes", says which page appears where; AGENTS.md says how to change one.
- Realms: the themes, English only, no names in `uye`, optional names in `uye-internal`. `invite` ignores names.
- `tests/browser.sh` and the CI job `themes`.
- infra-ansible: `keycloak-invite.yml` asks for the email only.

### Order

1. Merge infra-ansible#25 at any time and update the checkout. The new playbook works with the helper and the image that run now; the new helper arrives with the next `keycloak.yml`.
2. Merge the infra-keycloak pull request. Keycloak restarts and logins pause for about a minute; then the job applies the realms. Sessions, passwords, passkeys and codes stay.

Then check: `infra-keycloak` is `ok`, not `user sync failed`; `/admin/` still shows the standard page and the login there works; Grafana leads to the black UYE page, and password with code or passkey works; Lexikon leads to its own page; `/realms/uye/account` shows the UYE style; a reset mail for `uye` arrives in the new style and is readable in Gmail in light and dark mode.

### Way back

- The look alone, at once and without a release: README, "Themes", "Back to the standard pages".
- The release: revert it. The older job does not know the theme settings and leaves them; the older image does not have the themes, so Keycloak logs `Failed to find LOGIN theme` and shows its standard pages; tested. Names stay out of the profile of `uye`, and nobody is asked for one.

### Decisions beyond the plan

- English only, no language switch, Latin fonts only. `uye` uses IBM Plex Sans instead of Silom.
- **The flow tests stay on the standard theme**, because our pages have no form in their HTML. The browser test covers the themes, with the released realm settings.
- **The names had to leave the user profile.** Keycloak asks at the first login for every attribute that the profile requires. Accounts that have a name keep it in the database, but it is no longer shown or changed.
- The account pages are the standard ones with other colours, font and logo. An own build would have to follow every release of Keycloak.
- The mail theme has a template of its own; the texts are short and the link is also in plain text.
- The jar is built inside the Docker build of the Keycloak image, so production, CI and local stacks use the same one. The first build takes about a minute longer.

### For later stages

- Turnstile, consent, Google and registration: done in stage 4C.
- The page `/realms/uye/account` offers recovery codes, but the built-in login flow of `uye` does not ask for them; they count only after a reset link.
- infra-observability `tests/login.sh`: with the new pins it also needs `export LOGIN_THEME=keycloak.v2`, or it finds no form, and `LEXIKON_CLIENT_SECRET`. uye-gate's end-to-end test takes the setting from `tests/lib.sh`; it needs a Compose with additional build contexts, and its build takes longer.
- Stage 5: give the client of uyepress `login_theme: uyepress`.

## Stage 4C: Turnstile, registration, consent and Google

Status: merged and live: [infra-ansible#26](https://github.com/uye-ltd/infra-ansible/pull/26), [infra-keycloak#12](https://github.com/uye-ltd/infra-keycloak/pull/12). Steps 3 to 5 below are part of the opening in stage 4E. Registration stays off. The keys of Cloudflare and Google do not exist yet; without them the release changes nothing that users see.

### What was added

- `providers/turnstile/`: the steps for Turnstile and Google, and their messages.
- Realm `uye`: registration with consent and Turnstile, Google as a provider, linking only after a mail or a password. README, "Registration, Turnstile and Google", explains how it behaves with and without keys.
- `invite`: an account whose address was never verified is removed and created again.
- infra-ansible: four optional values, two of them from the Keychain.
- Tests: `tests/outside.py` stands in for Cloudflare and Google.

### Order

1. Merge infra-ansible first, update the checkout and run `keycloak.yml` (`--check --diff` first). It installs the new helper; without values nothing else changes. The other order works too.
2. Merge the infra-keycloak pull request. Keycloak restarts and logins pause for about a minute; then the job applies the realms. Sessions, passwords, passkeys and codes stay.

   Then check: `infra-keycloak` is `ok`, not `user sync failed`; the login pages look as before, without Turnstile and Google; the reset of a password in `uye` works; `/realms/uye/broker/google/login` shows an error.
3. Create the Turnstile widget and the Google client: README, "Keys of Cloudflare and Google".
4. Put the values in place and run `keycloak.yml`: infra-ansible README, "Turnstile and Google". Both features can also come one after the other.

   Then check, in LAN or VPN: the reset page in `uye` shows the box of Turnstile, and the reset mail arrives; the Lexikon page shows the Google button; Google with the address of an existing account leads to a page that offers a mail or the password, and logs in after that; Google with another address says that there is no account; Grafana and `/admin/` show neither.
5. Open registration last, in a release of its own: README, "Opening registration".

### Way back

- One feature, at once and without a release: empty its public value in infra-ansible and run `keycloak.yml`. This does not work for Turnstile while registration is open; close that first.
- The release: first empty both public values and run `keycloak.yml`, then revert. The older image does not have the step with Turnstile, so while it is on, the older job fails and nobody in `uye` can reset a password. Tested both ways; with the values empty, logins and resets work.
- The helper of infra-ansible: empty both values first, too. The older one refuses a file that has them.

### Decisions beyond the plan

- **Both steps are always in the flows, and only the first step of the reset flow changes with the keys.** A step that lets everybody through without a key would be a protection that can disappear without a trace.
- **The secret key is a setting of the steps, not of the server.** README, "Turnstile", has the reasons.
- **`invite` deletes an account that was never verified** instead of removing its password, codes, passkeys and linked accounts one by one. Such an account has no confirmed owner and nothing to lose, and a kind of credential that a later Keycloak adds is covered too. It relies on users never losing the verified state themselves: `editUsernameAllowed: false` and `syncMode: IMPORT` see to that, and the check `own-address` fails if a way opens.
- `trustEmail: false`: a new user who comes with Google confirms the address by mail once. Google itself says that it is the authority only for its own domains.
- A user with TOTP is asked for the code also after a login with Google. Without TOTP nothing is asked.
- The password is asked after the mail, Keycloak's default. The mockup has it on the registration page; that is one line, README, "What a new user does".
- `script-src` is not set, because Keycloak does not set it either and its pages use inline scripts.

### For later stages

- What must happen before registration opens is now the checklist of stage 4E.
- Stage 5: an administrator of uyepress must not come in through Google alone. README, "Google and existing accounts", says what the backend must check.
- infra-observability and uye-gate build this image in their tests from a pinned commit. A newer pin needs the additional build context `turnstile-src`; `docker/docker-compose.yml` has it.

## Stage 4D: offsite copies of the backups

Status: merged: [infra-postgres#11](https://github.com/uye-ltd/infra-postgres/pull/11), [infra-ansible#27](https://github.com/uye-ltd/infra-ansible/pull/27). **Off until there is a storage.** Without its settings the backup container works as before.

- `postgres-backup` can send every complete run, encrypted with `age`, to an S3 storage on another machine. The server can neither read nor delete the copies. infra-postgres [docs/offsite-backup.md](https://github.com/uye-ltd/infra-postgres/blob/main/docs/offsite-backup.md) has the key pair, the storage, the restore and the secrets that a restore needs besides the copy.
- To switch it on: infra-ansible README, "Offsite copies of the Postgres backups".
- The alert `PostgresOffsiteBackupOld` comes with infra-observability#15 and is silent while the copies are off.
- Until then every account, passkey and code exists only on one machine. That does not stop the opening, but strangers will have accounts after the last step below.

## Stage 4E: opening `auth` and `lexikon` to the internet

Status: steps 1 to 5 are done, nothing is open. The text of step 6 is a page of Lexikon and becomes public with step 10, so step 7 comes after step 10. Steps 9 to 11 need the owner's explicit consent.

| Pull request | What the merge does |
|---|---|
| [infra-observability#15](https://github.com/uye-ltd/infra-observability/pull/15) | alerts for mails, failed logins, Turnstile and offsite copies |
| [infra-keycloak#14](https://github.com/uye-ltd/infra-keycloak/pull/14), this entry | the mail that confirms an address is repeated after two minutes at the earliest, not after 30 seconds; Keycloak restarts |
| [lexikon#3](https://github.com/rwrotson/lexikon/pull/3) | the old password login is gone |
| [infra-edge#23](https://github.com/uye-ltd/infra-edge/pull/23) | allow list and limits; both sites stay private |
| [infra-edge#24](https://github.com/uye-ltd/infra-edge/pull/24) | opens the login and account pages of `uye` |
| [infra-edge#25](https://github.com/uye-ltd/infra-edge/pull/25) | opens Lexikon |

After every merge wait for `ok` of the group in `/run/uye-deploy/status.json`. A merge in infra-edge pauses all sites for some seconds, one here pauses logins for about a minute.

### Checklist

1. **Alerts:** merge infra-observability#15. Check: Grafana lists the rules, none of them fires. Alerts are only visible in Grafana; nobody gets a message.

   Way back: revert.
2. **This release:** merge infra-keycloak#14. Check: the group is `ok`, not `user sync failed`; the Grafana login works.

   Way back: revert. Keycloak then keeps the longer pause, because the job deletes nothing.
3. **Old password login:** merge lexikon#3. Check: login and logout in the browser; the macOS app looks up and saves a word, because its token does not change.

   Way back: revert; no migration is involved. **The older backend accepts the old passwords and sessions again.** Once Lexikon is public, empty them first; the two statements are in `backend/docs/deployment.md` of Lexikon.
4. **Limits:** merge infra-edge#23 with a merge commit, as usual there; after a squash the next two would conflict. Check on LAN and VPN: login, reset, every page of `https://auth.uye.rocks/realms/uye/account/`, Lexikon, the macOS app, Grafana and `/admin/`. Use it for some days, then look in the edge log for `403` and `429` under `/realms/uye/`, `/resources/` and on `lexikon`. A path that the allow list does not know works on LAN and would fail outside: those requests are in the log with `200`, so compare the paths with `auth.conf.template` after a new login page or a new Keycloak version.

   Way back: revert, but only while both sites are private.
5. **Keys:** steps 3 and 4 of stage 4C, for Turnstile and Google, with their checks. Without Turnstile do not go on: the reset page would be open to robots.

   Way back: empty the public value and run `keycloak.yml`.
6. **Privacy policy:** publish the text at a public address, put the address in `theme/src/login/site.ts` and release it. It needs at least: what is stored (address, time of consent, logins with the IP address for 30 days in Keycloak and in the logs), Brevo, Cloudflare Turnstile and Google as recipients, how to have an account deleted, a contact. Check: the words beside the checkbox and on the consent page are a link. Decide in the same release where the password is asked: README, "What a new user does".

   Way back: revert.
7. **Google app:** enter the home page and the privacy policy under Branding, then Audience, "Publish app". The scopes `openid` and `email` need no verification by Google, a logo would. Check: the login works with a Google account that is not yours.

   Way back: "Back to testing".
8. **DNS:** the table below. Check: `dig +short auth.uye.rocks @1.1.1.1` and the same for `lexikon` answer like `press`; on LAN and VPN nothing changes; from outside both sites answer `403`.

   Way back: delete the records. They stay in caches for five minutes.
9. **Login pages:** point infra-edge#24 at `main` (`gh pr edit 24 --base main`), take it out of draft, wait for green CI and merge it. Then the first list of "Checks from a mobile network".

   Way back: revert it. The site is private again after the release; for a faster stop delete the DNS record too.
10. **Lexikon:** the same with infra-edge#25 and the second list.

    Way back: revert it.
11. **Registration, last:** after some quiet days, one line in a release of its own: README, "Opening registration". Check from a mobile network: a new account by mail and one with Google end in Lexikon with the message about missing access, because the role `access` still comes only by invitation or by hand. Then watch the mails, failed logins and Turnstile refusals in Grafana for a week.

    Way back: set the line back and release. Accounts that exist stay. Faster, until the release is through: switch "User registration" off in the console of `uye`.

### DNS records

The zone `uye.rocks` is at Cloudflare. The public records are made by hand in its dashboard; no repository and no program keeps them up to date. When the provider changes the address of the house, `press`, `navidrome`, `vpn` and these two must be changed together.

| Type | Name | Content | Proxy status | TTL |
|---|---|---|---|---|
| `A` | `auth` | the address that `press` has | DNS only | Auto |
| `A` | `lexikon` | the address that `press` has | DNS only | Auto |

- **Not proxied.** Behind the proxy the edge would see the addresses of Cloudflare: the limits would hit everybody at once, and Keycloak would log and count the wrong address.
- No `AAAA`: the house has no public IPv6 for these sites. The limits are ready for it.
- **LAN and VPN need nothing.** Both names are in `wireguard_dnsmasq_internal_names` of infra-ansible, so LAN clients get `192.168.1.15` and VPN clients `10.0.0.1`. Keep them there: with the public address the admin console and the Grafana login would answer `403`. This happens to a device that asks another resolver, for example DNS over HTTPS in the browser.
- The certificate covers both names already (`edge_cert_domains`), and the router forwards ports 80 and 443 for `press`.

### Checks from a mobile network

A phone without Wi-Fi and VPN, and a computer on its hotspot.

`auth`:

- `403`: `/`, `/admin/`, `/admin/master/console/`, `/realms/master/account/`, `/realms/uye-internal/account/`, `/realms/uye/.well-known/openid-configuration`, `/realms/uye/protocol/openid-connect/certs`, `/metrics`.
- `/realms/uye/account/`: the login page has its fonts and colours; login with password, with a passkey and with Google; every page of the account console; sign out.
- The password reset with the mail opened on the phone.
- "Device activity" in the account console shows the public address of the phone, not one of the house.

`lexikon`:

- Login, words, a review, logout. A user without the role gets the message about missing access.
- `/metrics` answers `403`; `curl https://lexikon.uye.rocks/api/v1/auth/me` answers `401`.
- The macOS app on the hotspot looks up and saves a word.

### Security review

Checked on a real Keycloak behind the new edge configuration. In good order:

- Login and reset give the same answer for known and unknown addresses, and the login takes the same time. Registration says that an address is taken, but only after Turnstile.
- Redirects are exact, the login pages are never cached, cannot be framed by other sites, and their cookies are `Secure` and `HttpOnly` (one is readable by design: it holds a hash of the session). No page or header shows the version of Keycloak or nginx.
- Lexikon has no WebSocket and no streaming. A signed-in user without the role gets `403` from every route of the API.

Known and accepted, or open:

- **Somebody who knows an address can lock its password and Google login.** Two wrong passwords within a second are enough for a minute, ten for longer, up to 15 minutes, and again after that. Passkeys and open sessions keep working (tested). Recommend a passkey; the alternative is a weaker protection against guessing.
- **Mails to a stranger.** One solved Turnstile creates one account, which can repeat the mail every two minutes for as long as the login page is valid. The edge allows about one such request a minute and address, the relay 60 mails an hour in total, and at that point nobody gets a mail. A limit per recipient in `uye-mail` would help here; it does not exist.
- Keycloak trusts forwarding headers from every container on its networks (`KC_PROXY_TRUSTED_ADDRESSES` is not set). From outside they cannot be forged, the edge overwrites them.

## Stage 5A: a second factor for uyepress, the gate for two sites

Status: merged and released, this pull request and [uye-gate#13](https://github.com/uye-ltd/uye-gate/pull/13). Steps 5 to 8 of the order below are described in stages 5B and 5C, which also swap the web client and the edge.

The contract is in the READMEs: here "uyepress" and "Levels", in uye-gate "uyepress", "Environment" and "Backend".

### What was added

- Here: the client `uyepress` with the role `admin`, disabled without `UYEPRESS_CLIENT_SECRET`; the browser flow `browser-levels` and the same two levels after Google; the page for an account without a second factor.
- uye-gate: a site with `__ACR_VALUES` gets a session only when the ID token has the level.

### Order

1. Merge this pull request. Keycloak restarts, logins pause for about a minute, and a login that is open in a browser must be started again. Sessions stay. Check: `infra-keycloak` is `ok`, the log of the job says `uyepress: off, no secret`, a login to Lexikon and to Grafana works.
2. Raise the pinned commit of this repository in the CI of uye-gate to the merged one, then merge uye-gate#13. The gate restarts, Lexikon pauses for some seconds. Check: an open session of Lexikon still works.
3. infra-ansible (5C): in one change, teach `uye-keycloak-sync` the key `UYEPRESS_CLIENT_SECRET`, which it refuses today, create the secret, and give the gate all variables of the site and the networks. Run `keycloak.yml`, then `uye-gate.yml`: the other way round the login ends at an error page of Keycloak, because the client is still disabled. Check: `uyepress: on` in the log of the job; with `Host: press.uye.rocks`, `127.0.0.1:8017/auth/login` redirects to `auth.uye.rocks` with `acr_values=2`; an open session of Lexikon still works.
4. The owner adds a passkey on the account pages, checks it in the console and only then grants `admin`; README, "Levels".
5. The backend of uyepress accepts the token beside the old password (5B). It needs `auth-net` for the keys and `gate-net` for the gate.
6. The edge (5C): `/auth/` and `/api/` of `press.uye.rocks` to the gate, except `/api/v1/public/`. Redact the query strings under `/auth/`, as for Lexikon. The old password form still works through the gate.
7. The web client of uyepress with the new login (5B). Check: login with the passkey, a cover, a logout; an account without a second factor gets the page that says so.
8. Remove the password login of the backend. Until then the old password still opens the admin area without a second factor.

### Way back

- Step 1: revert it. The older job leaves the flow `browser-levels` and the client in the realm; both do no harm, and logins with Google go back to the old flow (tried). Step 2: revert it, at any time before step 3.
- Step 3: take the variables of the site from the gate, all together. The secret can stay.
- Steps 6 and 7: revert the web client, then the edge.

### Decisions beyond the plan

- **Level 2 has no lifetime of its own.** Every login to uyepress asks for the second factor, and its session keeps the level for up to 30 days, as the plan has it for sessions. To shorten that, set `client.session.max.lifespan` in the client.
- **No setup of a second factor on the way to uyepress**, and `admin` only after a look at the credentials. Otherwise a stolen password would be enough: set up a factor, log in.
- The gate also compares `acr`, although the client has a minimum: a registration that starts on the page of uyepress ends with level 1.
- The account pages ask for the second factor before one is added or removed, for every user of `uye` who has one. That comes with the levels.
- One client secret more, optional like the keys of Google, so the releases do not depend on each other.

### For later stages

- Lexikon's tokens say `acr` `"1"` also after a login with a passkey, because Lexikon asks for no level. Its backend ignores the claim.

## Stages 5B and 5C: the uyepress admin logs in through Keycloak

### What was added

- infra-ansible [#28](https://github.com/uye-ltd/infra-ansible/pull/28) and [#29](https://github.com/uye-ltd/infra-ansible/pull/29): the switch `uye_deploy_uyepress_keycloak_login`. It creates `UYEPRESS_CLIENT_SECRET`, gives the gate the site, connects `uyepress-server` to `auth-net` and `gate-net` and names the realm to it.
- uyepress [#17](https://github.com/uye-ltd/uyepress/pull/17): the server accepts an access token of Keycloak with the role `admin` and level 2 beside the old password.
- uyepress [#18](https://github.com/uye-ltd/uyepress/pull/18): the new login page. The old password form stays below the new button.
- infra-edge [#26](https://github.com/uye-ltd/infra-edge/pull/26): `/auth/` and `/api/` of `press.uye.rocks` go to the gate, `/api/v1/public/` and the pages do not. The public site works without the gate.

### Order

1. infra-ansible, then `keycloak.yml`. Check: `uyepress: on` in the log of the job.
2. The owner adds a passkey, somebody checks it in the console and only then grants `admin`.
3. uyepress#17, then uyepress#18, with merge commits. The new button does not work until the next step, the password does. The web client comes first, because the older one ends only the password session.
4. infra-edge#26. Never before step 1: without its site the gate answers `421` to the whole admin area.
5. Check: login with the passkey, a change, a cover, a logout; the old password; the public site.
6. [uyepress#19](https://github.com/uye-ltd/uyepress/pull/19) removes the password, last. While `auth` is private, the new login works only on LAN and VPN, so wait until it works wherever the owner uses it.
7. Afterwards remove what nothing uses: the location `= /api/v1/auth/login` with its zone in infra-edge, the admin password of uyepress in infra-ansible.

### Way back

- Step 6: revert uyepress#19 first; nothing below helps without the password.
- Step 4: revert the edge. The password then works without the gate and without Keycloak.
- Step 1: revert the edge, set the switch to `false` and run `keycloak.yml -e uye_deploy_remove_groups=uyepress-keycloak-login`.

## uyeradio: the client, the name and the theme

Status: not merged. The contract is in the README: "uyeradio".

### What was added

- Here: the client `uyeradio`, disabled without `UYERADIO_CLIENT_SECRET`; the attribute `uyeradio_username`, which only this client shows and requires; the validator `uye-unique-name`; the theme `uyeradio`.
- uye-gate: `/auth/register`, which opens the registration page.

### Order

1. Merge this pull request. Keycloak restarts, logins pause for about a minute. Check: the log of the job says `uyeradio: off, no secret`; a login to Lexikon and to uyepress works and asks for no name.
2. Merge uye-gate. Nothing changes for the other sites.
3. infra-ansible, in one change: the key `UYERADIO_CLIENT_SECRET` for `uye-keycloak-sync`, the secret, and the variables and networks of the site for the gate. Run `playbooks/uyeradio.yml`, which also applies this repository and uye-gate. Check: `uyeradio: on` in the log of the job.
4. Open registration, a change of its own: README, "Registration". Until then `/auth/register` ends at an error page of Keycloak. The site always shows the link to it, so this comes before the edge.
5. The edge: `/auth/` of `radio.uye.rocks` to the gate, with the query strings redacted, as for Lexikon. Check: a login with an existing account asks for a name once.

### Way back

- Step 5: revert it; the site is closed.
- Step 4: revert it. Accounts stay.
- Step 3: take the variables of the site from the gate, all together, then the secret from the job, which disables the client.
- Step 1: revert it only after step 3. The names are then outside the user profile, and Keycloak may drop one when an account is saved. Such an account is asked for a name again.

## uyecast: the client

Status: not merged. The contract is in the README: "uyecast".

1. Merge this pull request. Keycloak restarts, logins pause for about a minute. Check: the log of the job says `uyecast: off, no secret`.
2. infra-ansible: the key `UYECAST_CLIENT_SECRET` for `uye-keycloak-sync` (it refuses unknown keys), the secret, and the variables of the site for uye-gate, with `APP_SITES__UYECAST__ACR_VALUES=2`. Check: `uyecast: on`.
3. Grant each editor, who needs a passkey or an authenticator app first, the role `editor` of the client `uyecast`.

Way back: take the variables of the site from uye-gate, then the secret from the job, which disables the client.

## uyecat: the client

Status: not merged. The contract is in the README: "uyecat".

1. Merge this pull request. Keycloak restarts, logins pause for about a minute. Check: the log of the job says `uyecat: off, no secret`.
2. infra-ansible: `uyecat.yml` adds `UYECAT_CLIENT_SECRET` to the job (the hook must know the key first, it refuses unknown ones) and the site to uye-gate. Check: `uyecat: on`.
3. Grant yourself the role `editor` of the client `uyecat`.

Way back: take the variables of the site from uye-gate, then the secret from the job, which disables the client.
