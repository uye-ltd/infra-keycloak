#!/usr/bin/env python3
"""Behaviour checks against a running stack. Usage: checks.py <check>... (see the bottom)."""
import json
import os
import re
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from keycloak_client import INTERNAL, PUBLIC, Admin, Browser, Passkey, Totp, claims, http_request, mails, token_request

REDIRECT = "https://grafana.uye.rocks/login/generic_oauth"
INTERNAL_REALM = "uye-internal"
PASSWORD = "correct-horse-battery"
GRAFANA_SECRET = os.environ["GRAFANA_CLIENT_SECRET"]
LEXIKON_REDIRECT = "https://lexikon.uye.rocks/auth/callback"
SITES = {"lexikon": LEXIKON_REDIRECT, "uyepress": "https://press.uye.rocks/auth/callback",
         "uyeradio": "https://radio.uye.rocks/auth/callback", "uyecast": "https://cast.uye.rocks/auth/callback",
         "uyecat": "https://cat.uye.rocks/auth/callback"}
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
    clients = {name: config("GET", f"uye/clients?clientId={name}")[0] for name in SITES}
    expect({name: client["attributes"].get("login_theme") for name, client in clients.items()}
           == {name: None if name in ("uyecast", "uyecat") else forms or name for name in SITES},
           "uye: Lexikon, uyepress and uyeradio have their own login themes, uyecast and uyecat that of the realm")
    expect({name: "uyeradio" in client["defaultClientScopes"] + client["optionalClientScopes"] for name, client in clients.items()}
           == {"lexikon": False, "uyepress": False, "uyeradio": True, "uyecast": False, "uyecat": False}, "uye: the scope of the name belongs to uyeradio alone")
    scopes = {kind: {scope["name"] for scope in config("GET", f"uye/{path}")} for kind, path in (
        ("all", "client-scopes"), ("default", "default-default-client-scopes"), ("optional", "default-optional-client-scopes"))}
    expect({"basic", "acr", "email", "profile", "roles", "uyeradio"} <= scopes["all"]
           and "uyeradio" not in scopes["default"] | scopes["optional"],
           "uye: the scopes of Keycloak are there, and a new client does not get the one of uyeradio")
    attributes = {realm: {a["name"]: a for a in config("GET", f"{realm}/users/profile")["attributes"]}
                  for realm in ("uye", INTERNAL_REALM)}
    expect(set(attributes["uye"]) == {"username", "email", "uyeradio_username"},
           "uye: the profile has no names except the one of uyeradio")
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
    assign_client_role("uye", "manual@example.com", "uyepress", "admin")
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
    expect('"access"' in names("uye", "manual@example.com") and '"admin"' in names("uye", "manual@example.com"),
           "manually granted access to Lexikon and uyepress survives")
    expect(config.client_uuid("uye", "manual-client"), "manually created client survives")
    expect([g for g in config("GET", "uye/groups") if g["name"] == "manual-group"], "manually created group survives")


def drift():
    """Weaken declared settings by hand; the next apply must put them back."""
    config("PUT", "uye", {"registrationAllowed": True, "editUsernameAllowed": True, "accessTokenLifespan": 999,
                          "emailTheme": "keycloak", "browserFlow": "browser"})
    config("PUT", INTERNAL_REALM, {"browserFlow": "browser", "resetCredentialsFlow": "reset credentials",
                                   "verifyEmail": False})
    config("PUT", "uye", {"smtpServer": {"host": "evil.example", "from": "x@evil.example"}})
    client = config("GET", f"{INTERNAL_REALM}/clients?clientId=grafana")[0]
    client["redirectUris"] = ["https://evil.example/*"]
    config("PUT", f"{INTERNAL_REALM}/clients/{client['id']}", client)
    client = config("GET", "uye/clients?clientId=lexikon")[0]
    client["attributes"].update({"backchannel.logout.url": "https://evil.example/", "login_theme": "base"})
    config("PUT", f"uye/clients/{client['id']}", {**client, "fullScopeAllowed": True})
    client = config("GET", "uye/clients?clientId=uyepress")[0]
    client["attributes"]["minimum.acr.value"] = "1"
    config("PUT", f"uye/clients/{client['id']}", client)
    flow = config("GET", "uye/authentication/flows/browser-levels/executions")
    refusal = next(e for e in flow if e.get("providerId") == "deny-access-authenticator")
    config("PUT", "uye/authentication/flows/browser-levels/executions", {**refusal, "requirement": "DISABLED"})
    flow = config("GET", f"{INTERNAL_REALM}/authentication/flows/browser-mfa/executions")
    otp = next(e for e in flow if e.get("providerId") == "auth-otp-form" and e["requirement"] == "REQUIRED")
    config("PUT", f"{INTERNAL_REALM}/authentication/flows/browser-mfa/executions", {**otp, "requirement": "DISABLED"})
    profile = config("GET", "uye/users/profile")
    del next(a for a in profile["attributes"] if a["name"] == "uyeradio_username")["selector"]
    config("PUT", "uye/users/profile", profile)
    print("  user profile, registration, token lifetime, login and reset flows, themes, mail server, clients, MFA step and level 2 changed by hand")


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


def forgive(user, realm=INTERNAL_REALM):
    """Failures in quick succession lock an account for a minute; clear that between checks."""
    config("DELETE", f"{realm}/attack-detection/brute-force/users/{user}")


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


def reset_page(realm):
    """Open "Forgot password?" from the login page."""
    browser = account_login(realm)
    return browser.open(browser.forms["kc-form-login"]["action"].replace("/authenticate", "/reset-credentials"))


def proceed(browser):
    """Press "Click here to proceed", which Keycloak shows for a link opened in another browser."""
    onwards = re.search(r'href="([^"]+action-token[^"]+)"', browser.text)
    return browser.open(onwards.group(1).replace("&amp;", "&")) if onwards and not browser.code else browser


def request_reset(realm, username, **fields):
    return reset_page(realm).submit("kc-reset-password-form", username=username, **fields)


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


def mail_of(name, site):
    """Whose words and looks the newest mail to an address has, in all its parts."""
    link(name, 1)
    mail = mails(name)[0]
    lexikon, uye = "#5b3df5" in mail["HTML"], "&gt;UYE." in mail["HTML"]
    return (site in mail["Subject"] and site in mail["Text"] and "<title>" + site + "</title>" in mail["HTML"]
            and (lexikon, uye) == (site == "Lexikon", site == "UYE") and "${" not in mail["HTML"] + mail["Text"])


def mail_themes():
    """The site that the user logs in to decides how the mail looks."""
    reset_link = lambda page: page.forms["kc-form-login"]["action"].replace("/authenticate", "/reset-credentials")
    for client, site in (("lexikon", "Lexikon"), ("uyepress", "UYE")):
        name = f"mail-{client}@example.com"
        create_user("uye", name)
        browser = site_login(client)
        browser.open(reset_link(browser)).submit("kc-reset-password-form", username=name)
        expect(mail_of(name, site), f"uye: a reset from {client} sends a mail of {site}")
    create_user("uye", "mail-account@example.com")
    request_reset("uye", "mail-account@example.com")
    expect(mail_of("mail-account@example.com", "UYE"), "uye: a reset from the account pages sends a mail of UYE")
    create_user("uye", "mail-confirm@example.com", emailVerified=False)
    site_login("lexikon").password("mail-confirm@example.com", PASSWORD)
    expect(mail_of("mail-confirm@example.com", "Lexikon"), "uye: a login to lexikon confirms the address with a mail of Lexikon")


def verify_email():
    name = "unverified@example.com"
    create_user("uye", name, emailVerified=False)
    browser = account_login("uye").password(name, PASSWORD)
    expect(browser.code is None, "uye: an unverified address stops the login")
    again = re.search(r'(?:href|action)="([^"]+execution=VERIFY_EMAIL[^"]*)"', browser.text).group(1)
    browser.open(again.replace("&amp;", "&"))
    wait = re.search(r"wait (\d+) seconds", browser.text)
    expect(wait and int(wait.group(1)) > 60, "uye: the mail for an address is not repeated within two minutes")
    proceed(browser.open(link(name, 1)))
    expect(config("GET", f"uye/users/{config.user_id('uye', name)}")["emailVerified"], "uye: the link verifies the address")
    expect(account_login("uye").password(name, PASSWORD).code, "uye: then the login completes")


def has_access(name):
    roles = config("GET", f"uye/users/{config.user_id('uye', name)}/role-mappings").get("clientMappings", {})
    return [role["name"] for role in roles.get("lexikon", {}).get("mappings", [])] == ["access"]


def accept_invitation(browser, password=PASSWORD):
    """From the opened link through "Click here to proceed" and the forms to the last page."""
    proceed(browser)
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
    create_user("uye", "disabled@example.com", enabled=False)
    create_user("uye", "member@example.com")
    link_google("member@example.com")
    create_user("uye", "google-only@example.com", credentials=[])
    link_google("google-only@example.com")
    # Somebody else came first with this address and gave the account everything they could.
    credential = lambda kind, secret, **data: {"type": kind, "secretData": json.dumps(secret), "credentialData": json.dumps(data)}
    user = create_user("uye", "squatter@example.com", emailVerified=False, credentials=[
        {"type": "password", "value": "password-of-a-squatter", "temporary": False},
        credential("otp", {"value": "x"}, subType="totp", digits=6, period=30, algorithm="HmacSHA1"),
        credential("webauthn-passwordless", {}, credentialId="x")])
    link_google("squatter@example.com")
    found = {c["type"] for c in config("GET", f"uye/users/{user}/credentials")}
    expect(found == {"password", "otp", "webauthn-passwordless"} and identities("squatter@example.com"),
           "invite: a stranger prepared an account with a password, TOTP, a passkey and Google")


def link_google(name):
    config("POST", f"uye/users/{config.user_id('uye', name)}/federated-identity/google",
           {"identityProvider": "google", "userId": f"google-{name}", "userName": name})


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
        expect(mail_of(new, "Lexikon"), "invite: the invitation is a mail of Lexikon")
    elif step == "again":
        url = link(new, 2)
        older = re.search(r"https://\S+/action-token\?\S+", mails(new)[1]["Text"]).group(0)
        browser = mail_browser("uye").open(older)
        expect("action-token" not in browser.text and not account(new)["emailVerified"],
               "invite: a repeated invitation replaces the first, whose link does nothing")
        browser = mail_browser("uye").open(url)
        accept_invitation(browser)
        expect(account(new)["emailVerified"], "invite: opening the link verified the address, nobody asked for a name")
        expect(lexikon_roles(new) == ["access"], "invite: then the login to Lexikon works with the role")
        browser = mail_browser("uye").open(url)
        expect("kc-passwd-update-form" not in browser.forms and "action-token" not in browser.text, "invite: the link works once")
    elif step == "finished":
        expect(len(mails(new)) == 2 and lexikon_roles(new) == ["access"], "invite: no third mail, the password still works")
    elif step == "squatter":
        name, stolen = "squatter@example.com", "password-of-a-squatter"
        user = account(name)
        expect(not user["emailVerified"] and has_access(name) and not identities(name)
               and not config("GET", f"uye/users/{user['id']}/credentials"),
               "invite: nothing of an account with an unverified address survives")
        waiting = account_login("uye").password(name, stolen)
        accept_invitation(mail_browser("uye").open(link(name, 1)))
        expect(account(name)["emailVerified"] and lexikon_roles(name) == ["access"], "invite: the invited person gets in")
        expect(account_login("uye").password(name, stolen).code is None and waiting.open(waiting.url).code is None,
               "invite: the password of the stranger does not work")
    elif step in ("member", "google-only"):
        name = f"{step}@example.com"
        expect(has_access(name) and identities(name) and not mails(name), f"invite: {step} keeps the logins and gets no mail")
        if step == "member":
            expect(lexikon_roles(name) == ["access"], "invite: a member keeps the password")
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


def settled(name):
    """The account still has this username and this verified address."""
    user = config.user_id("uye", name) and config("GET", f"uye/users/{config.user_id('uye', name)}")
    return bool(user) and user.get("email") == name and user["emailVerified"]


def own_address():
    """`invite` deletes an account whose address is not verified, because nobody has ever logged in to it. So whoever
    has logged in must have no way back into that state. google_closed() has the ways through Google."""
    name, other = "settled@example.com", "elsewhere@example.com"
    create_user("uye", name)
    token = account_login("uye").password(name, PASSWORD).redeem("uye", "account-console", "")[1]["access_token"]

    def account(method, query="", body=None):
        return http_request(method, f"{PUBLIC}/realms/uye/account/{query}", {
            "Authorization": "Bearer " + token, "Accept": "application/json", "Content-Type": "application/json"},
            None if body is None else json.dumps(body))
    profile = json.loads(account("GET", "?userProfileMetadata=true")[2])
    fields = {a["name"]: a["readOnly"] for a in profile.pop("userProfileMetadata")["attributes"]}
    expect(fields["username"] and fields["email"], "own address: the account pages show it as read-only")
    expect(account("POST", body=profile)[0] == 204, "own address: the account API accepts an unchanged profile")
    for change in ({"email": other}, {"username": other}, {"email": other, "username": other}, {"email": ""},
                   {"emailVerified": False}, {"attributes": {"email": [other], "emailVerified": ["false"]}}):
        status = account("POST", body={**profile, **change})[0]
        if status not in (204, 400) or not settled(name):
            raise AssertionError(f"own address: changed by POST {change}, status {status}")
    print("  ok: own address: the account API does not change it or its state")
    # Every action the realm knows, so one that a newer Keycloak adds or switches on is tried too.
    actions = [action["alias"] for action in config("GET", "uye/authentication/required-actions")]
    for action in actions:
        browser = account_login("uye", kc_action=action).password(name, PASSWORD)
        for form in list(browser.forms)[:1]:
            browser.submit(form, email=other, username=other, emailVerified="false")
        if not settled(name) or mails(other):
            raise AssertionError(f"own address: changed by kc_action={action}, or a mail went to the new one")
    expect({"UPDATE_PROFILE", "UPDATE_EMAIL"} <= set(actions), "own address: no action on the login pages changes it either")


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


# --- levels ----------------------------------------------------------------------------------

NO_FACTOR = "This site needs a passkey or an authenticator app."


def site_login(client, browser=None, **extra):
    """The login of uye-gate; for uyepress and uyecast it asks for level 2."""
    level = {"acr_values": "2"} if client in ("uyepress", "uyecast") else {}
    return (browser or Browser()).authorize("uye", client, SITES[client], **{**level, **extra})


def redeem(browser, client):
    status, answer = browser.redeem("uye", client, os.environ[client.upper() + "_CLIENT_SECRET"])
    if status != 200:
        raise AssertionError(f"{client}: the code was not redeemed: {answer}")
    return answer


def refresh(client, answer):
    return token_request("uye", {"grant_type": "refresh_token", "refresh_token": answer["refresh_token"],
                                 "client_id": client, "client_secret": os.environ[client.upper() + "_CLIENT_SECRET"]})


def level(browser, client, answer=None):
    """The level that the gate reads in the ID token and the backend in the access token."""
    answer = answer or redeem(browser, client)
    access, identity = (claims(answer[kind])["acr"] for kind in ("access_token", "id_token"))
    if access != identity:
        raise AssertionError(f"{client}: acr is {access} in the access token and {identity} in the ID token")
    return access


def refused(browser):
    return browser.code is None and browser.status == 401 and NO_FACTOR in browser.text and not browser.forms


def user_with(name, *factors):
    """A user with a password and with TOTP, a passkey or both; returns the ID and the factors."""
    key, found = os.urandom(10).hex(), {}
    credentials = [{"type": "password", "value": PASSWORD, "temporary": False}]
    if "totp" in factors:
        found["totp"] = Totp(key)
        credentials.append({"type": "otp", "secretData": json.dumps({"value": key}), "credentialData": json.dumps(
            {"subType": "totp", "digits": 6, "period": 30, "algorithm": "HmacSHA1"})})
    user = create_user("uye", name, credentials=credentials)
    if "passkey" in factors:
        browser = account_login("uye", kc_action="webauthn-register-passwordless").password(name, PASSWORD)
        found["passkey"] = Passkey()
        if not found["passkey"].register(browser).code:
            raise AssertionError(f"no passkey for {name}: {browser.shown()}")
    return user, found


def optional_clients_off():
    """As on a server that has no secret for uyepress, uyeradio, uyecast and uyecat yet."""
    for name in ("uyepress", "uyeradio", "uyecast", "uyecat"):
        client = config("GET", f"uye/clients?clientId={name}")[0]
        browser = site_login(name)
        expect(not client["enabled"] and browser.status == 400 and not browser.forms,
               f"{name}: without the secret the client exists, but nobody can log in")


def uyepress_client():
    """What uye-gate and the backend of uyepress rely on."""
    name = "press-admin@example.com"
    user, factors = user_with(name, "passkey")
    login = lambda: redeem(factors["passkey"].authenticate(site_login("uyepress")), "uyepress")
    answer = login()
    access, identity = claims(answer["access_token"]), claims(answer["id_token"])
    expect((access["iss"], access["aud"], access["azp"], access["acr"])
           == (f"{PUBLIC}/realms/uye", "uyepress-api", "uyepress", "2"), "uyepress: issuer, audience, client and level")
    expect(identity["aud"] == "uyepress" and identity["sid"] == access["sid"] and identity["nonce"] == "n",
           "uyepress: the ID token has the client, the nonce and the session ID")
    expect("roles" not in access, "uyepress: without the role there is no claim roles, also at level 2")
    assign_client_role("uye", name, "lexikon", "access")
    expect("roles" not in claims(login()["access_token"]), "uyepress: a role in Lexikon does not count")
    assign_client_role("uye", name, "uyepress", "admin")
    answer = login()
    expect(claims(answer["access_token"])["roles"] == ["admin"], "uyepress: the granted role arrives as roles=['admin']")
    client = config.client_uuid("uye", "uyepress")
    config("DELETE", f"uye/users/{user}/role-mappings/clients/{client}", [config("GET", f"uye/clients/{client}/roles/admin")])
    status, answer = refresh("uyepress", answer)
    expect(status == 200 and "roles" not in claims(answer["access_token"]), "uyepress: a revoked role is gone after the next refresh")

    browser = site_login("uyepress", code_challenge=None, code_challenge_method=None)
    expect("kc-form-login" not in browser.forms and "error=invalid_request" in browser.url, "uyepress: login without PKCE is refused")
    for redirect in ("https://press.uye.rocks/", SITES["uyepress"] + "/x", SITES["uyepress"].replace("https", "http"), LEXIKON_REDIRECT):
        browser = Browser().authorize("uye", "uyepress", redirect)
        expect(browser.status == 400 and not browser.forms, f"uyepress: redirect to {redirect} is refused")
    for grant in ({"grant_type": "client_credentials"}, {"grant_type": "password", "username": name, "password": PASSWORD}):
        status, answer = token_request("uye", {**grant, "client_id": "uyepress", "client_secret": os.environ["UYEPRESS_CLIENT_SECRET"]})
        expect(status in (400, 401) and "access_token" not in answer, f"uyepress: no token for {grant['grant_type']}")


RADIO_NAME = "uyeradio_username"
TAKEN, PERMANENT = "This name is taken.", "A name cannot be changed."
RULES = "Use 2 to 32 letters, digits, _ or -"


def asks_for_name(browser):
    """Any page with a field for the name in uyeradio."""
    return f'name="{RADIO_NAME}"' in browser.text


def choose_name(browser, name):
    return browser.submit("kc-update-profile-form", **{RADIO_NAME: name})


def uyeradio_client():
    """What uye-gate and the backend of uyeradio rely on, and who sees the name."""
    first, second = "radio-one@example.com", "radio-two@example.com"
    users = {name: create_user("uye", name) for name in (first, second)}
    for client in ("lexikon", "uyepress"):
        browser = site_login(client).password(first, PASSWORD)
        expect(browser.code if client == "lexikon" else refused(browser), f"uyeradio: {client} does not ask an account without a name")
    browser = site_login("lexikon").password(first, PASSWORD)
    site_login("uyeradio", browser)
    expect(browser.code is None and "kc-update-profile-form" in browser.forms and asks_for_name(browser)
           and 'name="email"' not in browser.text, "uyeradio: an open session without a name is asked for it, and for nothing else")
    site_login("uyeradio", browser)
    expect(browser.code is None and asks_for_name(browser), "uyeradio: coming back is no way around it")
    for name in ("a", "a" * 33, "_abc", "-abc", "a b", "a.b", "имя", "a@example.com", "<b>x</b>"):
        choose_name(browser, name)
        expect(browser.code is None and RULES in browser.text, f"uyeradio: the name {name} is refused")
    choose_name(browser, "")
    expect(browser.code is None and asks_for_name(browser), "uyeradio: the name cannot be left out")
    expect(choose_name(browser, "Radio_One-1").code, "uyeradio: a free name completes the login")

    answer = redeem(browser, "uyeradio")
    access, identity = claims(answer["access_token"]), claims(answer["id_token"])
    expect((access["iss"], access["aud"], access["azp"], access["sub"], access[RADIO_NAME])
           == (f"{PUBLIC}/realms/uye", "uyeradio-api", "uyeradio", users[first], "Radio_One-1"),
           "uyeradio: issuer, audience, client, subject and name in the access token")
    expect(identity["aud"] == "uyeradio" and identity["sid"] == access["sid"] and RADIO_NAME not in identity
           and "roles" not in access, "uyeradio: the ID token has no name, and there are no roles")
    expect(level(browser, "uyeradio", answer) == "1", "uyeradio: a password alone is enough")
    status, answer = refresh("uyeradio", answer)
    expect(status == 200 and claims(answer["access_token"])[RADIO_NAME] == "Radio_One-1", "uyeradio: a renewed token keeps the name")
    expect(RADIO_NAME not in claims(redeem(site_login("lexikon", browser), "lexikon")["access_token"]),
           "uyeradio: the token of Lexikon has no name")
    expect(site_login("uyeradio", browser).code and site_login("uyeradio").password(first, PASSWORD).code,
           "uyeradio: the next logins do not ask again")

    browser = site_login("uyeradio").password(second, PASSWORD)
    for name in ("Radio_One-1", "radio_one-1", "RADIO_ONE-1"):
        choose_name(browser, name)
        expect(browser.code is None and TAKEN in browser.text, f"uyeradio: {name} is taken")
    expect(choose_name(browser, "radio-two").code, "uyeradio: another name is accepted")

    # Keycloak offers this page to everybody who adds kc_action to the address.
    again = lambda: site_login("uyeradio", kc_action="UPDATE_PROFILE").password(first, PASSWORD)
    browser = again()
    expect(asks_for_name(browser) and choose_name(browser, "Radio_One-1").code, "uyeradio: the own name can be saved again")
    for name in ("Radio_One-2", "radio_one-1"):
        browser = choose_name(again(), name)
        expect(browser.code is None and PERMANENT in browser.text, f"uyeradio: a name cannot be changed to {name}")

    # The other clients and the account pages neither show the name nor lose it.
    browser = site_login("lexikon", kc_action="UPDATE_PROFILE").password(first, PASSWORD)
    expect(not asks_for_name(browser) and "Radio_One-1" not in browser.text, "uyeradio: the profile page of Lexikon does not have the name")
    expect(browser.submit("kc-update-profile-form").code, "uyeradio: and can be sent")
    browser = account_login("uye").password(first, PASSWORD)
    status, answer = token_request("uye", {"grant_type": "authorization_code", "code": browser.code, "client_id": "account-console",
                                           "redirect_uri": browser.redirect_uri, "code_verifier": browser.verifier}, PUBLIC)
    headers = {"Authorization": "Bearer " + answer["access_token"], "Accept": "application/json", "Content-Type": "application/json"}
    status, _, text = http_request("GET", f"{PUBLIC}/realms/uye/account/?userProfileMetadata=true", headers)
    expect(status == 200 and first in text and RADIO_NAME not in text, "uyeradio: the account pages do not have the name")
    body = {**json.loads(text), "attributes": {RADIO_NAME: ["Stolen"]}}
    status, _, _ = http_request("POST", f"{PUBLIC}/realms/uye/account/", headers, json.dumps(body))
    status_2, _, _ = http_request("POST", f"{PUBLIC}/realms/uye/account/", headers, json.dumps({**body, "attributes": {}}))
    expect(attribute(first)[RADIO_NAME] == ["Radio_One-1"], f"uyeradio: nor can they change or remove it ({status}, {status_2})")

    # An administrator can, for example after two people took one name in the same moment.
    user = config("GET", f"uye/users/{users[second]}")
    config("PUT", f"uye/users/{users[second]}", {**user, "attributes": {RADIO_NAME: ["RADIO_one-1"]}}, expect=(400, 409))
    config("PUT", f"uye/users/{users[second]}", {**user, "attributes": {}})
    browser = site_login("uyeradio").password(second, PASSWORD)
    expect(asks_for_name(browser) and choose_name(browser, "Radio-2").code,
           "uyeradio: an administrator cannot set a taken name; after the name is removed, the next login asks for one")

    browser = site_login("uyeradio", code_challenge=None, code_challenge_method=None)
    expect("kc-form-login" not in browser.forms and "error=invalid_request" in browser.url, "uyeradio: login without PKCE is refused")
    for redirect in ("https://radio.uye.rocks/", SITES["uyeradio"] + "/x", SITES["uyeradio"].replace("https", "http"), LEXIKON_REDIRECT):
        browser = Browser().authorize("uye", "uyeradio", redirect)
        expect(browser.status == 400 and not browser.forms, f"uyeradio: redirect to {redirect} is refused")
    for grant in ({"grant_type": "client_credentials"}, {"grant_type": "password", "username": first, "password": PASSWORD}):
        status, answer = token_request("uye", {**grant, "client_id": "uyeradio", "client_secret": os.environ["UYERADIO_CLIENT_SECRET"]})
        expect(status in (400, 401) and "access_token" not in answer, f"uyeradio: no token for {grant['grant_type']}")


def uyecast_client():
    """What uye-gate and the backend of uyecast rely on."""
    name = "cast-editor@example.com"
    user, factors = user_with(name, "passkey")
    login = lambda: redeem(factors["passkey"].authenticate(site_login("uyecast")), "uyecast")
    answer = login()
    access, identity = claims(answer["access_token"]), claims(answer["id_token"])
    expect((access["iss"], access["aud"], access["azp"], access["acr"], access["preferred_username"])
           == (f"{PUBLIC}/realms/uye", "uyecast-api", "uyecast", "2", name),
           "uyecast: issuer, audience, client, level and username in the access token")
    expect(identity["aud"] == "uyecast" and identity["sid"] == access["sid"] and identity["nonce"] == "n",
           "uyecast: the ID token has the client, the nonce and the session ID")
    assign_client_role("uye", name, "uyepress", "admin")
    expect("roles" not in claims(login()["access_token"]), "uyecast: without its role there is no claim roles")
    assign_client_role("uye", name, "uyecast", "editor")
    answer = login()
    expect(claims(answer["access_token"])["roles"] == ["editor"], "uyecast: the granted role arrives as roles=['editor']")
    client = config.client_uuid("uye", "uyecast")
    config("DELETE", f"uye/users/{user}/role-mappings/clients/{client}", [config("GET", f"uye/clients/{client}/roles/editor")])
    status, answer = refresh("uyecast", answer)
    expect(status == 200 and "roles" not in claims(answer["access_token"]), "uyecast: a revoked role is gone after the next refresh")

    weak = "cast-password@example.com"
    create_user("uye", weak)
    expect(refused(site_login("uyecast").password(weak, PASSWORD)), "uyecast: a password alone is refused")
    attributes = config("GET", "uye/clients?clientId=uyecast")[0]["attributes"]
    expect((attributes["post.logout.redirect.uris"], attributes["backchannel.logout.url"])
           == ("https://cast.uye.rocks/", "http://uye-gate:8000/internal/backchannel-logout"), "uyecast: logout addresses")
    browser = site_login("uyecast", code_challenge=None, code_challenge_method=None)
    expect("kc-form-login" not in browser.forms and "error=invalid_request" in browser.url, "uyecast: login without PKCE is refused")
    for redirect in ("https://cast.uye.rocks/", SITES["uyecast"] + "/x", SITES["uyecast"].replace("https", "http"), LEXIKON_REDIRECT):
        browser = Browser().authorize("uye", "uyecast", redirect)
        expect(browser.status == 400 and not browser.forms, f"uyecast: redirect to {redirect} is refused")
    for grant in ({"grant_type": "client_credentials"}, {"grant_type": "password", "username": name, "password": PASSWORD}):
        status, answer = token_request("uye", {**grant, "client_id": "uyecast", "client_secret": os.environ["UYECAST_CLIENT_SECRET"]})
        expect(status in (400, 401) and "access_token" not in answer, f"uyecast: no token for {grant['grant_type']}")


def uyecat_client():
    """What uye-gate and the backend of uyecat rely on."""
    name = "cat-editor@example.com"
    user = create_user("uye", name)
    login = lambda: redeem(site_login("uyecat").password(name, PASSWORD), "uyecat")
    answer = login()
    access, identity = claims(answer["access_token"]), claims(answer["id_token"])
    expect((access["iss"], access["aud"], access["azp"], access["preferred_username"])
           == (f"{PUBLIC}/realms/uye", "uyecat-api", "uyecat", name),
           "uyecat: a password alone logs in; issuer, audience, client and username in the access token")
    expect(identity["aud"] == "uyecat" and identity["sid"] == access["sid"] and identity["nonce"] == "n",
           "uyecat: the ID token has the client, the nonce and the session ID")
    assign_client_role("uye", name, "uyecast", "editor")
    expect("roles" not in claims(login()["access_token"]), "uyecat: without its own role there is no claim roles")
    assign_client_role("uye", name, "uyecat", "editor")
    answer = login()
    expect(claims(answer["access_token"])["roles"] == ["editor"], "uyecat: the granted role arrives as roles=['editor']")
    client = config.client_uuid("uye", "uyecat")
    user = config.user_id("uye", name)
    config("DELETE", f"uye/users/{user}/role-mappings/clients/{client}", [config("GET", f"uye/clients/{client}/roles/editor")])
    status, answer = refresh("uyecat", answer)
    expect(status == 200 and "roles" not in claims(answer["access_token"]), "uyecat: a revoked role is gone after the next refresh")

    attributes = config("GET", "uye/clients?clientId=uyecat")[0]["attributes"]
    expect((attributes["post.logout.redirect.uris"], attributes["backchannel.logout.url"], attributes.get("minimum.acr.value"))
           == ("https://cat.uye.rocks/", "http://uye-gate:8000/internal/backchannel-logout", None),
           "uyecat: logout addresses and no minimum level")
    browser = site_login("uyecat", code_challenge=None, code_challenge_method=None)
    expect("kc-form-login" not in browser.forms and "error=invalid_request" in browser.url, "uyecat: login without PKCE is refused")
    for redirect in ("https://cat.uye.rocks/", SITES["uyecat"] + "/x", SITES["uyecat"].replace("https", "http"), SITES["uyecast"]):
        browser = Browser().authorize("uye", "uyecat", redirect)
        expect(browser.status == 400 and not browser.forms, f"uyecat: redirect to {redirect} is refused")
    for grant in ({"grant_type": "client_credentials"}, {"grant_type": "password", "username": name, "password": PASSWORD}):
        status, answer = token_request("uye", {**grant, "client_id": "uyecat", "client_secret": os.environ["UYECAT_CLIENT_SECRET"]})
        expect(status in (400, 401) and "access_token" not in answer, f"uyecat: no token for {grant['grant_type']}")


def levels():
    """Lexikon asks for nothing, uyepress for level 2; both in one browser."""
    name = "only-password@example.com"
    user, _ = user_with(name)
    assign_client_role("uye", name, "uyepress", "admin")
    browser = site_login("lexikon").password(name, PASSWORD)
    answer = redeem(browser, "lexikon")
    expect(level(browser, "lexikon", answer) == "1", "levels: a password alone logs in to Lexikon and gives level 1")
    expect(refused(site_login("uyepress", browser)), "levels: without a second factor uyepress refuses that session and offers no setup")
    wish = lambda essential: json.dumps({"id_token": {"acr": {"essential": essential, "values": ["1"]}}})
    for asked in ({"acr_values": None}, {"acr_values": "0"}, {"acr_values": "1"}, {"acr_values": "9"}, {"kc_action": "CONFIGURE_TOTP"},
                  {"acr_values": None, "claims": wish(False)}, {"acr_values": None, "claims": wish(True)}):
        site_login("uyepress", browser, **asked)
        if browser.code or browser.forms or browser.status < 400:
            raise AssertionError(f"levels: {asked} led past level 2: {browser.shown()}")
    print("  ok: levels: the same whatever the URL asks for")
    forgive(user, "uye")
    expect(refused(site_login("uyepress").password(name, PASSWORD)), "levels: it also refuses a new login with the password alone")
    forgive(user, "uye")
    expect(site_login("lexikon", browser).code and refresh("lexikon", answer)[0] == 200, "levels: the refusal logs nobody out of Lexikon")

    name = "with-totp@example.com"
    user, factors = user_with(name, "totp")
    browser = site_login("lexikon").password(name, PASSWORD)
    browser.submit("kc-otp-login-form", otp=factors["totp"].code())
    before = redeem(browser, "lexikon")
    expect(level(browser, "lexikon", before) == "1", "levels: Lexikon asks for TOTP where it is set up, as before, and gets level 1")
    site_login("uyepress", browser)
    expect(browser.code is None and "kc-otp-login-form" in browser.forms, "levels: uyepress asks this session for the second factor only")
    browser.submit("kc-otp-login-form", otp="000000")
    expect(browser.code is None, "levels: a wrong code does not raise it")
    forgive(user, "uye")
    browser.submit("kc-otp-login-form", otp=factors["totp"].code())
    raised = redeem(browser, "uyepress")
    expect(level(browser, "uyepress", raised) == "2" and claims(raised["id_token"])["sid"] == claims(before["id_token"])["sid"],
           "levels: the right code raises the same session to level 2")
    status, again = refresh("lexikon", before)
    expect(status == 200 and level(browser, "lexikon", again) == "1" and level(site_login("lexikon", browser), "lexikon") == "1",
           "levels: Lexikon stays logged in and stays at level 1")
    for _ in range(2):
        status, raised = refresh("uyepress", raised)
        if status != 200 or level(browser, "uyepress", raised) != "2":
            raise AssertionError(f"levels: a refresh changed the level: {status}")
    print("  ok: levels: refreshed tokens keep level 2")
    site_login("uyepress", browser)
    expect(browser.code is None and "kc-otp-login-form" in browser.forms, "levels: the next login to uyepress asks again")

    # Logout anywhere ends the session for both sites; the gate's tests cover the back channel.
    status, _, _ = http_request("GET", f"{PUBLIC}/realms/uye/protocol/openid-connect/logout?" + urlencode(
        {"id_token_hint": raised["id_token"], "post_logout_redirect_uri": "https://press.uye.rocks/"}),
        {"Cookie": "; ".join(f"{k}={v}" for k, v in browser.cookies.items())})
    expect(status == 302 and refresh("uyepress", raised)[0] == refresh("lexikon", again)[0] == 400
           and "kc-form-login" in site_login("lexikon", browser).forms, "levels: a logout from uyepress ends both")

    name = "one-code@example.com"
    _, factors = user_with(name, "totp")
    browser = site_login("uyepress").password(name, PASSWORD)
    browser.submit("kc-otp-login-form", otp=factors["totp"].code())
    expect(level(browser, "uyepress") == "2", "levels: a new login with password and one code gives level 2")

    name = "with-passkey@example.com"
    user, factors = user_with(name, "passkey")
    passkey = factors["passkey"]
    expect(level(passkey.authenticate(site_login("uyepress")), "uyepress") == "2", "levels: a passkey alone gives level 2")
    browser = passkey.authenticate(site_login("lexikon"))
    expect(level(browser, "lexikon") == "1", "levels: with a passkey Lexikon still reads level 1, it asked for nothing more")
    for browser in (browser, Browser()):
        site_login("uyepress", browser)
        if "kc-form-login" in browser.forms:
            browser.password(name, PASSWORD)
        expect(browser.code is None and "webauth" in browser.forms, "levels: the password asks for the passkey")
        passkey.authenticate(browser, verified=False)
        expect(browser.code is None, "levels: a passkey without user verification is refused")
        forgive(user, "uye")
        site_login("uyepress", browser)
        if "kc-form-login" in browser.forms:
            browser.password(name, PASSWORD)
        expect(level(passkey.authenticate(browser), "uyepress") == "2", "levels: a verified passkey gives level 2")


def second_factor():
    """Whoever has only the password must not get a second factor of their own on an account that has one."""
    name = "stolen-password@example.com"
    user, factors = user_with(name, "passkey")
    actions = ["CONFIGURE_TOTP", "webauthn-register-passwordless"]
    credentials = lambda: {c["type"]: c["id"] for c in config("GET", f"uye/users/{user}/credentials")}
    actions.append("delete_credential:" + credentials()["webauthn-passwordless"])
    browser = account_login("uye").password(name, PASSWORD)
    token = browser.redeem("uye", "account-console", "")[1]["access_token"]
    for action in actions:
        for thief in (browser, Browser()):
            thief.authorize("uye", "account-console", f"{PUBLIC}/realms/uye/account/", kc_action=action)
            if "kc-form-login" in thief.forms:
                thief.password(name, PASSWORD)
            if thief.code or set(thief.forms) - {"webauth", "authn_select"}:
                raise AssertionError(f"second factor: {action} with a password alone: {thief.shown()}")
        print(f"  ok: second factor: the password alone cannot use {action.split(':')[0]}")
    status, _, _ = http_request("DELETE", f"{PUBLIC}/realms/uye/account/credentials/{credentials()['webauthn-passwordless']}",
                                {"Authorization": "Bearer " + token, "Accept": "application/json"})
    expect(status == 403 and set(credentials()) == {"password", "webauthn-passwordless"},
           "second factor: the account API does not remove the passkey either")
    browser = account_login("uye", kc_action="CONFIGURE_TOTP").password(name, PASSWORD)
    factors["passkey"].authenticate(browser)
    expect("kc-totp-settings-form" in browser.forms, "second factor: with the passkey the owner can add an app")

    # Recovery codes help with a new password and nothing else.
    name = "only-codes@example.com"
    user, _ = user_with(name)
    browser = account_login("uye", kc_action="CONFIGURE_RECOVERY_AUTHN_CODES").password(name, PASSWORD)
    expect("codes" in finish_setup(browser) and refused(site_login("uyepress").password(name, PASSWORD)),
           "second factor: recovery codes are none, uyepress refuses the account")

    # A reset that starts on the login page of uyepress, with the mail opened in the same browser.
    name = "press-reset@example.com"
    _, factors = user_with(name, "totp")
    browser = site_login("uyepress")
    browser.open(browser.forms["kc-form-login"]["action"].replace("/authenticate", "/reset-credentials"))
    browser.submit("kc-reset-password-form", username=name)
    browser.open(link(name, 1)).submit("kc-otp-login-form", otp=factors["totp"].code())
    change_password(browser, "another-horse-battery")
    expect(browser.code is None and "Account updated" in browser.text, "second factor: a reset from uyepress works and opens no session")
    browser = site_login("uyepress", browser).password(name, "another-horse-battery")
    expect(browser.code is None and "kc-otp-login-form" in browser.forms, "second factor: then the login asks for the code")


def google_levels():
    """Google counts as a password."""
    login = lambda client, name: google_login(name, browser=site_login(client))
    name = "google-alone@example.com"
    user, _ = user_with(name)
    link_google(name)
    expect(refused(login("uyepress", name)), "levels: Google alone does not log in to uyepress")
    forgive(user, "uye")
    browser = login("lexikon", name)
    expect(level(browser, "lexikon") == "1" and refused(site_login("uyepress", browser)),
           "levels: Google alone gives Lexikon level 1, and uyepress refuses that session")

    name = "google-totp@example.com"
    _, factors = user_with(name, "totp")
    link_google(name)
    browser = login("uyepress", name)
    expect(browser.code is None and "kc-otp-login-form" in browser.forms, "levels: Google then asks for TOTP")
    browser.submit("kc-otp-login-form", otp=factors["totp"].code())
    expect(level(browser, "uyepress") == "2", "levels: Google and one code give level 2")

    name = "google-passkey@example.com"
    _, factors = user_with(name, "passkey")
    link_google(name)
    expect(level(login("lexikon", name), "lexikon") == "1", "levels: with a passkey, Google alone still opens Lexikon")
    browser = login("uyepress", name)
    expect(browser.code is None and "webauth" in browser.forms, "levels: and uyepress asks for the passkey")
    expect(level(factors["passkey"].authenticate(browser), "uyepress") == "2", "levels: Google and the passkey give level 2")


# --- Turnstile, registration and Google ------------------------------------------------------

CLOUDFLARE = "https://challenges.cloudflare.com"


def turnstile(page, **answer):
    """What the box on the page sends. tests/outside.py answers siteverify with the content of the token."""
    return {"cf-turnstile-response": json.dumps(
        {"success": True, "hostname": urlsplit(PUBLIC).hostname, "action": page, **answer})}


def refused_tokens(page):
    other = "reset" if page == "register" else "register"
    return {"no token": {}, "an empty token": {"cf-turnstile-response": ""},
            "an unknown token": {"cf-turnstile-response": "forged"},
            "a token too long": turnstile(page, padding="x" * 2048),
            "a used token": turnstile(page, success=False, **{"error-codes": ["timeout-or-duplicate"]}),
            "another hostname": turnstile(page, hostname="evil.example"),
            "another page": turnstile(page, action=other),
            "no hostname and action, as with Cloudflare's test keys": turnstile(page, hostname=None, action=None),
            "a failure at Cloudflare": turnstile(page, status=500)}


def words(browser):
    """A page without the addresses, tags and codes that differ between two requests."""
    text = re.sub(r"[\w.-]+@example\.com", "ADDRESS", browser.text)
    return re.sub(r"\s+", " ", re.sub(r'https?://[^\s"<]+|/realms/[^\s"<]+|"[\w+/-]{22,64}"', "CODE", text))


def has_box(browser):
    """Both the script and the permission for the frame, or neither."""
    script = f'src="{CLOUDFLARE}/turnstile/v0/api.js"' in browser.text
    frame = CLOUDFLARE in browser.headers.get("Content-Security-Policy", "")
    if script != frame:
        raise AssertionError(f"Turnstile: script {script}, frame {frame} at {browser.url}")
    return script


def attribute(name):
    return config("GET", f"uye/users/{config.user_id('uye', name)}").get("attributes", {})


def consent_is_new(name):
    accepted = attribute(name).get("terms_and_conditions", ["0"])[0]
    return abs(time.time() - int(accepted)) < 60


def registration_page(realm="uye"):
    browser = account_login(realm)
    return browser.open(browser.forms["kc-form-login"]["action"].replace("/authenticate", "/registration"))


def register(name, **fields):
    return registration_page().submit("kc-register-form", **{
        "email": name, "termsAccepted": "on", **turnstile("register"), **fields})


def without_keys():
    """Nothing is visible, and a registration opened by hand still lets nobody in."""
    expect("broker/google" not in account_login("uye").text, "no keys: the login page has no Google button")
    browser = account_login("uye")
    query = urlsplit(browser.forms["kc-form-login"]["action"]).query
    browser.open(f"{PUBLIC}/realms/uye/broker/google/login?{query}")
    expect(browser.url.startswith(PUBLIC) and browser.status >= 400, "no keys: the address of the Google login is refused")
    expect(not has_box(reset_page("uye")), "no keys: the reset page is as before")
    config("PUT", "uye", {"registrationAllowed": True})
    register("no-keys@example.com")
    config("PUT", "uye", {"registrationAllowed": False})
    expect(not config.user_id("uye", "no-keys@example.com"),
           "no keys: registration opened by hand in the console creates no account")


def turnstile_reset():
    config.user_id("uye","robot@example.com") or create_user("uye", "robot@example.com")
    page = reset_page("uye")
    expect(has_box(page) and page.headers["Content-Security-Policy"].count("https:") == 1,
           "reset: Turnstile is on the page, and its frame is the only foreign one allowed")
    expect(not has_box(account_login("uye")) and not has_box(reset_page(INTERNAL_REALM)),
           "reset: Turnstile is not on the login page and not in uye-internal")
    for reason, token in refused_tokens("reset").items():
        known, unknown = (request_reset("uye", name, **token) for name in ("robot@example.com", "nobody@example.com"))
        expect(all("check for robots did not succeed" in page.text and "kc-reset-password-form" in page.forms and has_box(page)
                   for page in (known, unknown)) and words(known) == words(unknown),
               f"reset: {reason} is refused with a message, the same for every address")
    page = request_reset("uye", "", **turnstile("reset"))
    expect("kc-reset-password-form" in page.forms and has_box(page), "reset: without an address the page and Turnstile stay")
    expect(not mails("robot@example.com"), "reset: a refused request sends no mail")
    known, unknown = (request_reset("uye", name, **turnstile("reset")) for name in ("robot@example.com", "nobody@example.com"))
    expect(words(known) == words(unknown) and "did not succeed" not in known.text and not mails("nobody@example.com"),
           "reset: with Turnstile the answer is the same for a known and an unknown address")
    browser = change_password(mail_browser("uye").open(link("robot@example.com", 1)), "another-horse-battery")
    expect(browser.code is None, "reset: the link asks for no second check and opens no session")
    expect(account_login("uye").password("robot@example.com", "another-horse-battery").code, "reset: the new password works")


def turnstile_down():
    create_user("uye", "down@example.com")
    page = request_reset("uye", "down@example.com", **turnstile("reset"))
    expect("check for robots did not succeed" in page.text and not mails("down@example.com"),
           "reset: without a connection to Cloudflare the request is refused")


def rotated_keys():
    """After an apply with another secret, which tests/outside.py does not know."""
    page = request_reset("uye", "nobody@example.com", **turnstile("reset"))
    expect("check for robots did not succeed" in page.text, "reset: a changed secret key reaches Keycloak")
    browser = google_login("rotated@example.com")
    expect(browser.code is None and browser.status >= 400, "google: a changed client secret reaches Keycloak")


def console_export():
    """Everything an administrator can read about the keys, for stack.sh to search."""
    executions = [e for flow in ("reset-credentials-mfa", "registration-turnstile")
                  for e in config("GET", f"uye/authentication/flows/{flow}/executions")]
    seen = [config("GET", f"uye/authentication/config/{e['authenticationConfig']}") for e in executions
            if "authenticationConfig" in e]
    seen += [config("GET", "uye/identity-provider/instances/google"), config("GET", "uye/admin-events?max=1000"),
             config("POST", "uye/partial-export?exportClients=true&exportGroupsAndRoles=true")]
    text = json.dumps(seen)
    expect(text.count("turnstile.secret.key") >= 4 and os.environ["TURNSTILE_SITE_KEY"] in text
           and os.environ["GOOGLE_CLIENT_ID"] in text, "the export and the admin events name the keys")
    with open(sys.argv[2], "w", encoding="utf-8") as stream:
        stream.write(text)


def google_login(address, browser=None, **identity):
    """Press the button and log in at Google, which returns to Keycloak with a code; see tests/outside.py."""
    browser = browser or account_login("uye")
    path = re.search(r'href="([^"]*/broker/google/login[^"]*)"', browser.text).group(1).replace("&amp;", "&")
    return at_google(browser.open(PUBLIC + path if path.startswith("/") else path), address, **identity)


def at_google(browser, address, **identity):
    query = {k: v[0] for k, v in parse_qs(urlsplit(browser.url).query).items()}
    if not browser.url.startswith("https://accounts.google.com/") or query["code_challenge_method"] != "S256" or (
            query["redirect_uri"] != f"{PUBLIC}/realms/uye/broker/google/endpoint" or query["scope"] != "openid email"):
        raise AssertionError(f"wrong request to Google: {browser.url}")
    code = {"nonce": query["nonce"], "challenge": query["code_challenge"], "sub": f"google-{address}", "email": address,
            "email_verified": True, "name": "Test User", "given_name": "Test", "family_name": "User", **identity}
    return browser.open(query["redirect_uri"] + "?" + urlencode({"state": query["state"], "code": json.dumps(code)}))


def identities(name):
    return config("GET", f"uye/users/{config.user_id('uye', name)}/federated-identity")


def link_with_password(browser, name, password):
    browser.submit("kc-select-try-another-way-form")
    execution = next(e["id"] for e in config("GET", "uye/authentication/flows/google-first-login/executions")
                     if e.get("providerId") == "idp-username-password-form")
    browser.submit("kc-select-credential-form", authenticationExecution=execution)
    return browser.password(name, password)


def google_closed():
    """Google while registration is off: only a way into accounts that exist."""
    count = config("GET", "uye/users/count")
    browser = google_login("stranger@example.com")
    expect("There is no account for this Google address" in browser.text and "kc-form-login" in browser.forms,
           "google: without an account the visitor is back at the login page with a reason")
    browser = google_login("nameless", browser=browser, email=None)
    expect("There is no account for this Google address" in browser.text, "google: an identity without an address is refused")
    expect(config("GET", "uye/users/count") == count, "google: no account was created while registration is off")

    name = "linked@example.com"
    create_user("uye", name)
    expect(google_login(name, browser=browser).code is None and not identities(name),
           "google: an account with this address is not linked by itself")
    mail = proceed(mail_browser("uye").open(link(name, 1)))
    expect(mail.code is None and not identities(name), "google: the mail opened elsewhere logs nobody in there")
    browser.open(browser.url)
    expect(browser.code and [(i["identityProvider"], i["userId"]) for i in identities(name)] == [("google", f"google-{name}")],
           "google: after the link in the mail the first browser links the account and logs in")
    expect(google_login(name).code, "google: then Google logs in")
    create_user("uye", "mail-google@example.com")
    google_login("mail-google@example.com", site_login("lexikon"))
    expect(mail_of("mail-google@example.com", "Lexikon"), "google: from lexikon the link comes with a mail of Lexikon")
    expect(google_login(name, email="moved@example.com", email_verified=False).code and settled(name),
           "google: another address at Google changes neither the link nor the address of the account")
    expect(account_login("uye").password(name, PASSWORD).code, "google: the password still works")
    status, _, _ = http_request("GET", f"{PUBLIC}/realms/uye/broker/google/token")
    expect(status >= 400 and not config("GET", "uye/identity-provider/instances/google")["storeToken"],
           "google: no token of Google is stored")

    name = "connects@example.com"
    create_user("uye", name)
    browser = account_login("uye", kc_action="idp_link:google").password(name, PASSWORD)
    at_google(browser.submit(None), name, email="another@example.com", email_verified=False)
    expect(browser.code and identities(name) and settled(name),
           "google: a user who links a Google account with another address keeps the own one")

    name = "second@example.com"
    user = create_user("uye", name)
    browser = account_login("uye", kc_action="CONFIGURE_TOTP").password(name, PASSWORD)
    app = finish_setup(browser)["totp"]
    browser = google_login(name)
    link_with_password(browser, name, "wrong-password-123")
    expect(browser.code is None and not identities(name), "google: a wrong password links nothing")
    config("DELETE", f"uye/attack-detection/brute-force/users/{user}")
    browser.password(name, PASSWORD)
    expect(browser.code is None and "kc-otp-login-form" in browser.forms, "google: the right password still asks for TOTP")
    expect(google_login(name).code is None, "google: giving up there and coming back is no way around TOTP")
    for _ in range(2):
        browser = google_login(name)
        if "kc-otp-login-form" not in browser.forms:
            link_with_password(browser, name, PASSWORD)
        expect(browser.code is None and "kc-otp-login-form" in browser.forms, "google: a login asks for TOTP")
        expect(browser.submit("kc-otp-login-form", otp=app.code()).code, "google: Google and TOTP complete the login")

    name = "squatted@example.com"
    create_user("uye", name, emailVerified=False)
    google_login(name)
    expect(not config("GET", f"uye/users/{config.user_id('uye', name)}/credentials"),
           "google: the password of an account that was never verified does not survive")


def registration_open():
    page = registration_page()
    fields = set(re.findall(r'<input[^>]*\bname="([^"]+)"', page.text)) - {"credentialId"}
    expect(fields == {"email", "termsAccepted"} and has_box(page), "register: email, consent and Turnstile, nothing else")
    for realm in ("master", INTERNAL_REALM):
        expect("kc-register-form" not in registration_page(realm).forms, f"{realm}: registration stays closed")
    create_user("uye", "taken@example.com")
    for reason, token in refused_tokens("register").items():
        page, taken = (registration_page().submit("kc-register-form", email=name, termsAccepted="on", **token)
                       for name in ("robot-2@example.com", "taken@example.com"))
        expect("check for robots did not succeed" in page.text and has_box(page) and words(page) == words(taken),
               f"register: {reason} is refused and does not tell which address is taken")
    page = registration_page().submit("kc-register-form", email="robot-2@example.com", **turnstile("register"))
    expect("kc-register-form" in page.forms and has_box(page), "register: without consent the page and Turnstile stay")
    expect(not config.user_id("uye", "robot-2@example.com"), "register: none of this created an account")

    name = "newcomer@example.com"
    browser = register(name)
    user = config("GET", f"uye/users/{config.user_id('uye', name)}")
    expect(browser.code is None and not user["emailVerified"] and not config("GET", f"uye/users/{user['id']}/credentials"),
           "register: the account waits for its address, without a password")
    expect(consent_is_new(name), "register: the time of consent is stored")
    mail = proceed(mail_browser("uye").open(link(name, 1)))
    if "kc-passwd-update-form" in mail.forms:
        change_password(mail, PASSWORD)
    expect(account_login("uye").password(name, PASSWORD).code, "register: after the mail and the new password the login works")
    browser.open(browser.url)
    expect(browser.code is None, "register: the browser that registered is not logged in by a mail opened elsewhere")

    # Keycloak applies the levels to logins only: a registration completes without one. The gate and
    # the backend of uyepress must look at the claim.
    name = "press-newcomer@example.com"
    browser = site_login("uyepress")
    browser.open(browser.forms["kc-form-login"]["action"].replace("/authenticate", "/registration"))
    browser.submit("kc-register-form", email=name, termsAccepted="on", **turnstile("register"))
    change_password(browser.open(link(name, 1)), PASSWORD)
    expect(level(browser, "uyepress") == "1", "register: from the login page of uyepress it gives level 1, never 2")
    expect("kc-form-login" in site_login("uyepress", browser).forms, "register: the next login to uyepress starts over")

    # /auth/register of uye-gate.
    name = "radio-newcomer@example.com"
    register_at = lambda client: site_login(client, prompt="create")
    fields = lambda page: set(re.findall(r'<input[^>]*\bname="([^"]+)"', page.text)) - {"credentialId"}
    for client in ("lexikon", "uyepress"):
        page = register_at(client)
        expect("kc-register-form" in page.forms and fields(page) == {"email", "termsAccepted"}, f"register: {client} does not ask for the name")
    page = register_at("uyeradio")
    expect(fields(page) == {"email", "termsAccepted", RADIO_NAME}, "register: uyeradio asks for the name too")
    send = lambda radio: register_at("uyeradio").submit("kc-register-form", **{
        "email": name, "termsAccepted": "on", RADIO_NAME: radio, **turnstile("register")})
    for radio, message in (("RADIO_ONE-1", TAKEN), ("x", RULES), ("", "kc-register-form")):
        expect(message in send(radio).text and not config.user_id("uye", name), f"register: the name '{radio}' creates no account")
    browser = send("Newcomer")
    change_password(browser.open(link(name, 1)), PASSWORD)
    access = claims(redeem(browser, "uyeradio")["access_token"])
    expect((access["aud"], access["sub"], access[RADIO_NAME]) == ("uyeradio-api", config.user_id("uye", name), "Newcomer"),
           "register: a free name goes into the first token")
    register("radio-hidden@example.com", **{RADIO_NAME: "Hidden"})
    expect(RADIO_NAME not in attribute("radio-hidden@example.com"), "register: elsewhere a name sent by hand is ignored")
    name = "radio-google@example.com"
    browser = google_login(name, site_login("uyeradio"))
    browser.submit(None, accept="Yes")
    expect(not asks_for_name(browser), "google: the address is checked first")
    choose_name(browser.open(link(name, 1)), "Googler")
    expect(browser.code and attribute(name)[RADIO_NAME] == ["Googler"], "google: a new account is asked for the name as well")

    name = "googler@example.com"
    browser = google_login(name)
    expect(browser.code is None and "terms_and_conditions" not in attribute(name), "google: a new account is asked for consent")
    browser.submit(None, accept="Yes")
    expect(consent_is_new(name) and browser.code is None, "google: the time of consent is stored, then the address is checked")
    browser.open(link(name, 1))
    expect(browser.code, "google: after the mail the login completes")
    user = config("GET", f"uye/users/{config.user_id('uye', name)}")
    expect(user["emailVerified"] and not {"firstName", "lastName"} & set(user), "google: no name is stored")
    browser = google_login("undecided@example.com")
    browser = google_login("undecided@example.com")
    expect(browser.code is None and "terms_and_conditions" not in attribute("undecided@example.com"),
           "google: consent cannot be skipped by logging in again")


def registration_password():
    """The other way: the password on the registration page."""
    name = "one-page@example.com"
    page = registration_page()
    expect('name="password"' in page.text, "register: with the switch the page asks for the password")
    page.submit("kc-register-form", email=name, termsAccepted="on", **turnstile("register"),
                **{"password": "short", "password-confirm": "short"})
    expect(not config.user_id("uye", name), "register: the password policy applies")
    browser = register(name, **{"password": PASSWORD, "password-confirm": PASSWORD})
    expect(browser.code is None, "register: the address is confirmed first")
    browser.open(link(name, 1))
    expect(browser.code and account_login("uye").password(name, PASSWORD).code, "register: then the password works")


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
    _, factors = user_with("reader@example.com", "totp")
    browser = site_login("lexikon").password("reader@example.com", PASSWORD)
    expect(browser.submit("kc-otp-login-form", otp=factors["totp"].code()).code, "Lexikon opens a session on the previous release")
    with open(sys.argv[2] + ".lexikon", "w", encoding="utf-8") as stream:
        json.dump({"cookies": browser.cookies, "key": factors["totp"].key, "last": factors["totp"].last}, stream)


def check_release():
    with open(sys.argv[2], encoding="utf-8") as stream:
        app = Totp(**json.load(stream))
    browser = grafana_login().password("upgrade-user", PASSWORD)
    browser.submit("kc-otp-login-form", otp=app.code())
    expect(browser.code, "the same password and TOTP work after the upgrade")
    check_grafana_tokens(browser, ["editor"])
    with open(sys.argv[2], "w", encoding="utf-8") as stream:
        json.dump({"key": app.key, "last": app.last}, stream)


def upgraded_session():
    """A session of the previous release, whose login used a second factor that Lexikon did not ask for."""
    with open(sys.argv[2] + ".lexikon", encoding="utf-8") as stream:
        saved = json.load(stream)
    browser = Browser()
    browser.cookies = saved["cookies"]
    expect(level(site_login("lexikon", browser), "lexikon") != "2", "Lexikon stays logged in after the upgrade, below level 2")
    site_login("uyepress", browser)
    expect(browser.code is None and "kc-form-login" not in browser.forms and "kc-otp-login-form" in browser.forms,
           "uyepress asks that session only for the second factor")
    browser.submit("kc-otp-login-form", otp=Totp(saved["key"], saved["last"]).code())
    expect(level(browser, "uyepress") == "2" and site_login("lexikon", browser).code, "then it has level 2, and Lexikon stays logged in")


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
