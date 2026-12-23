# infra-keycloak

Single sign-on for UYE at `https://auth.uye.rocks`, on Keycloak 26.8. This repository builds two signed images and owns the realm configuration. Manifests, secrets and playbooks live in `infra-ansible`; the database tenant lives in `infra-postgres`.

| Image | Purpose |
|---|---|
| `ghcr.io/uye-ltd/keycloak` | Optimized Keycloak server for Postgres, with health, metrics and the themes from `theme/` |
| `ghcr.io/uye-ltd/keycloak-config` | One-shot job: keycloak-config-cli with the realm YAML inside |

| Realm | Users | Login |
|---|---|---|
| `master` | Keycloak administrators | MFA required, Keycloak's short default sessions |
| `uye-internal` | Internal tools (Grafana) | MFA required, 30 day sessions |
| `uye` | Applications | Email and password or passkey, TOTP optional, 30 day sessions, registration off |

"MFA required" means a user-verified passkey, or a password with TOTP, a recovery code or a passkey. An account with no second factor must set up TOTP and recovery codes before its first login completes. The password grant is refused.

Everything is in English. Accounts in `uye` have an email and nothing else: Keycloak never asks for a name there. In `uye-internal` names are optional.

## Local use

```bash
make up       # creates docker/.env with random secrets, builds, starts, runs bootstrap
make admin    # creates the admin from UYE_ADMIN_* in docker/.env
make apply    # rebuilds the config image and applies the realm files
make themes   # shows the login pages with made-up data, without a Keycloak; needs mise
make test     # everything CI runs, on a separate disposable stack
make clean    # removes the stack and its database
```

Keycloak listens on `http://localhost:8016` and Mailpit on `http://localhost:8025`. Passkeys work locally because `WEBAUTHN_RP_ID` is `localhost` there. All mail lands in Mailpit, which answers as `uye-mail:25` there.

## Release path

CI checks every pull request. On a push to `main` it also pushes both images under the commit SHA, signs their digests, verifies both signatures and only then moves both `latest` tags. `uye-deploy` accepts a release when `latest`, the SHA tag, the signature and the revision label agree. CI has no server access.

## Runtime contract

### keycloak

| Item | Value |
|---|---|
| HTTP | container port 8080, published as `127.0.0.1:8016` for infra-edge |
| Management | port 9000: `/health/ready`, `/metrics`; reachable on container networks only, never published |
| Command | image default, `start --optimized` |
| Health check | in the image: `/usr/local/bin/keycloak-healthcheck`; allow 120 s for the first start |
| User | 1000:0 |
| Filesystem | `read_only: true` works with the two tmpfs mounts below; nothing needs a volume |
| Memory | limit 2 GB |

| Variable | Value | Secret |
|---|---|---|
| `KC_DB_URL` | `jdbc:postgresql://postgres:5432/keycloak` (direct, not PgBouncer) | |
| `KC_DB_USERNAME` | `keycloak_owner` | |
| `KC_DB_PASSWORD` | owner role password | yes |
| `KC_HOSTNAME` | `https://auth.uye.rocks` | |
| `KC_HOSTNAME_BACKCHANNEL_DYNAMIC` | `true` | |
| `KC_PROXY_HEADERS` | `xforwarded` | |
| `KC_HTTP_ENABLED` | `true` | |
| `KC_BOOTSTRAP_ADMIN_CLIENT_ID` | `uye-bootstrap` | |
| `KC_BOOTSTRAP_ADMIN_CLIENT_SECRET` | read only while the `master` realm does not exist | yes |

Set in the image, override only on purpose: `KC_DB_POOL_MAX_SIZE=15`, `KC_CACHE=local`, `KC_SPI_EVENTS_LISTENER__JBOSS_LOGGING__SUCCESS_LEVEL=info`. Database type, health, metrics and features are fixed at build time.

```yaml
read_only: true
tmpfs:
  - /tmp:size=128m,mode=1777
  - /opt/keycloak/data:size=64m,uid=1000,gid=0,mode=0700
cap_drop: [ALL]
security_opt: [no-new-privileges:true]
```

infra-edge must overwrite `X-Forwarded-For`, `X-Forwarded-Proto`, `X-Forwarded-Host` and `X-Forwarded-Port`, and clear `X-Forwarded-Prefix`; Keycloak trusts all of them from any peer. It must not log query strings: they carry login codes and tokens.

### keycloak-config

A one-shot container without ports, for example `docker run --rm --network auth-net --env-file <file> --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges --memory 512m <image>@<digest> bootstrap`. It waits up to `WAIT_SECONDS` (180) for Keycloak, prints no secrets and exits non-zero on any failure. Run one at a time.

| Command | Needs | Effect |
|---|---|---|
| `bootstrap` | all variables of the first block | First run and every later run. Creates `uye-config`, applies all realms, removes the temporary account. Afterwards it equals `apply` |
| `apply` | first block without `KC_BOOTSTRAP_*` | Applies all realms; fails if `uye-config` does not work |
| `create-admin` | `UYE_CONFIG_CLIENT_SECRET` and the second block | Creates one person in `master` and `uye-internal`; leaves an existing user untouched |
| `invite` | `UYE_CONFIG_CLIENT_SECRET` and the third block | Creates one person in `uye` if needed, grants `access` of `lexikon` and sends the invitation; see "Invitations" |

| Variable | Value | Secret |
|---|---|---|
| `KEYCLOAK_URL` | default `http://keycloak:8080` | |
| `KC_BOOTSTRAP_ADMIN_CLIENT_ID` | same as the server | |
| `KC_BOOTSTRAP_ADMIN_CLIENT_SECRET` | same as the server | yes |
| `UYE_CONFIG_CLIENT_SECRET` | permanent service account | yes |
| `GRAFANA_CLIENT_SECRET` | same value as Grafana's OAuth client secret | yes |
| `LEXIKON_CLIENT_SECRET` | same value as `APP_SITES__LEXIKON__CLIENT_SECRET` of uye-gate | yes |

| Variable | Value | Secret |
|---|---|---|
| `UYE_ADMIN_USERNAME`, `UYE_ADMIN_EMAIL` | the person | personal data |
| `UYE_ADMIN_TEMP_PASSWORD` | temporary password, replaced at first login | yes |

| Variable | Value | Secret |
|---|---|---|
| `UYE_INVITE_EMAIL` | the person | personal data |

Every value marked secret, except the database and temporary passwords, must be 64 lowercase hex characters (`openssl rand -hex 32`); the job refuses others. The job ignores variables it does not know, such as the names that older callers of `invite` pass. `docker run --env-file` does not strip quotes, so write bare `KEY=value` lines. Leave `WEBAUTHN_RP_ID` unset in production: the default is `uye.rocks`, and changing it later invalidates every passkey. Leave `LOGIN_THEME` unset too; only tests use it.

### Networks

| Network | Members | Why |
|---|---|---|
| `auth-net`, internal | Keycloak, the config job, Grafana, uye-gate, backends that verify tokens | token, JWKS and Admin API at `http://keycloak:8080`; back-channel logout at `http://uye-gate:8000` |
| `postgres-net` | Keycloak | database |
| `keycloak-egress` | Keycloak | loopback port now; Google and Turnstile in stage 4 |
| `mail-net`, internal | Keycloak, the relay | outgoing mail to `uye-mail:25` |

Metrics are scraped at `keycloak:9000/metrics`.

### Grafana

| Setting | Value |
|---|---|
| Client ID | `grafana`, PKCE S256 required |
| Browser URL | `https://auth.uye.rocks/realms/uye-internal/protocol/openid-connect/auth` |
| Token and userinfo URL | `http://keycloak:8080/realms/uye-internal/protocol/openid-connect/{token,userinfo}` |
| Scopes | `openid profile email` |
| Redirect URI | `https://grafana.uye.rocks/login/generic_oauth` |
| Post-logout URI | `https://grafana.uye.rocks/login` |
| Role claim | `roles` in the ID token, access token and userinfo: a list with `admin`, `editor` or `viewer`; absent when the user has none |

### Lexikon

The client belongs to [uye-gate](https://github.com/uye-ltd/uye-gate), which keeps the tokens on the server. The browser never sees them. The backend verifies the access token itself.

| Setting | Value |
|---|---|
| Realm, issuer | `uye`, `https://auth.uye.rocks/realms/uye` |
| Client ID | `lexikon`, confidential, PKCE S256 required |
| Redirect URI | `https://lexikon.uye.rocks/auth/callback` |
| Back-channel logout | `http://uye-gate:8000/internal/backchannel-logout` on `auth-net` |
| Keys for the backend | `http://keycloak:8080/realms/uye/protocol/openid-connect/certs`, RS256 |
| Access token | `aud` is `lexikon-api`, `azp` is `lexikon`; `sub`, `email`, `email_verified`; valid for 5 minutes |
| Role claim | `roles` in the access token: `["access"]`; absent when the user has no role |

Nobody gets `access` by default. `invite` grants it, and so does the console: Users, Role mapping, client role `lexikon` `access`. It applies with the next token, within 5 minutes, and the job never removes it.

## Themes

[Keycloakify](https://docs.keycloakify.dev) builds one jar from `theme/`. It holds the login themes `uye`, `lexikon` and `uyepress`, and the account and mail themes `uye`.

| | Login pages | Account pages | Mail |
|---|---|---|---|
| `uye` | `uye`; the client `lexikon` has its own, `lexikon` | `uye` | `uye` |
| `uye-internal` | `uye` | `uye` | `uye` |
| `master` | Keycloak's own | Keycloak's own | none |

`master` stays on the standard theme, so the way in for the administrator does not depend on our code. `uyepress` waits for its client. A client gets a theme with the attribute `login_theme`.

| Page | Where it appears |
|---|---|
| Login: password, passkey button and autofill | Every login. In `uye` by email, in `uye-internal` by username or email |
| Code from the app | After the password: always in `uye-internal`, in `uye` when the user set up an app. After a reset link when the account has a second factor |
| Passkey as second step, recovery code, another method | The same places in `uye-internal`; in `uye` only after a reset link |
| Reset request, new password | "Forgot password?" and its link, the invitation, "Update" in the account pages, the first login of the administrator |
| Connect an app, recovery codes | First login in `uye-internal`; the account pages |
| Add a passkey, passkey failed, remove a method | The account pages |
| Check your mail | First login with an address that is not verified; after registration |
| One more step, done | Links from mails: invitation, confirmation, reset |
| Error, page expired, sign out | Everywhere |
| Registration, Google button | Not yet: both are off in the realm |

Every other page shows Keycloakify's content in the look of the theme.

- **The pages of our themes need JavaScript**, because Keycloakify renders them in the browser. Without it they say so. The pages of `master`, the mails and their plain text version work without it.
- The browser loads nothing from other hosts: fonts (OFL, Latin, with their licences) and pictures are in the jar. Keycloak's Content-Security-Policy is unchanged.
- The page source holds only what the pages use. `theme/vite.config.ts` lists what is left out, for example the internal logout address of a client.
- **Back to the standard pages without a new image:** in the console of `master` choose `keycloak.v2` under Realm settings, Themes, Login theme, in `uye` and `uye-internal`, and in the client `lexikon` under Login settings. It works at once and lasts until the job applies the realms again, that is until the next release or a changed secret.

### Prepared for later

- **Turnstile:** the registration and reset pages show the widget when the server sets the form attribute `turnstileSiteKey` and adds the script of Turnstile, as Keycloak's own reCAPTCHA step does. The realm's `frame-src` must then allow `https://challenges.cloudflare.com`.
- **Consent:** switch on "Terms and conditions" in the registration flow and the checkbox appears. Put the address of the privacy policy in `theme/src/login/site.ts`; until then the words are not a link.
- **Google:** the button appears with the identity provider `google`, sepia in `uye`, in colour in `lexikon`, never in `uyepress`.
- **Registration:** with "Verify email" on, Keycloak asks for the password after the address is confirmed, not on the registration page. Both ways work in the themes. `always_set_password_on_register_form` in the flow's password step brings the field back; Keycloak calls that setting deprecated and less safe, because it lets somebody set a password for an address that is not theirs.

## Mail

`uye` and `uye-internal` send from `no-reply@uye.rocks` through the relay `uye-mail:25` on `mail-net` ([relay contract](https://github.com/uye-ltd/uye-mail/tree/main/relay)). Without the relay Keycloak runs normally, but verification and reset mails are lost: Keycloak does not retry, and the reset page does not say so. Look for `email_send_failed` in the events.

| | `uye`, `uye-internal` | `master` |
|---|---|---|
| Email verification | on | off |
| Password reset by email | on | off |
| Mail server | relay | none |

- **The reset never replaces the second factor.** An account with TOTP, a passkey or recovery codes must use one of them after opening the link, before it can set a new password. The reset opens no session; the normal login follows.
- One reset mail per user in two minutes. Links live for 30 minutes and work once.
- **`master` does not depend on mail:** whoever reads a mailbox must not reach the server administrator. Lost access goes through "Recovery".
- `create-admin` marks the address as verified, so the first administrator needs no mail. A changed address must be verified again. If mail does not work, set "Email verified" in the console of `master`.
- A user created by hand gets a verification mail at the first login, unless "Email verified" is set.

### Invitations

Registration is off, so people come in through `invite`. On the server run `playbooks/keycloak-invite.yml` of infra-ansible, which asks for the address.

- Keycloak sends one mail with a link that works once within 3 days. It verifies the address and asks for a password, then shows a link to Lexikon. It opens no session.
- `invite` never sets a password and never marks an address as verified. Only opening the link does that.
- Repeat it to send the mail again. An older unused link stays valid until its 3 days are over.
- Someone who can already log in gets only the role. If their address is not verified, the mail asks for that alone and their password stays.
- A disabled user is refused and stays disabled.
- If the mail cannot be handed to the relay, the command fails after granting the role. Repeat it.
- The output never contains the address. Keycloak's own event log does.

## First run

1. Keycloak starts on an empty database and creates the temporary service account from `KC_BOOTSTRAP_ADMIN_*`.
2. `bootstrap` uses it to import `master`, which creates `uye-config` with the `admin` role and the `kc-admin-api` scope. Since 26.8.2 the Admin API answers 401 without that scope.
3. `uye-config` applies all realms, then deletes the temporary account as the last step.
4. `create-admin` creates the human administrator, once.

An interrupted run is repeated with the same command: until step 3 finishes the temporary account still works. Keycloak ignores `KC_BOOTSTRAP_ADMIN_*` after the first start, so the values can stay in place.

## Configuration rules

- The job overwrites every setting declared in YAML, so manual changes to declared settings do not last. Undeclared settings are left alone.
- It never deletes anything. Users, their roles, and clients, roles or groups created by hand survive. An entity removed from YAML must also be deleted in the console.
- Changing a login flow recreates it: logins in progress fail and must be restarted.
- People are never listed in YAML, because this repository is public.

## Recovery

If `uye-config` stops working, or its secret has to be rotated, stop Keycloak and create a new temporary account in the same database, using the server's image and environment:

```bash
kc.sh bootstrap-admin service --optimized --client-id:env=KC_BOOTSTRAP_ADMIN_CLIENT_ID --client-secret:env=KC_BOOTSTRAP_ADMIN_CLIENT_SECRET
```

Start Keycloak and run `bootstrap` with the new `UYE_CONFIG_CLIENT_SECRET`. The Grafana and Lexikon secrets need no such step: change one in both places and run `bootstrap`.

An administrator who lost every second factor needs another administrator to delete their OTP credential, or the same temporary account.

## Upgrades

Keycloak migrates its schema at the first start of a new version. **An executor rollback restores the old image but not the old schema**, so the old version may not start or may damage data. Recovery then means restoring the `keycloak` database from a dump.

- Patch releases arrive through Dependabot. Read the migration notes before merging: 26.8.2 changed the Admin API in a patch release.
- Minor and major releases are manual: take a fresh `pg-backup` run, check that it is complete, merge, then watch the first start.
- Pick the keycloak-config-cli tag `<cli>-<keycloak>` built for the same minor version.
- `tests/upgrade.sh` upgrades a database with real users from the released images. It proves the way forward only.
