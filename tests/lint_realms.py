#!/usr/bin/env python3
"""Rules for the realm files. Reads the three realms as JSON documents on stdin."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED = ("bruteForceProtected", "passwordPolicy", "browserFlow", "directGrantFlow",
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
        if isinstance(value, str) and re.search(r"[\w.+-]+@[\w-]+\.\w+", value):
            fail(f"{where} contains an email address")
        for variable, default in re.findall(r"\$\(env:([A-Z_]+)(:-[^)]*)?\)", str(value)):
            if not default and not re.search(rf"require_secret .*\b{variable}\b", entrypoint):
                fail(f"{where} uses {variable}, which entrypoint.sh does not require")
    if realm["registrationAllowed"] is not False:
        fail(f"{name}: registration must stay off in stage 1")
    for user in realm.get("users", []):
        if not user.get("serviceAccountClientId"):
            fail(f"{name}: only service accounts may be listed, not {user['username']}")
    for client in realm.get("clients", []):
        if client.get("directAccessGrantsEnabled") is not False:
            fail(f"{name}: {client['clientId']} must disable the password grant")
        for uri in client.get("redirectUris", []):
            if "*" in uri or not uri.startswith("https://"):
                fail(f"{name}: {client['clientId']} has a loose redirect URI: {uri}")

for key in SHARED:
    if realms["master"][key] != realms["uye-internal"][key]:
        fail(f"{key} differs between master and uye-internal")
