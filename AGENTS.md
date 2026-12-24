# AGENTS.md — infra-keycloak

## Ownership and delivery

This repository owns the Keycloak image, the realm configuration and the job that applies it. `infra-ansible` owns manifests, secrets, networks and the sync hook; `infra-postgres` owns the tenant database; `infra-edge` owns TLS and access rules. README holds the runtime contract. Update it, `docs/rollout.md` and the consumers together.

CI signs and promotes only from protected `main`; a merge is a production release. The executor needs: workflow `ci.yml`, SHA tag equal to `latest`, a keyless cosign signature, the label `org.opencontainers.image.revision`, and a single manifest (`provenance: false`, `sbom: false`). CI never connects to the server. The GHCR packages must be public.

## Rules

- The repository is public. No personal data and no secrets, not even examples that look real. Secrets enter YAML only as `$(env:NAME)`, and `entrypoint.sh` must list each one in `require_secret`, or in `optional_pair` when the realms must work without it.
- Never declare people in realm files. Only service accounts belong under `users`.
- Keep every `import.managed.*` setting at `no-delete`. Removing something from YAML must never remove a user's role, client or passkey.
- `master` and `uye-internal` share one MFA block; edit both. `tests/lint_realms.py` compares them.
- The MFA flow must refuse a password alone, also for an account that has only a passkey. Do not replace `browser-mfa` with a flow that offers TOTP setup to such an account.
- A password reset must ask for an existing second factor and open no session. `reset-credentials-mfa` is the same in all three realms; the built-in reset flow also resets TOTP.
- Registration in `uye` never runs without Turnstile: the job refuses it, the step fails closed, and its keys never get a fallback. Whatever opens registration also opens the creation of accounts through Google, and nothing else does.
- Another provider never links an account without a proof, never vouches for an address, and never replaces the second factor. Only `uye` may have one.
- `master` gets no mail server, no reset and no email verification.
- Any new client: exact `https` redirect URIs, PKCE S256, `fullScopeAllowed: false` with explicit scope mappings, no password grant.
- Level 2 must stay the last part of `browser-levels`, with a maximum age of 0, and must refuse an account without a second factor instead of offering a setup. Recovery codes stay out of it. `level-2` and `google-level-2` are copies; edit both, `tests/lint_realms.py` compares them.
- Do not change `webAuthnPolicyPasswordlessRpId`; every passkey depends on it.
- `bootstrap` must stay repeatable. The temporary account is deleted last. Secrets never reach argv or output.
- Build options (`KC_DB`, features, health, metrics, event metrics) go in the builder stage; runtime options go in the final stage. `start --optimized` exits if a build option differs at runtime.
- All Keycloak stages in `docker/keycloak/Dockerfile` start from one `FROM` line. No Node and no Maven in the final stage. `providers/turnstile` has no dependencies at run time beyond Keycloak.
- Nobody is asked for a first or last name, and only uyeradio asks for its username. `uyeradio_username` stays bound to the client scope `uyeradio`, and that scope to that client; `tests/lint_realms.py` checks both. Only an administrator may change a name. keycloak-config-cli applies `userProfile` only with the attribute `userProfileEnabled: "true"`.
- `master` keeps the standard login theme.

## Themes

`make themes` shows every page with made-up data and reloads on a change: `http://localhost:5173/?theme=lexikon&page=login-otp.ftl&error=1`. `page` is the name of Keycloak's template; `src/login/mock.ts` holds the data. `make up` shows them in a real Keycloak at `http://localhost:8016/realms/uye/account`. Run the tools inside `theme/`, where mise provides Node and pnpm.

| Path in `theme/` | Content |
|---|---|
| `src/login/pages/` | What a page contains: fields, buttons, hidden inputs. The same for all themes |
| `src/login/shells/` | How a theme looks: one component and one stylesheet each |
| `src/login/i18n.ts` | All texts, also the ones that Keycloak's server puts on the pages |
| `src/login/site.ts` | Values of the site, such as the address of the privacy policy |
| `static/uye/account`, `static/*/email` | Account and mail themes as plain files; the mails of `lexikon` take what they do not change from `uye`. Keycloakify 11.16 cannot build the account pages from here |
| `tests/` | Playwright; see "Checks" |

- Server texts may contain HTML. Show them with `Html` from `ui/controls.tsx`, which sanitises; nothing else may set HTML.
- A form keeps Keycloak's field names and hidden inputs. Compare with the page of the same name in Keycloakify before changing one.
- Load nothing from other hosts; Turnstile on the registration and reset pages is the only exception. A new font comes from a package, Latin only, with its licence. Silom in `uyeradio` is only named as a font of the system; never add its file.
- Keep internal values out of the page source: `EXCLUSIONS` in `vite.config.ts`.
- Browsers keep files under `/resources/` for 30 days and the address changes only with the version of Keycloak. Vite puts a hash in the names of the login files; rename `uye-1.css` of the account theme by hand when it changes.
- Raise Keycloakify only to a version that supports the Keycloak in the Dockerfile. After raising Keycloak, look at the account pages: their markup belongs to Keycloak.

## Checks

```bash
make lint            # Compose, shellcheck, realm rules, promotion rules; needs Docker
make theme-check     # format, types and lint of theme/
tests/stack.sh       # bootstrap, interruption, idempotence, drift, logins; about 7 minutes
tests/upgrade.sh     # previous release to working tree; skips when there is no release
tests/browser.sh     # every login flow in every theme, in Chromium; about 6 minutes
```

Tests use their own Compose project, ports 18016 and 18025, so run one at a time (`TEST_KEYCLOAK_PORT`, `TEST_MAILPIT_PORT`), random secrets and a throwaway volume. `tests/keycloak_client.py` acts as the browser, the TOTP app and the passkey, with the Python standard library and `openssl`. A new login rule needs a check in `tests/checks.py` that fails without it.

These flow tests read plain HTML forms, so `tests/lib.sh` sets `LOGIN_THEME=keycloak.v2`. The themes have their own test: `tests/browser.sh` runs the released realms in a browser and looks at every page at phone and desktop width, in every colour scheme, with axe, and for requests to other hosts, console errors and Cyrillic. It needs `pnpm install` and once `pnpm exec playwright install chromium` in `theme/`. Arguments go to Playwright, for example `-g "lexikon .*reset"` with `--project=themes`. `TEST_SHOTS=<directory>` keeps the pictures. A new page needs a step in `theme/tests/themes.spec.ts`.

The image build runs the unit tests of `providers/turnstile`. `tests/outside.py` plays Cloudflare and Google for Keycloak: inside the test network their names lead to it, and Keycloak trusts its certificate. It answers what the Turnstile token or the code of Google says. The first half of each test runs without the keys; `turnstile_on` and `google_on` in `tests/lib.sh` add them, and `with_realm` applies a changed `uye.yaml`.

Use Conventional Commits without attribution to tools. Never push to `main`.
