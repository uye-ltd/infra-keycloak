#!/usr/bin/env python3
"""Rules for the realm files. Reads the three realms as JSON documents on stdin."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED = ("bruteForceProtected", "passwordPolicy", "browserFlow", "directGrantFlow", "resetCredentialsFlow",
          "authenticationFlows", "authenticatorConfig", "requiredActions")


def fail(message):
    sys.exit(f"lint_realms: {message}")


def walk(value, path=()):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from walk(item, (*path, key))
    elif isinstance(value, list):
        for item in value:
            yield from walk(item, path)
    else:
        yield path, value


decoder, text, realms = json.JSONDecoder(), sys.stdin.read().strip(), {}
while text:
    document, end = decoder.raw_decode(text)
    realms[document["realm"]] = document
    text = text[end:].strip()
if set(realms) != {"master", "uye", "uye-internal"}:
    fail(f"unexpected realms: {sorted(realms)}")

entrypoint = (ROOT / "docker/config/entrypoint.sh").read_text(encoding="utf-8")
for name, realm in realms.items():
    for path, value in walk(realm):
        where = f"{name}: {'.'.join(path)}"
        if re.search(r"secret(\.key)?$|password$|^privateKey$", path[-1], re.I) and not str(value).startswith("$(env:"):
            fail(f"{where} must come from the environment")
        if path == ("smtpServer", "from"):
            if value != "no-reply@uye.rocks":
                fail(f"{where}: the relay accepts only senders at uye.rocks")
        elif isinstance(value, str) and re.search(r"[\w.+-]+@[\w-]+\.\w+", value):
            fail(f"{where} contains an email address")
        for variable, default in re.findall(r"\$\(env:([A-Z_]+)(:-[^)]*)?\)", str(value)):
            if not default and not re.search(rf"require_secret .*\b{variable}\b", entrypoint):
                fail(f"{where} uses {variable}, which entrypoint.sh does not require")
    if name != "uye" and (realm["registrationAllowed"] is not False or realm.get("identityProviders")):
        fail(f"{name}: accounts are created by hand and log in without another provider")
    for user in realm.get("users", []):
        if not user.get("serviceAccountClientId"):
            fail(f"{name}: only service accounts may be listed, not {user['username']}")
    for client in realm.get("clients", []):
        if client.get("directAccessGrantsEnabled") is not False:
            fail(f"{name}: {client['clientId']} must disable the password grant")
        for uri in client.get("redirectUris", []):
            if "*" in uri or not uri.startswith("https://"):
                fail(f"{name}: {client['clientId']} has a loose redirect URI: {uri}")
        if client.get("redirectUris") and (client.get("fullScopeAllowed") is not False or client.get(
                "attributes", {}).get("pkce.code.challenge.method") != "S256"):
            fail(f"{name}: {client['clientId']} needs PKCE S256 and fullScopeAllowed: false")

# Only uye has Turnstile, and only when the job has the keys.
first = next(flow for flow in realms["uye"]["authenticationFlows"]
             if flow["alias"] == "reset-credentials-mfa")["authenticationExecutions"][0]
if (first["authenticator"], first.pop("authenticatorConfig", None)) != (
        "$(env:RESET_FIRST_STEP:-reset-credentials-choose-user)", "reset-turnstile"):
    fail("uye: the reset must start with Turnstile")
first["authenticator"] = "reset-credentials-choose-user"

RESET = ("reset-credentials-mfa", "reset-mfa-challenge", "reset-mfa-email")
reset = {name: [item for key in ("authenticationFlows", "authenticatorConfig") for item in realm[key]
                if item["alias"] in RESET] for name, realm in realms.items()}
if len(reset["uye"]) != len(RESET) or any(part != reset["uye"] for part in reset.values()):
    fail("the reset flow differs between the realms")
for name, realm in realms.items():
    if realm.get("resetCredentialsFlow") != RESET[0]:
        fail(f"{name}: the reset flow must keep the second factor")

steps = {flow["alias"]: [(step.get("authenticator"), step.get("flowAlias"), step["requirement"])
                         for step in flow["authenticationExecutions"]]
         for flow in realms["uye"]["authenticationFlows"]}
if realms["uye"]["registrationFlow"] != "registration-turnstile" or steps["registration-turnstile"] != [
        ("registration-page-form", "registration-turnstile-form", "REQUIRED")]:
    fail("uye: the registration needs its own flow")
for step in ("uye-registration-turnstile", "registration-terms-and-conditions"):
    if (step, None, "REQUIRED") not in steps["registration-turnstile-form"]:
        fail(f"uye: the registration needs {step}")
for provider in realms["uye"]["identityProviders"]:
    if provider["trustEmail"] is not False or provider["storeToken"] is not False:
        fail(f"uye: {provider['alias']} must not vouch for addresses or keep tokens")
    if steps[provider["firstBrokerLoginFlowAlias"]] != [
            ("uye-idp-registration", None, "REQUIRED"), (None, "google-account", "REQUIRED")] or steps[
            "google-account"] != [("uye-idp-create-user", None, "ALTERNATIVE"),
                                  (None, "google-link", "ALTERNATIVE")] or steps[
            "google-link"] != [("idp-email-verification", None, "ALTERNATIVE"),
                               ("idp-username-password-form", None, "ALTERNATIVE")]:
        fail(f"uye: {provider['alias']} must create accounts only while registration is on and link only after a proof")
    if steps[provider["postBrokerLoginFlowAlias"]] != [
            (None, "google-level-1", "CONDITIONAL"), (None, "google-level-2", "CONDITIONAL")] or (
            None, "google-second-factor", "CONDITIONAL") not in steps["google-level-1"]:
        fail(f"uye: {provider['alias']} must not skip the second factor")

# After a password and after Google; an execution belongs to one flow, so there are two copies.
second = [json.dumps([item for key in ("authenticationFlows", "authenticatorConfig") for item in realms["uye"][key]
                      if item["alias"].startswith(prefix)]).replace("google-level", "level")
          for prefix in ("level-2", "google-level-2")]
if second[0] != second[1]:
    fail("uye: level 2 differs between browser-levels and google-post-login")
if realms["uye"]["browserFlow"] != "browser-levels" or steps["browser-levels-forms"][-1] != (None, "level-2", "CONDITIONAL"):
    fail("uye: level 2 must be the last part of the browser flow")
for client in realms["uye"]["clients"]:
    if client["clientId"] in ("uyepress", "uyecast") and client["attributes"].get("minimum.acr.value") != "2":
        fail(f"uye: {client['clientId']} needs level 2")

# The name of uyeradio belongs to its scope, and the scope to its client: nobody else sees or needs it.
for attribute in realms["uye"]["userProfile"]["attributes"]:
    if attribute["name"] == "uyeradio_username" and (
            attribute.get("selector"), attribute.get("required"), attribute["validations"].get("uye-unique-name")) != (
            {"scopes": ["uyeradio"]}, {"scopes": ["uyeradio"]}, {}):
        fail("uye: uyeradio_username must be unique and belong to the scope uyeradio")
if [client["clientId"] for client in realms["uye"]["clients"]
        if "uyeradio" in client.get("defaultClientScopes", []) + client.get("optionalClientScopes", [])] != ["uyeradio"]:
    fail("uye: only the client uyeradio may have the scope uyeradio")

if "smtpServer" in realms["master"] or realms["master"]["resetPasswordAllowed"] or realms["master"]["verifyEmail"]:
    fail("master must not depend on mail")

if "loginTheme" in realms["master"]:
    fail("master must keep the standard login theme: the administrator's way in must not depend on ours")
if [realms[name].get("loginTheme") for name in ("uye", "uye-internal")] != ["$(env:LOGIN_THEME:-uye)"] * 2:
    fail("uye and uye-internal must use the login theme uye by default")
for name, realm in realms.items():
    if realm["internationalizationEnabled"] or realm["supportedLocales"] != ["en"]:
        fail(f"{name}: the pages are in English only")

for key in SHARED:
    if realms["master"][key] != realms["uye-internal"][key]:
        fail(f"{key} differs between master and uye-internal")
