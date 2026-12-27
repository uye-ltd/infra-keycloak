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
| `uye` | Applications | Email and password or passkey, TOTP optional except for uyepress and uyecast, 30 day sessions, registration off, Turnstile and Google off until their keys exist |

"MFA required" means a user-verified passkey, or a password with TOTP, a recovery code or a passkey. An account with no second factor must set up TOTP and recovery codes before its first login completes. The password grant is refused.

Everything is in English. Accounts in `uye` have an email, and a username where they use uyeradio. Keycloak never asks for a first or last name there. In `uye-internal` names are optional.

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

| Optional variable for `bootstrap` and `apply` | Value | Secret |
|---|---|---|
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | both or none | the second |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | both or none | the second |
| `UYEPRESS_CLIENT_SECRET` | same value as `APP_SITES__UYEPRESS__CLIENT_SECRET` of uye-gate; without it the client exists but is disabled | yes |
| `UYERADIO_CLIENT_SECRET` | same value as `APP_SITES__UYERADIO__CLIENT_SECRET` of uye-gate; without it the client exists but is disabled | yes |
| `UYECAST_CLIENT_SECRET` | same value as `APP_SITES__UYECAST__CLIENT_SECRET` of uye-gate; without it the client exists but is disabled | yes |
| `UYECAT_CLIENT_SECRET` | same value as `APP_SITES__UYECAT__CLIENT_SECRET` of uye-gate; without it the client exists but is disabled. Not Spotify's secret of the same name in the containers of uyecat | yes |

The values of Cloudflare and Google may have letters, digits, `.`, `-` and `_`. Every other value marked secret, except the database and temporary passwords, must be 64 lowercase hex characters (`openssl rand -hex 32`); the job refuses others. The job ignores variables it does not know, such as the names that older callers of `invite` pass. `docker run --env-file` does not strip quotes, so write bare `KEY=value` lines. Leave `WEBAUTHN_RP_ID` unset in production: the default is `uye.rocks`, and changing it later invalidates every passkey. Leave `LOGIN_THEME` unset too; only tests use it.

### Networks

| Network | Members | Why |
|---|---|---|
| `auth-net`, internal | Keycloak, the config job, Grafana, uye-gate, backends that verify tokens | token, JWKS and Admin API at `http://keycloak:8080`; back-channel logout at `http://uye-gate:8000` |
| `postgres-net` | Keycloak | database |
| `keycloak-egress` | Keycloak | loopback port; `challenges.cloudflare.com`, `oauth2.googleapis.com` and `www.googleapis.com` |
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

### uyepress

The admin area, also behind uye-gate. As for Lexikon, except:

| Setting | Value |
|---|---|
| Client ID | `uyepress`, disabled until the job has `UYEPRESS_CLIENT_SECRET` |
| Redirect URI | `https://press.uye.rocks/auth/callback` |
| Post-logout URI | `https://press.uye.rocks/` |
| Access token | `aud` is `uyepress-api`, `azp` is `uyepress` |
| Level | `acr` must be `"2"`; see "Levels" |
| Role claim | `roles` in the access token: `["admin"]`; absent when the user has no role |

Only the owner grants `admin`, by hand in the console and after the check below.

### uyeradio

The radio, also behind uye-gate, open to every account of `uye`: no role and no second factor. As for Lexikon, except:

| Setting | Value |
|---|---|
| Client ID | `uyeradio`, disabled until the job has `UYERADIO_CLIENT_SECRET` |
| Redirect URI | `https://radio.uye.rocks/auth/callback` |
| Post-logout URI | `https://radio.uye.rocks/` |
| Access token | `aud` is `uyeradio-api`, `azp` is `uyeradio` |
| Name claim | `uyeradio_username` in the access token only |
| Role claim | none |

The username is the user attribute `uyeradio_username`:

- 2 to 32 characters, `^[A-Za-z0-9][A-Za-z0-9_-]*$`, unique ignoring case. The case is kept.
- **Only uyeradio sees it.** The attribute is bound to the client scope `uyeradio`, which belongs to this client alone. The registration page of uyeradio has the field; those of the other sites, their tokens and the account pages do not, and they cannot change or remove it. Administrators always see it in the console.
- An account without one is asked at its next login to uyeradio, also inside an open session and after Google. The login does not finish without it.
- **Whoever has a name keeps it.** Only an administrator can change it: uyeradio stores the name, and a freed one could be taken by somebody else. The backend identifies accounts by `sub`, never by the name.
- **Two people can take one name in the same moment.** Keycloak checks before it writes and has no unique index for attributes. The unique constraint in the database of uyeradio then refuses the second account. Remove the attribute of that account in the console, Users, Attributes; its next login asks for another name. The same helps when an account was deleted here but not in uyeradio.
- A token has no `uyeradio_username` when an administrator removed the name after the login. The backend must refuse such a token.

`uye-unique-name` in `providers/turnstile` checks that the name is free and permanent; the other rules are in `uye.yaml`.

### uyecast

The programme scheduler of the radio, behind uye-gate.

| Setting | Value |
|---|---|
| Client ID | `uyecast`, disabled until the job has `UYECAST_CLIENT_SECRET` |
| Redirect URI | `https://cast.uye.rocks/auth/callback`; after logout `https://cast.uye.rocks/` |
| Backchannel logout | `http://uye-gate:8000/internal/backchannel-logout` |
| Access token | `aud` is `uyecast-api`, `azp` is `uyecast`, `preferred_username` is the username, `acr` is `"2"` |
| Role | client role `editor` in the claim `roles` of the access token; granted by hand, only to an account with a second factor |

The second factor and the refusal of an account without one are those of uyepress; see "Levels".

### uyecat

The music catalog, behind uye-gate.

| Setting | Value |
|---|---|
| Client ID | `uyecat`, disabled until the job has `UYECAT_CLIENT_SECRET` |
| Redirect URI | `https://cat.uye.rocks/auth/callback`; after logout `https://cat.uye.rocks/` |
| Backchannel logout | `http://uye-gate:8000/internal/backchannel-logout` |
| Access token | `aud` is `uyecat-api`, `azp` is `uyecat`, `preferred_username` is the username |
| Role | client role `editor` in the claim `roles` of the access token; without it the backend refuses every request; granted by hand |

No second factor is asked, unlike uyecast.

### Levels

The claim `acr` in the access token and the ID token says how strong the login was. It is a string.

| `acr` | Login |
|---|---|
| `"2"` | A passkey with user verification, or a password or Google and then TOTP or the passkey, for a client that asks for level 2 |
| `"1"` | A password or Google alone, a registration, and every login of a client that asks for nothing, whatever the user had |
| `"0"` | Only for a client that asks for nothing: a session without a level, for example from before the levels |

- Only uyepress and uyecast ask for level 2; what follows about uyepress holds for uyecast. For the others nothing changes: TOTP is asked only where the user set it up.
- **uyepress asks for a second factor at every login**, also in a session that used one a minute ago for something else. Within one login one code is enough.
- A session that another site opened is raised: the user enters only the second factor, and nobody is logged out anywhere. A session from before the levels needs the password too.
- **The level belongs to the login.** Renewed tokens keep `"2"` until the session of uyepress ends, at most 30 days after the login that opened the Keycloak session. No timer lowers it.
- The client has `minimum.acr.value: "2"`, so a login needs level 2 whatever `acr_values` in the address says. **This does not cover a registration**: one that starts on the login page of uyepress ends with a token at level 1. So the gate checks `acr` in the ID token and the backend in every access token.
- Ask with `acr_values`, not with an essential `acr` in `claims`: Keycloak checks the latter also at the end of a password reset and stops it.
- Recovery codes give no level. They only confirm a password reset.

**An account without a second factor** cannot log in to uyepress. It gets a page that says so, and no setup there: whoever has only the password would set up their own. The account pages, `https://auth.uye.rocks/realms/uye/account/`, let the first passkey or app in with the password alone. From then on Keycloak asks for one of them before another is added or one is removed.

The role `admin` opens nothing without a second factor, but it outlives the factor. So the owner keeps this order:

1. The person adds a passkey or an app on the account pages and tells the owner how many there are and when they were added.
2. The owner compares that with Users, Credentials in the console, and only then grants `admin`.
3. A lost factor: first take `admin` away, then delete the factor and reset the password. The person starts again at 1. The same when somebody removes their last factor.

A refusal counts as a failed login. Ten of them, or two within a second, lock the password and Google login of the account for a minute or more, as wrong passwords do.

## Themes

[Keycloakify](https://docs.keycloakify.dev) builds one jar from `theme/`. It holds the login themes `uye`, `lexikon`, `uyepress` and `uyeradio`, the account theme `uye` and the mail themes `uye` and `lexikon`.

| | Login pages | Account pages | Mail |
|---|---|---|---|
| `uye` | `uye`; the clients `lexikon`, `uyepress` and `uyeradio` have their own, `uyecast` and `uyecat` have none | `uye` | `uye`; `lexikon` for a login to Lexikon and for its invitations |
| `uye-internal` | `uye` | `uye` | `uye` |
| `master` | Keycloak's own | Keycloak's own | none |

`master` stays on the standard theme, so the way in for the administrator does not depend on our code. A client gets a login theme with the attribute `login_theme` and a mail theme with `email_theme`. Keycloak has no such setting for mails, so `ClientMailTheme` in `providers/turnstile` reads the second one. The sender is the same for all mails, because it belongs to the realm.

| Page | Where it appears |
|---|---|
| Login: password, passkey button and autofill | Every login. In `uye` by email, in `uye-internal` by username or email |
| Code from the app | After the password: always in `uye-internal`, in `uye` when the user set up an app. At every login to uyepress. After a reset link when the account has a second factor |
| Passkey as second step, another method | The same places in `uye-internal`; in `uye` for uyepress and after a reset link |
| Recovery code | After the password in `uye-internal`; after a reset link |
| Reset request, new password | "Forgot password?" and its link, the invitation, "Update" in the account pages, the first login of the administrator |
| Connect an app, recovery codes | First login in `uye-internal`; the account pages |
| Add a passkey, passkey failed, remove a method | The account pages |
| Check your mail | First login with an address that is not verified; after registration; to link Google to an account |
| One more step, done | Links from mails: invitation, confirmation, reset |
| Choose a username | The first login of an existing account to uyeradio |
| Error, page expired, sign out | Everywhere |
| Registration, Google button, consent after Google | When they are on; see "Registration, Turnstile and Google" |

Every other page shows Keycloakify's content in the look of the theme.

- **The pages of our themes need JavaScript**, because Keycloakify renders them in the browser. Without it they say so. The pages of `master`, the mails and their plain text version work without it.
- The browser loads nothing from other hosts, except Turnstile on the registration and reset pages. Fonts (OFL, Latin, with their licences) and pictures are in the jar. `uyeradio` uses the font Silom where the system has it, that is on macOS; its licence does not allow to ship it, so others get Chakra Petch.
- The page source holds only what the pages use. `theme/vite.config.ts` lists what is left out, for example the internal logout address of a client.
- **Back to the standard pages without a new image:** in the console of `master` choose `keycloak.v2` under Realm settings, Themes, Login theme, in `uye` and `uye-internal`, and in the clients `lexikon`, `uyepress` and `uyeradio` under Login settings. It works at once and lasts until the job applies the realms again, that is until the next release or a changed secret. With Turnstile on, nobody can reset a password meanwhile.

## Registration, Turnstile and Google

All of this concerns the realm `uye` only. `master` and `uye-internal` have no registration, no Turnstile and no other provider.

| | Without its keys | With its keys |
|---|---|---|
| Turnstile | The reset page is as it was; registration cannot be opened | On the reset page, and on the registration page once that is open |
| Google | No button; the address of the login is refused | The button logs in and links existing accounts. It creates accounts only while registration is open |

The job switches a feature on when it has both values of its pair, and off when it has none. Half a pair is an error.

### Opening registration

Change one line in `docker/config/realms/uye.yaml`, last of all:

```yaml
registrationAllowed: true
```

- **The job refuses this line without the Turnstile keys**, before it changes anything. If the keys disappear later, every run fails and the realm keeps its last configuration, so Turnstile stays on. The group in `uye-deploy` shows the reason.
- Turnstile is a required step of the registration even without keys, and then refuses everybody. So a registration opened by hand in the console lets nobody in, and the next run closes it.
- The same line lets Google create accounts. Keycloak itself would create them also while registration is off; the step `uye-idp-registration` stops that.
- The tests cover both positions of the line, so nothing else has to change.
- The local stack then needs a value in both Turnstile variables too.
- The words beside the checkbox link to the privacy policy, `https://lexikon.uye.rocks/privacy`, a page of the Lexikon web client. Its address is in `theme/src/login/site.ts`. It has to be public before registration opens.

### What a new user does

1. Email, consent and Turnstile on the registration page, at uyeradio also the username. The checkbox is required; Keycloak stores the time in the user attribute `terms_and_conditions`, in seconds since 1970.
2. The link in the mail, which verifies the address.
3. The password.

With Google: the account, the consent on a page of its own, then the same mail, and at uyeradio the username. Google vouches only for its own mail domains, so Keycloak checks every address itself (`trustEmail: false`). No names are stored and no tokens of Google.

**The other way, as in the approved mockup: the password on the registration page.** Set `always_set_password_on_register_form: "true"` in `uye.yaml`; pages and tests are ready. Keycloak calls this setting deprecated and less safe: somebody can register an address that is not theirs with a password they know, and when the owner opens the link in the mail, that password works.

### Google and existing accounts

- An account with the same address is never linked by itself. The person opens a link from a mail or enters the password of the account.
- The password of an account whose address was never verified is removed when the owner of the address comes with Google.
- Google replaces the password and nothing more: with TOTP set up, the code is asked after every login with Google.
- The page of uyepress has no Google button, but one session serves all clients of `uye`. Whoever logged in with Google elsewhere enters only the second factor there; see "Levels".

### Turnstile

`providers/turnstile/` is a small Java module with two steps for Turnstile, two steps for Google, the check of the username in uyeradio, their messages and the choice of the mail theme. The image build compiles and tests it against the Keycloak of the image. Nothing is packed into the jar.

- A request is refused unless Cloudflare answers `200` with `success`, our hostname and the name of the page (`register`, `reset`) within 5 seconds. The log has `Turnstile refused: <page>: <reason>` without the address, the token or the key; the event has the error `turnstile_failed`.
- The reset checks Turnstile before it looks for the user, so the answer is the same for every address.
- The address of the visitor is not sent to Cloudflare.
- **The secret key is in the configuration of the two steps**, which the job fills from `$(env:TURNSTILE_SECRET_KEY)`, like the secrets of the clients. An option of the server would need a restart for every change, and the job could not know whether the key exists, so it could not refuse an open registration. Keycloak treats the value as a secret: the console, the export and the admin events show asterisks.
- The address of Cloudflare is fixed in the code. In the tests its name leads to `tests/outside.py`.
- The realm's Content-Security-Policy is unchanged. The step adds `https://challenges.cloudflare.com` to `frame-src` for its own page only. Keycloak sets no `script-src`.
- The standard theme has no place for the box. While Turnstile is on, do not leave `uye` on `keycloak.v2`: nobody could reset a password.
- Cloudflare's test keys do not work here: with them the answer names another host and no page.

### Keys of Cloudflare and Google

infra-ansible, README, "Turnstile and Google", says where the values go.

**Cloudflare**, Turnstile, Add widget:

| Field | Value |
|---|---|
| Widget name | any |
| Hostname | `auth.uye.rocks` only; every subdomain of an entry is allowed too |
| Widget mode | Managed |
| Pre-clearance | No |

It shows the site key and the secret key.

**Google Cloud console**, a project of its own, Google Auth Platform:

| Page | Field | Value |
|---|---|---|
| Branding | App name, User support email, Developer contact | yours. No logo: it needs a verification by Google |
| Branding | Authorized domains | `uye.rocks` |
| Branding | Application home page, privacy policy | needed to publish the app |
| Audience | User type | External |
| Audience | Publishing status | "Testing" is enough at first: apps that ask only for `openid` and the email have no list of test users. Publish the app before registration opens |
| Data access | Scopes | `openid` and `.../auth/userinfo.email`, nothing else |
| Clients | Application type | Web application |
| Clients | Authorized JavaScript origins | empty |
| Clients | Authorized redirect URIs | `https://auth.uye.rocks/realms/uye/broker/google/endpoint` |

Google shows the client secret only once, when the client is created.

## Mail

`uye` and `uye-internal` send from `no-reply@uye.rocks` through the relay `uye-mail:25` on `mail-net` ([relay contract](https://github.com/uye-ltd/uye-mail/tree/main/relay)). Without the relay Keycloak runs normally, but verification and reset mails are lost: Keycloak does not retry, and the reset page does not say so. Look for `email_send_failed` in the events.

| | `uye`, `uye-internal` | `master` |
|---|---|---|
| Email verification | on | off |
| Password reset by email | on | off |
| Mail server | relay | none |

- **The reset never replaces the second factor.** An account with TOTP, a passkey or recovery codes must use one of them after opening the link, before it can set a new password. The reset opens no session; the normal login follows.
- One reset mail per user in two minutes; in `uye` the mail that confirms an address is not repeated faster either. Links live for 30 minutes and work once.
- **`master` does not depend on mail:** whoever reads a mailbox must not reach the server administrator. Lost access goes through "Recovery".
- `create-admin` marks the address as verified, so the first administrator needs no mail. A changed address must be verified again. If mail does not work, set "Email verified" in the console of `master`.
- A user created by hand gets a verification mail at the first login, unless "Email verified" is set.

### Invitations

Registration is off, so people come in through `invite`. On the server run `playbooks/keycloak-invite.yml` of infra-ansible, which asks for the address.

- Keycloak sends one mail with a link that works once within 3 days. It verifies the address and asks for a password, then shows a link to Lexikon. It opens no session.
- `invite` never sets a password and never marks an address as verified. Only opening the link does that.
- Someone who can already log in, with a password, a passkey or Google, gets only the role and keeps everything.
- **An account whose address was never verified is deleted and created again.** Nobody could log in to it yet, and anybody could have registered it, so no password, second factor or linked identity in it is trusted. Roles given to it by hand are lost. Users cannot lose the verified state themselves, because they cannot change their address, not even through Google; `tests/checks.py` checks that.
- **An administrator can.** Whoever switches "Email verified" off by hand and then invites the person deletes the account with its passkeys and its ID, by which Lexikon knows the person. Switch it on again first.
- So repeat the command to send the mail again. The older link then stops working.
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
- Changing a login flow recreates it: logins in progress fail and must be restarted, open sessions stay. Switching Turnstile on or off does this to the reset flow of `uye`.
- People are never listed in YAML, because this repository is public.

## Recovery

If `uye-config` stops working, or its secret has to be rotated, stop Keycloak and create a new temporary account in the same database, using the server's image and environment:

```bash
kc.sh bootstrap-admin service --optimized --client-id:env=KC_BOOTSTRAP_ADMIN_CLIENT_ID --client-secret:env=KC_BOOTSTRAP_ADMIN_CLIENT_SECRET
```

Start Keycloak and run `bootstrap` with the new `UYE_CONFIG_CLIENT_SECRET`. The Grafana, Lexikon, uyepress, uyeradio, uyecast and uyecat secrets need no such step: change one in both places and run `bootstrap`.

An administrator who lost every second factor needs another administrator to delete their OTP credential, or the same temporary account.

## Upgrades

Keycloak migrates its schema at the first start of a new version. **An executor rollback restores the old image but not the old schema**, so the old version may not start or may damage data. Recovery then means restoring the `keycloak` database from a dump.

- Patch releases arrive through Dependabot. Read the migration notes before merging: 26.8.2 changed the Admin API in a patch release.
- Minor and major releases are manual: take a fresh `pg-backup` run, check that it is complete, merge, then watch the first start.
- Pick the keycloak-config-cli tag `<cli>-<keycloak>` built for the same minor version.
- `tests/upgrade.sh` upgrades a database with real users from the released images. It proves the way forward only.
