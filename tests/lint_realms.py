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
        if re.search(r"secret$|password$|^privateKey$", path[-1], re.I) and not str(value).startswith("$(env:"):
            fail(f"{where} must come from the environment")
        if path == ("smtpServer", "from"):
            if value != "no-reply@uye.rocks":
                fail(f"{where}: the relay accepts only senders at uye.rocks")
        elif isinstance(value, str) and re.search(r"[\w.+-]+@[\w-]+\.\w+", value):
            fail(f"{where} contains an email address")
        for variable, default in re.findall(r"\$\(env:([A-Z_]+)(:-[^)]*)?\)", str(value)):
            if not default and not re.search(rf"require_secret .*\b{variable}\b", entrypoint):
                fail(f"{where} uses {variable}, which entrypoint.sh does not require")
    if realm["registrationAllowed"] is not False:
        fail(f"{name}: registration must stay off until stage 4")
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

RESET = ("reset-credentials-mfa", "reset-mfa-challenge", "reset-mfa-email")
reset = {name: [item for key in ("authenticationFlows", "authenticatorConfig") for item in realm[key]
                if item["alias"] in RESET] for name, realm in realms.items()}
if len(reset["uye"]) != len(RESET) or any(part != reset["uye"] for part in reset.values()):
    fail("the reset flow differs between the realms")
for name, realm in realms.items():
    if realm.get("resetCredentialsFlow") != RESET[0]:
        fail(f"{name}: the reset flow must keep the second factor")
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
