#!/usr/bin/env python3
"""Behaviour checks against a running stack. Usage: checks.py <check>... (see the bottom)."""
import json
import os
import re
import sys
import time
from urllib.parse import urlencode

from keycloak_client import INTERNAL, PUBLIC, Admin, Browser, Passkey, Totp, claims, http_request, mails, token_request

REDIRECT = "https://grafana.uye.rocks/login/generic_oauth"
INTERNAL_REALM = "uye-internal"
PASSWORD = "correct-horse-battery"
GRAFANA_SECRET = os.environ["GRAFANA_CLIENT_SECRET"]
LEXIKON_REDIRECT = "https://lexikon.uye.rocks/auth/callback"
config = Admin("uye-config", os.environ["UYE_CONFIG_CLIENT_SECRET"])
temporary = Admin(os.environ["KC_BOOTSTRAP_ADMIN_CLIENT_ID"], os.environ["KC_BOOTSTRAP_ADMIN_CLIENT_SECRET"])


def expect(condition, message):
    if not condition:
        raise AssertionError(message)
    print(f"  ok: {message}")


def wait_partial():
    """Return once the interrupted run has written something but has not finished."""
    target = sys.argv[2]
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if target == "uye-config":
            if temporary.client_uuid("master", "uye-config"):
                return
        elif http_request("GET", f"{INTERNAL}/realms/{target}")[0] == 200:
            return
        time.sleep(0.05)
    raise AssertionError(f"{target} never appeared")


def temporary_works():
    expect(temporary.can_login(), "temporary account can log in")
    temporary("GET", "master/clients")


def temporary_gone():
    expect(not temporary.can_login(), "temporary account cannot log in")
    expect(config.client_uuid("master", temporary.login["client_id"]) is None, "temporary client is deleted")
    expect(config.user_id("master", "service-account-" + temporary.login["client_id"]) is None,
           "its service account user is deleted")


def config_refused():
    expect(not config.can_login(), "the rotated uye-config secret is not valid yet")


def config_works():
    names = {realm["realm"] for realm in config("GET", "")}
    expect(names == {"master", "uye", "uye-internal"}, "uye-config manages exactly the three realms")
    probe = config("GET", "uye")["displayName"]
    config("PUT", "uye", {"displayName": "probe"})
    config("PUT", "uye", {"displayName": probe})
    expect(config("GET", "uye")["displayName"] == probe, "uye-config can write to a realm")


def settings():
    master, uye, internal = (config("GET", name) for name in ("master", "uye", "uye-internal"))
    expect((master["ssoSessionIdleTimeout"], master["ssoSessionMaxLifespan"], master["accessTokenLifespan"])
           == (1800, 36000, 60), "master keeps the short default sessions")
    for realm in (uye, internal):
        name, month = realm["realm"], 30 * 86400
        expect((realm["accessTokenLifespan"], realm["ssoSessionIdleTimeout"], realm["ssoSessionMaxLifespan"])
               == (300, month, month), f"{name}: 5 min tokens, 30 day sessions")
        expect(realm["verifyEmail"] and realm["resetPasswordAllowed"] and realm["smtpServer"]["host"] == "uye-mail"
               and realm["smtpServer"]["from"] == "no-reply@uye.rocks",
               f"{name}: email verification and password reset through uye-mail")
    expect(not master["smtpServer"] and not master["verifyEmail"] and not master["resetPasswordAllowed"],
           "master: no mail, no password reset")
    for realm in (master, uye, internal):
        name = realm["realm"]
        expect(realm["resetCredentialsFlow"] == "reset-credentials-mfa", f"{name}: the reset flow keeps the second factor")
        expect(realm["bruteForceProtected"] and not realm["registrationAllowed"]
               and "length(12)" in realm["passwordPolicy"] and "notEmail" in realm["passwordPolicy"],
               f"{name}: brute-force protection, password policy, no registration")
        expect(realm["webAuthnPolicyPasswordlessPasskeysEnabled"]
               and realm["webAuthnPolicyPasswordlessRpId"] == "uye.rocks"
               and realm["webAuthnPolicyPasswordlessUserVerificationRequirement"] == "required",
               f"{name}: user-verified passkeys with RP ID uye.rocks")
        expect(realm["eventsEnabled"] and realm["adminEventsEnabled"] and realm["eventsExpiration"] == 2592000
               and realm["attributes"]["adminEventsExpiration"] == "2592000"
               and realm["eventsListeners"] == ["jboss-logging"], f"{name}: events kept 30 days and logged")
        expect(not realm["internationalizationEnabled"] and set(realm["supportedLocales"]) == {"en"}
               and realm["defaultLocale"] == "en", f"{name}: English only")
    forms = os.environ.get("LOGIN_THEME")  # lib.sh puts the pages back on plain HTML forms
    for realm in (uye, internal):
        expect((realm["loginTheme"], realm["emailTheme"], realm["accountTheme"]) == (forms or "uye", "uye", "uye"),
               f"{realm['realm']}: login, mail and account themes")
    expect(not {"loginTheme", "emailTheme", "accountTheme"} & {k for k, v in master.items() if v},
           "master: only standard themes")
    lexikon = config("GET", "uye/clients?clientId=lexikon")[0]
    expect(lexikon["attributes"]["login_theme"] == (forms or "lexikon"), "uye: Lexikon has its own login theme")
    attributes = {realm: {a["name"]: a for a in config("GET", f"{realm}/users/profile")["attributes"]}
                  for realm in ("uye", INTERNAL_REALM)}
    expect(set(attributes["uye"]) == {"username", "email"}, "uye: the profile has no names")
    expect(all("required" not in attributes[INTERNAL_REALM][name] for name in ("firstName", "lastName")),
           f"{INTERNAL_REALM}: names are optional")


# --- state ---------------------------------------------------------------------------------

def snapshot():
    """Everything the job could change, with internal IDs, so recreated objects are visible too.

    With --no-flow-ids the IDs inside login flows are masked: repairing a flow recreates it.
    """
    flow_ids = "--no-flow-ids" not in sys.argv
    state = {}
    for realm in ("master", "uye", "uye-internal"):
        get = lambda path: config("GET", f"{realm}/{path}")
        part = {"realm": config("GET", realm)}
        # Written by keycloak-config-cli on each run: its own bookkeeping, not configuration.
        part["realm"]["attributes"] = {k: v for k, v in part["realm"]["attributes"].items()
                                       if not k.startswith("de.adorsys.keycloak.config")}
        for path in ("clients?max=500", "client-scopes", "roles?briefRepresentation=false", "components",
                     "authentication/required-actions", "identity-provider/instances",
                     "default-default-client-scopes", "default-optional-client-scopes", "users/profile",
                     "groups?briefRepresentation=false&max=500", "client-policies/policies"):
            part[path] = get(path)
        part["flows"] = {flow["alias"]: (flow, get(f"authentication/flows/{flow['alias'].replace(' ', '%20')}/executions"))
                         for flow in get("authentication/flows")}
        configs = [e["authenticationConfig"] for _, executions in part["flows"].values()
                   for e in executions if e.get("authenticationConfig")]
        part["flow-configs"] = [get(f"authentication/config/{c}") for c in configs]
        if not flow_ids:
            for key in ("flows", "flow-configs"):
                part[key] = json.loads(re.sub(r'"[0-9a-f]{8}-[0-9a-f-]{27}"', '"id"', json.dumps(part[key])))
        part["client-roles"] = {c["clientId"]: get(f"clients/{c['id']}/roles?briefRepresentation=false")
                                for c in part["clients?max=500"]}
        part["scope-mappings"] = {c["clientId"]: get(f"clients/{c['id']}/scope-mappings")
                                  for c in part["clients?max=500"]}
        users = get("users?max=500")
        for client in part["clients?max=500"]:
            if client["serviceAccountsEnabled"]:
                users.append(get(f"clients/{client['id']}/service-account-user"))
        part["users"] = {u["username"]: (u, get(f"users/{u['id']}/role-mappings"), get(f"users/{u['id']}/groups"),
                                         [c["id"] for c in get(f"users/{u['id']}/credentials")]) for u in users}
        state[realm] = part

    def ordered(value):
        if isinstance(value, dict):
            return {k: ordered(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return sorted((ordered(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
        return value
    with open(sys.argv[2], "w", encoding="utf-8") as stream:
        json.dump(ordered(state), stream, indent=1, sort_keys=True, ensure_ascii=False)


def assign_client_role(realm, username, client_id, role):
    user, client = config.user_id(realm, username), config.client_uuid(realm, client_id)
    config("POST", f"{realm}/users/{user}/role-mappings/clients/{client}",
           [config("GET", f"{realm}/clients/{client}/roles/{role}")])


def create_user(realm, username, **extra):
    config("POST", f"{realm}/users", {
        "username": username, "email": username if "@" in username else f"{username}@example.com",
        "emailVerified": True, "enabled": True,
        "credentials": [{"type": "password", "value": PASSWORD, "temporary": False}], **extra})
    return config.user_id(realm, username)


def manual_state():
    """What an administrator would add by hand in the console."""
    create_user(INTERNAL_REALM, "manual-user")
    assign_client_role(INTERNAL_REALM, "manual-user", "grafana", "viewer")
    create_user("uye", "manual@example.com")
    assign_client_role("uye", "manual@example.com", "lexikon", "access")
    config("POST", "uye/roles", {"name": "manual-role"})
    config("POST", "uye/clients", {"clientId": "manual-client", "publicClient": True})
    config("POST", "uye/groups", {"name": "manual-group"})
    user = config.user_id("uye", "manual@example.com")
    config("POST", f"uye/users/{user}/role-mappings/realm", [config("GET", "uye/roles/manual-role")])
    print("  manual users, roles, client and group created")


def manual_survives():
    names = lambda realm, user: json.dumps(config("GET", f"{realm}/users/{config.user_id(realm, user)}/role-mappings"))
    expect('"viewer"' in names(INTERNAL_REALM, "manual-user"), "manually assigned Grafana role survives")
    expect('"manual-role"' in names("uye", "manual@example.com"), "manually assigned realm role survives")
    expect('"access"' in names("uye", "manual@example.com"), "manually granted Lexikon access survives")
    expect(config.client_uuid("uye", "manual-client"), "manually created client survives")
    expect([g for g in config("GET", "uye/groups") if g["name"] == "manual-group"], "manually created group survives")


def drift():
    """Weaken declared settings by hand; the next apply must put them back."""
    config("PUT", "uye", {"registrationAllowed": True, "accessTokenLifespan": 999, "emailTheme": "keycloak"})
    config("PUT", INTERNAL_REALM, {"browserFlow": "browser", "resetCredentialsFlow": "reset credentials",
                                   "verifyEmail": False})
    config("PUT", "uye", {"smtpServer": {"host": "evil.example", "from": "x@evil.example"}})
    client = config("GET", f"{INTERNAL_REALM}/clients?clientId=grafana")[0]
    client["redirectUris"] = ["https://evil.example/*"]
    config("PUT", f"{INTERNAL_REALM}/clients/{client['id']}", client)
    client = config("GET", "uye/clients?clientId=lexikon")[0]
    client["attributes"].update({"backchannel.logout.url": "https://evil.example/", "login_theme": "base"})
    config("PUT", f"uye/clients/{client['id']}", {**client, "fullScopeAllowed": True})
    flow = config("GET", f"{INTERNAL_REALM}/authentication/flows/browser-mfa/executions")
    otp = next(e for e in flow if e.get("providerId") == "auth-otp-form" and e["requirement"] == "REQUIRED")
    config("PUT", f"{INTERNAL_REALM}/authentication/flows/browser-mfa/executions", {**otp, "requirement": "DISABLED"})
    print("  registration, token lifetime, login and reset flows, themes, mail server, clients and MFA step changed by hand")


# --- logins --------------------------------------------------------------------------------

def grafana_login():
    return Browser().authorize(INTERNAL_REALM, "grafana", REDIRECT)


def finish_setup(browser):
    """Walk through every required action until login completes; returns what was set up.

    Only master keeps the profile of Keycloak, which asks for a name.
    """
    done = {}
    for _ in range(8):
        if browser.code:
            break
        if "kc-totp-settings-form" in browser.forms:
            done["totp"] = Totp(browser.forms["kc-totp-settings-form"]["fields"]["totpSecret"])
            browser.submit("kc-totp-settings-form", totp=done["totp"].code(), userLabel="test")
        elif "kc-recovery-codes-settings-form" in browser.forms:
            fields = browser.forms["kc-recovery-codes-settings-form"]["fields"]
            done["codes"] = fields["generatedRecoveryAuthnCodes"].split(",")
            browser.submit("kc-recovery-codes-settings-form")
        elif "kc-passwd-update-form" in browser.forms:
            done["password"] = PASSWORD
            browser.submit("kc-passwd-update-form", **{"password-new": PASSWORD, "password-confirm": PASSWORD})
        elif "kc-update-profile-form" in browser.forms:
            done["profile"] = True
            browser.submit("kc-update-profile-form", username=os.environ["UYE_ADMIN_USERNAME"],
                           email=os.environ["UYE_ADMIN_EMAIL"], firstName="Test", lastName="Admin")
        else:
            raise AssertionError(f"unexpected page: {browser.shown()}")
    return done


def forgive(user):
    """Failures in quick succession lock an account for a minute; clear that between checks."""
    config("DELETE", f"{INTERNAL_REALM}/attack-detection/brute-force/users/{user}")


def mfa():
    user = create_user(INTERNAL_REALM, "mfa-user")
    assign_client_role(INTERNAL_REALM, "mfa-user", "grafana", "admin")

    browser = grafana_login().password("mfa-user", "wrong-password-123")
    expect(browser.code is None and "kc-form-login" in browser.forms, "wrong password is refused")
    grafana_login().password("mfa-user", "wrong-password-123")
    browser = grafana_login().password("mfa-user", PASSWORD)
    expect(browser.code is None and "kc-form-login" in browser.forms,
           "after two quick failures even the right password is refused for a while")
    forgive(user)

    browser = grafana_login().password("mfa-user", PASSWORD)
    expect(browser.code is None and "kc-totp-settings-form" in browser.forms,
           "password alone with no second factor stops at mandatory TOTP setup")
    browser.authorize(INTERNAL_REALM, "grafana", REDIRECT)
    expect(browser.code is None, "abandoning the setup does not leave a usable session")

    browser = grafana_login().password("mfa-user", PASSWORD)
    done = finish_setup(browser)
    app, codes = done["totp"], done["codes"]
    expect(browser.code and len(codes) >= 10, "TOTP setup also issues recovery codes, then login completes")
    check_grafana_tokens(browser, ["admin"])

    browser = grafana_login().password("mfa-user", PASSWORD)
    expect(browser.code is None and "kc-otp-login-form" in browser.forms, "password then asks for the code")
    browser.submit("kc-otp-login-form", otp="000000")
    expect(browser.code is None, "wrong TOTP code is refused")
    forgive(user)
    expect(browser.submit("kc-otp-login-form", otp=app.code()).code, "password and TOTP complete the login")

    browser = grafana_login().password("mfa-user", PASSWORD)
    choose(browser, "auth-recovery-authn-code-form")
    form = next(f for f in browser.forms if f and "recovery" in f)
    browser.submit(form, recoveryCodeInput=codes[0])
    expect(browser.code, "password and a recovery code complete the login")
    browser = grafana_login().password("mfa-user", PASSWORD)
    choose(browser, "auth-recovery-authn-code-form")
    browser.submit(form, recoveryCodeInput=codes[0])
    expect(browser.code is None, "a used recovery code is refused")
    forgive(user)

    # Passkey: registered from an authenticated session, as the account console does.
    config("POST", "uye-internal/users/" + user + "/logout")
    browser = Browser().authorize(INTERNAL_REALM, "grafana", REDIRECT, kc_action="webauthn-register-passwordless")
    browser.password("mfa-user", PASSWORD)
    browser.submit("kc-otp-login-form", otp=app.code())
    passkey = Passkey()
    passkey.register(browser)
    expect(browser.code, "passkey registered")
    browser = grafana_login()
    passkey.authenticate(browser, verified=False)
    expect(browser.code is None, "passkey without user verification is refused")
    forgive(user)
    browser = passkey.authenticate(grafana_login())
    expect(browser.code, "user-verified passkey completes the login without password or TOTP")
    check_grafana_tokens(browser, ["admin"])

    # Only the passkey is left: a stolen password must not be able to enrol a new TOTP device.
    for credential in config("GET", f"{INTERNAL_REALM}/users/{user}/credentials"):
        if credential["type"] in ("otp", "recovery-authn-codes"):
            config("DELETE", f"{INTERNAL_REALM}/users/{user}/credentials/{credential['id']}")
    browser = grafana_login().password("mfa-user", PASSWORD)
    expect(browser.code is None and "webauth" in browser.forms and "kc-totp-settings-form" not in browser.forms,
           "with only a passkey, the password asks for the passkey and offers no TOTP setup")
    expect(passkey.authenticate(browser).code, "password and passkey complete the login")
    request_reset(INTERNAL_REALM, "mfa-user")
    browser = mail_browser(INTERNAL_REALM).open(link("mfa-user@example.com", 1))
    expect("webauth" in browser.forms and "kc-passwd-update-form" not in browser.forms,
           "with only a passkey, a reset link asks for the passkey before a new password")


def choose(browser, authenticator):
    """Open "Try another way" and pick an authenticator, if it is not shown already."""
    if any(form and "recovery" in form for form in browser.forms):
        return
    browser.submit("kc-select-try-another-way-form", tryAnotherWay="on")
    executions = config("GET", f"{INTERNAL_REALM}/authentication/flows/browser-mfa/executions")
    wanted = next(e["id"] for e in executions if e.get("providerId") == authenticator)
    browser.submit("kc-select-credential-form", authenticationExecution=wanted)


def check_grafana_tokens(browser, roles):
    status, answer = browser.redeem(INTERNAL_REALM, "grafana", GRAFANA_SECRET)
    expect(status == 200, "Grafana redeems the code at the internal URL")
    issuer = f"{PUBLIC}/realms/{INTERNAL_REALM}"
    for kind in ("access_token", "id_token"):
        token = claims(answer[kind])
        expect(token["iss"] == issuer and token.get("roles") == roles, f"{kind}: public issuer, roles={roles}")
    status, _, text = http_request("GET", f"{INTERNAL}/realms/{INTERNAL_REALM}/protocol/openid-connect/userinfo",
                                   {"Authorization": "Bearer " + answer["access_token"]})
    expect(status == 200 and json.loads(text).get("roles") == roles, "userinfo at the internal URL has the roles")


def grafana_client():
    status, _, text = http_request("GET", f"{INTERNAL}/realms/{INTERNAL_REALM}/.well-known/openid-configuration")
    document = json.loads(text)
    expect(document["issuer"] == f"{PUBLIC}/realms/{INTERNAL_REALM}"
           and document["authorization_endpoint"].startswith(PUBLIC)
           and document["token_endpoint"].startswith(INTERNAL) and document["jwks_uri"].startswith(INTERNAL),
           "internal discovery: public issuer and login, internal token and JWKS endpoints")
    browser = Browser().authorize(INTERNAL_REALM, "grafana", REDIRECT, code_challenge=None, code_challenge_method=None)
    expect("kc-form-login" not in browser.forms and "error=invalid_request" in browser.url, "login without PKCE is refused")
    browser = Browser().authorize(INTERNAL_REALM, "grafana", REDIRECT + "/x")
    expect(browser.status == 400 and not browser.forms, "another redirect URI is refused")
    logout = f"{PUBLIC}/realms/{INTERNAL_REALM}/protocol/openid-connect/logout?"
    for target, wanted in (("https://grafana.uye.rocks/login", True), ("https://grafana.uye.rocks/other", False)):
        status, _, _ = http_request("GET", logout + urlencode({"client_id": "grafana", "post_logout_redirect_uri": target}))
        expect((status < 400) == wanted, f"post-logout {target}: {'accepted' if wanted else 'refused'}")
    # A user with no role gets no claim, which Grafana refuses with role_attribute_strict.
    create_user(INTERNAL_REALM, "no-role")
    browser = grafana_login().password("no-role", PASSWORD)
    finish_setup(browser)
    check_grafana_tokens(browser, None)
    browser = grafana_login().password("manual-user", PASSWORD)
    finish_setup(browser)
    status, answer = browser.redeem(INTERNAL_REALM, "grafana", GRAFANA_SECRET, verifier="x" * 64)
    expect(status == 400, "a wrong PKCE verifier is refused")


def password_grant():
    for realm in ("master", "uye", INTERNAL_REALM):
        status, answer = token_request(realm, {"grant_type": "password", "client_id": "admin-cli",
                                               "username": "mfa-user", "password": PASSWORD})
        expect(status in (400, 401) and answer["error"] == "unauthorized_client", f"{realm}: admin-cli has no password grant")
    # Even a client that enables the grant by mistake gets nothing from the bound flow.
    config("POST", f"{INTERNAL_REALM}/clients", {"clientId": "grant-probe", "publicClient": True,
                                                 "directAccessGrantsEnabled": True})
    status, answer = token_request(INTERNAL_REALM, {"grant_type": "password", "client_id": "grant-probe",
                                                    "username": "no-role", "password": PASSWORD})
    config("DELETE", f"{INTERNAL_REALM}/clients/{config.client_uuid(INTERNAL_REALM, 'grant-probe')}")
    expect(status >= 400 and "access_token" not in answer, "password grant is denied by the realm flow")


def registration():
    for realm in ("uye", INTERNAL_REALM, "master"):
        redirect = f"{PUBLIC}/realms/{realm}/account/"
        browser = Browser().authorize(realm, "account-console", redirect)
        expect("kc-form-login" in browser.forms and "/registrations" not in browser.text
               and "login-actions/registration" not in browser.text, f"{realm}: login page has no registration link")
        browser._go("GET", browser.forms["kc-form-login"]["action"].replace("/authenticate", "/registration"))
        expect("kc-register-form" not in browser.forms and browser.status >= 400, f"{realm}: registration page is refused")
        status, _, _ = http_request("POST", f"{PUBLIC}/realms/{realm}/clients-registrations/openid-connect",
                                    {"Content-Type": "application/json"}, json.dumps({"redirect_uris": ["https://x.example/"]}))
        expect(status in (401, 403), f"{realm}: anonymous client registration is refused")


# --- mail ----------------------------------------------------------------------------------

def account_login(realm, **extra):
    return Browser().authorize(realm, "account-console", f"{PUBLIC}/realms/{realm}/account/", **extra)


def link(address, number):
    """The login link in the newest of `number` messages to an address."""
    deadline = time.monotonic() + 15
    while len(found := mails(address)) < number and time.monotonic() < deadline:
        time.sleep(0.3)
    if len(found) != number:
        raise AssertionError(f"expected {number} messages to {address}, found {len(found)}")
    if found[0]["From"]["Address"] != "no-reply@uye.rocks":
        raise AssertionError(f"wrong sender: {found[0]['From']}")
    return re.search(re.escape(PUBLIC) + r"/realms/\S+/login-actions/action-token\?\S+", found[0]["Text"]).group(0)


def request_reset(realm, username):
    """Open "Forgot password?" from the login page and ask for the link."""
    browser = account_login(realm)
    browser.open(browser.forms["kc-form-login"]["action"].replace("/authenticate", "/reset-credentials"))
    return browser.submit("kc-reset-password-form", username=username)


def mail_browser(realm):
    """Another browser than the one that asked: a mail is often opened on the phone."""
    browser = Browser()
    browser.redirect_uri = f"{PUBLIC}/realms/{realm}/account/"
    return browser


def reset_cooldown(realm, seconds):
    """Change the pause between two reset mails by hand; the next apply restores it."""
    executions = config("GET", f"{realm}/authentication/flows/reset-credentials-mfa/executions")
    key = next(e["authenticationConfig"] for e in executions if e.get("providerId") == "reset-credential-email")
    settings = config("GET", f"{realm}/authentication/config/{key}")
    settings["config"]["emailResendCooldownSeconds"] = str(seconds)
    config("PUT", f"{realm}/authentication/config/{key}", settings)


def change_password(browser, password):
    return browser.submit("kc-passwd-update-form", **{"password-new": password, "password-confirm": password})


def reset():
    """The link in a reset mail must never replace the second factor or open a session."""
    new, newer = "another-horse-battery", "third-horse-battery"
    for realm, name in ((INTERNAL_REALM, "reset-user"), ("uye", "uye-reset@example.com")):
        address = name if "@" in name else f"{name}@example.com"
        user = create_user(realm, name)
        locked = lambda: config("DELETE", f"{realm}/attack-detection/brute-force/users/{user}")

        expect("login-actions/reset-credentials" in account_login(realm).text, f"{realm}: login page offers the reset")
        request_reset(realm, "nobody@example.com")
        request_reset(realm, name)
        request_reset(realm, name)
        url = link(address, 1)
        expect(not mails("nobody@example.com"), f"{realm}: no mail for an unknown user, one for two quick requests")

        # No second factor yet: the new password works, but the normal login rules follow.
        browser = mail_browser(realm)
        change_password(browser.open(url), new)
        expect(browser.code is None, f"{realm}: the reset opens no session")
        browser = account_login(realm).password(name, PASSWORD)
        expect(browser.code is None and "kc-form-login" in browser.forms, f"{realm}: the old password is refused")
        locked()
        browser.open(url)
        expect("kc-passwd-update-form" not in browser.forms and browser.code is None, f"{realm}: the link works once")

        # TOTP is optional in uye, so set it up on purpose there.
        browser = account_login(realm, **({"kc_action": "CONFIGURE_TOTP"} if realm == "uye" else {})).password(name, new)
        expect("kc-totp-settings-form" in browser.forms and browser.code is None, f"{realm}: TOTP setup after the reset")
        app = finish_setup(browser)["totp"]

        # With TOTP the link leads to the code, not to the new password.
        reset_cooldown(realm, 0)
        request_reset(realm, name)
        browser = mail_browser(realm).open(link(address, 2))
        expect("kc-otp-login-form" in browser.forms and "kc-passwd-update-form" not in browser.forms,
               f"{realm}: the link asks for the TOTP code before a new password")
        browser.submit("kc-otp-login-form", otp="000000")
        expect("kc-passwd-update-form" not in browser.forms and browser.code is None, f"{realm}: a wrong code is refused")
        locked()
        browser.submit("kc-otp-login-form", otp=app.code())
        change_password(browser, newer)
        expect(browser.code is None, f"{realm}: the reset with TOTP opens no session")
        browser = account_login(realm).password(name, newer)
        expect("kc-otp-login-form" in browser.forms and browser.code is None, f"{realm}: the login still asks for TOTP")
        expect(browser.submit("kc-otp-login-form", otp=app.code()).code, f"{realm}: new password and the same TOTP work")

    browser = account_login("master")
    expect("reset-credentials" not in browser.text, "master: login page offers no reset")
    browser.open(browser.forms["kc-form-login"]["action"].replace("/authenticate", "/reset-credentials"))
    expect(browser.status >= 400 and "kc-reset-password-form" not in browser.forms, "master: the reset page is refused")


def verify_email():
    name = "unverified@example.com"
    create_user("uye", name, emailVerified=False)
    browser = account_login("uye").password(name, PASSWORD)
    expect(browser.code is None, "uye: an unverified address stops the login")
    browser.open(link(name, 1))
    if "kc-info-message" in browser.text and not browser.code:  # "Click here to proceed"
        browser.open(re.search(r'href="([^"]+action-token[^"]+)"', browser.text).group(1).replace("&amp;", "&"))
    expect(config("GET", f"uye/users/{config.user_id('uye', name)}")["emailVerified"], "uye: the link verifies the address")
    expect(account_login("uye").password(name, PASSWORD).code, "uye: then the login completes")


def has_access(name):
    roles = config("GET", f"uye/users/{config.user_id('uye', name)}/role-mappings").get("clientMappings", {})
    return [role["name"] for role in roles.get("lexikon", {}).get("mappings", [])] == ["access"]


def accept_invitation(browser, password=PASSWORD):
    """From the opened link through "Click here to proceed" and the forms to the last page."""
    browser.open(re.search(r'href="([^"]+action-token[^"]+)"', browser.text).group(1).replace("&amp;", "&"))
    if password:
        change_password(browser, password)
    expect(browser.code is None and 'href="https://lexikon.uye.rocks/"' in browser.text,
           "invite: the last page links to Lexikon and opens no session")


def lexikon_roles(name, password=PASSWORD):
    browser = Browser().authorize("uye", "lexikon", LEXIKON_REDIRECT).password(name, password)
    if not browser.code:
        return None
    return claims(browser.redeem("uye", "lexikon", os.environ["LEXIKON_CLIENT_SECRET"])[1]["access_token"]).get("roles")


def invite_seed():
    """Accounts that existed before their invitation."""
    create_user("uye", "password-only@example.com", emailVerified=False)
    create_user("uye", "disabled@example.com", enabled=False)


def invited():
    """One step of the invitation; stack.sh runs `invite` before each."""
    step, new = sys.argv[2], "new.person@example.com"
    account = lambda name: config("GET", f"uye/users/{config.user_id('uye', name)}")
    if step == "new":
        user = account(new)
        expect(not user["emailVerified"] and user["enabled"] and has_access(new),
               "invite: the user exists with the role access, the address is not verified")
        expect(not user.get("firstName") and not user.get("lastName"), "invite: names from an older helper are ignored")
        expect(not config("GET", f"uye/users/{user['id']}/credentials"), "invite: no password is set")
        token = claims(re.search(r"key=([^&\s]+)", link(new, 1)).group(1))
        expect(token["exp"] - token["iat"] == 3 * 86400, "invite: the link works for 3 days")
    elif step == "again":
        url = link(new, 2)
        browser = mail_browser("uye").open(url)
        accept_invitation(browser)
        expect(account(new)["emailVerified"], "invite: opening the link verified the address, nobody asked for a name")
        expect(lexikon_roles(new) == ["access"], "invite: then the login to Lexikon works with the role")
        browser = mail_browser("uye").open(url)
        expect("kc-passwd-update-form" not in browser.forms and "action-token" not in browser.text, "invite: the link works once")
    elif step == "finished":
        expect(len(mails(new)) == 2 and lexikon_roles(new) == ["access"], "invite: no third mail, the password still works")
    elif step == "password-only":
        name = "password-only@example.com"
        expect(not account(name)["emailVerified"] and has_access(name), "invite: a repeated invitation verifies nothing by itself")
        accept_invitation(mail_browser("uye").open(link(name, 1)), password=None)
        expect(account(name)["emailVerified"] and lexikon_roles(name) == ["access"],
               "invite: a user with a password only verifies the address and keeps the password")
    elif step == "disabled":
        expect(not account("disabled@example.com")["enabled"] and not has_access("disabled@example.com")
               and not mails("disabled@example.com"), "invite: a disabled user stays disabled, without access or mail")
    elif step == "no-mail":
        link("no-mail@example.com", 1)
        expect(has_access("no-mail@example.com"), "invite: repeated after a mail failure, it completes")


def uye_login():
    create_user("uye", "person@example.com")
    browser = Browser().authorize("uye", "account-console", f"{PUBLIC}/realms/uye/account/")
    expect(browser.password("person@example.com", PASSWORD).code, "uye: email and password log in, TOTP is optional")
    expect("webauth" in Browser().authorize("uye", "account-console", f"{PUBLIC}/realms/uye/account/").forms,
           "uye: login page offers passkeys")
    for value, reason in (("short-pass", "short"), ("person@example.com", "equal to the email")):
        user = config.user_id("uye", "person@example.com")
        try:
            config("PUT", f"uye/users/{user}/reset-password", {"type": "password", "value": value, "temporary": False})
        except AssertionError as error:
            expect(": 400 " in str(error), f"uye: a password {reason} is refused")
        else:
            raise AssertionError(f"password {reason} was accepted")


def lexikon_client():
    """What uye-gate and the Lexikon backend rely on. The gate's own tests cover its login and logout."""
    def login():
        return Browser().authorize("uye", "lexikon", LEXIKON_REDIRECT)

    def tokens(browser):
        status, answer = browser.redeem("uye", "lexikon", os.environ["LEXIKON_CLIENT_SECRET"])
        expect(status == 200, "lexikon: the gate redeems the code at the internal URL")
        return claims(answer["access_token"]), claims(answer["id_token"])

    create_user("uye", "reader@example.com")
    # A role elsewhere must not leak into the token: fullScopeAllowed is off.
    config("POST", "uye/roles", {"name": "unrelated-role"})
    config("POST", f"uye/users/{config.user_id('uye', 'reader@example.com')}/role-mappings/realm",
           [config("GET", "uye/roles/unrelated-role")])
    access, identity = tokens(login().password("reader@example.com", PASSWORD))
    expect(access["iss"] == identity["iss"] == f"{PUBLIC}/realms/uye", "lexikon: both tokens have the public issuer")
    expect(access["aud"] == "lexikon-api" and identity["aud"] == "lexikon",
           "lexikon: only the access token has the audience of the backend")
    expect(access["sub"] and access["email"] == "reader@example.com" and access["email_verified"] is True,
           "lexikon: the access token has sub, email and email_verified")
    expect("roles" not in access and "unrelated-role" not in json.dumps(access),
           "lexikon: no roles claim before access is granted, no other roles")
    expect(identity["nonce"] == "n" and identity["sid"], "lexikon: the ID token has the nonce and the session ID")

    assign_client_role("uye", "reader@example.com", "lexikon", "access")
    access, _ = tokens(login().password("reader@example.com", PASSWORD))
    expect(access["roles"] == ["access"], "lexikon: a granted role arrives as roles=['access']")

    browser = Browser().authorize("uye", "lexikon", LEXIKON_REDIRECT, code_challenge=None, code_challenge_method=None)
    expect("kc-form-login" not in browser.forms and "error=invalid_request" in browser.url, "lexikon: login without PKCE is refused")
    for redirect in ("https://lexikon.uye.rocks/", LEXIKON_REDIRECT + "/x", LEXIKON_REDIRECT.replace("https", "http")):
        browser = Browser().authorize("uye", "lexikon", redirect)
        expect(browser.status == 400 and not browser.forms, f"lexikon: redirect to {redirect} is refused")
    status, answer = token_request("uye", {"grant_type": "client_credentials", "client_id": "lexikon",
                                           "client_secret": os.environ["LEXIKON_CLIENT_SECRET"]})
    expect(status in (400, 401) and "access_token" not in answer, "lexikon: the client gets no token without a user")


def human_admin():
    name = os.environ["UYE_ADMIN_USERNAME"]
    for realm in ("master", INTERNAL_REALM):
        user = config("GET", f"{realm}/users/{config.user_id(realm, name)}")
        expect({"UPDATE_PASSWORD", "CONFIGURE_TOTP"} <= set(user["requiredActions"]),
               f"{realm}: human admin must change the password and set up MFA")
        expect(user["emailVerified"], f"{realm}: the address of the human admin counts as verified")
        roles = json.dumps(config("GET", f"{realm}/users/{user['id']}/groups"))
        expect("platform-admins" in roles or "grafana-admins" in roles, f"{realm}: human admin is in the admin group")
    # First login in the admin console, end to end.
    browser = Browser().authorize("master", "security-admin-console", f"{PUBLIC}/admin/master/console/")
    browser.password(name, os.environ["UYE_ADMIN_TEMP_PASSWORD"])
    done = finish_setup(browser)
    expect(browser.code and {"password", "totp", "codes"} <= set(done),
           f"master: first admin login required {', '.join(sorted(done))}")
    # Mail is not needed for any of this, so a broken relay cannot lock the administrator out.
    browser = grafana_login().password(name, os.environ["UYE_ADMIN_TEMP_PASSWORD"])
    done = finish_setup(browser)
    expect(browser.code and set(done) == {"password", "totp", "codes"} and not mails(os.environ["UYE_ADMIN_EMAIL"]),
           f"{INTERNAL_REALM}: first admin login completes without any mail and without asking for a name")


def seed_release():
    """State created on the previous release, checked again after the upgrade."""
    create_user(INTERNAL_REALM, "upgrade-user", firstName="Test", lastName="User")
    assign_client_role(INTERNAL_REALM, "upgrade-user", "grafana", "editor")
    create_user("uye", "named@example.com", firstName="Test", lastName="User")
    create_user("uye", "unnamed@example.com")
    browser = grafana_login().password("upgrade-user", PASSWORD)
    app = finish_setup(browser)["totp"]
    expect(browser.code, "login works on the previous release")
    with open(sys.argv[2], "w", encoding="utf-8") as stream:
        json.dump({"key": app.key, "last": app.last}, stream)


def check_release():
    with open(sys.argv[2], encoding="utf-8") as stream:
        app = Totp(**json.load(stream))
    browser = grafana_login().password("upgrade-user", PASSWORD)
    browser.submit("kc-otp-login-form", otp=app.code())
    expect(browser.code, "the same password and TOTP work after the upgrade")
    check_grafana_tokens(browser, ["editor"])
    with open(sys.argv[2], "w", encoding="utf-8") as stream:
        json.dump({"key": app.key, "last": app.last}, stream)


def upgraded_profile():
    """Accounts of the previous release, with and without a name, once the names left the profile."""
    for name in ("named@example.com", "unnamed@example.com"):
        expect(account_login("uye").password(name, PASSWORD).code, f"uye: {name} logs in and is not asked for a name")
        user = config("GET", f"uye/users/{config.user_id('uye', name)}")
        config("PUT", f"uye/users/{user['id']}", user)
        expect(account_login("uye").password(name, PASSWORD).code, f"uye: {name} can still be edited")


if __name__ == "__main__":
    name = sys.argv[1].replace("-", "_")
    if not re.fullmatch(r"[a-z_]+", name) or name not in globals():
        sys.exit(f"unknown check: {sys.argv[1]}")
    try:
        globals()[name]()
    except AssertionError as error:
        sys.exit(f"  FAILED {sys.argv[1]}: {error}")
