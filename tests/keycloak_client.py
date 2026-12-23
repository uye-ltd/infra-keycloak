"""Browser, passkey and Admin API stand-ins for the tests. Standard library and openssl only."""
import base64
import hashlib
import hmac
import html.parser
import http.client
import json
import os
import re
import secrets
import struct
import subprocess
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

PUBLIC = "https://auth.uye.rocks"
INTERNAL = "http://keycloak:8080"
PORT = int(os.environ["KEYCLOAK_PORT"])
RP_ID = "uye.rocks"


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64url(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def claims(token):
    return json.loads(unb64url(token.split(".")[1]))


def http_request(method, url, headers=None, body=None):
    """Send a public URL as NGINX would, or an internal URL as another container would."""
    parts = urlsplit(url)
    sent = {"Host": parts.netloc, **(headers or {})}
    if url.startswith(PUBLIC):
        sent.update({"X-Forwarded-Proto": "https", "X-Forwarded-Host": parts.netloc,
                     "X-Forwarded-Port": "443", "X-Forwarded-For": "192.0.2.10"})
    elif not url.startswith(INTERNAL):
        raise AssertionError(f"unexpected host: {url}")
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    target = parts.path + ("?" + parts.query if parts.query else "")
    connection.request(method, target, body, sent)
    response = connection.getresponse()
    text = response.read().decode("utf-8", "replace")
    connection.close()
    return response.status, response.headers, text


def token_request(realm, data, base=INTERNAL):
    status, headers, text = http_request(
        "POST", f"{base}/realms/{realm}/protocol/openid-connect/token",
        {"Content-Type": "application/x-www-form-urlencoded"}, urlencode(data))
    # A login flow that denies access answers with an HTML page.
    return status, json.loads(text) if "json" in headers.get("Content-Type", "") else {}


class Admin:
    """Admin API as a service account; the token is renewed because it lives one minute."""

    def __init__(self, client_id, secret):
        self.login = {"grant_type": "client_credentials", "client_id": client_id,
                      "client_secret": secret}

    def can_login(self):
        return token_request("master", self.login)[0] == 200

    def __call__(self, method, path, body=None, expect=(200, 201, 204)):
        status, answer = token_request("master", self.login)
        if status != 200:
            raise AssertionError(f"admin login failed: {answer}")
        status, _, text = http_request(
            method, f"{INTERNAL}/admin/realms/{path}",
            {"Authorization": "Bearer " + answer["access_token"], "Content-Type": "application/json"},
            None if body is None else json.dumps(body))
        if status not in expect:
            raise AssertionError(f"{method} {path}: {status} {text[:300]}")
        return json.loads(text) if text else None

    def user_id(self, realm, username):
        found = self("GET", f"{realm}/users?exact=true&{urlencode({'username': username})}")
        return found[0]["id"] if found else None

    def client_uuid(self, realm, client_id):
        found = self("GET", f"{realm}/clients?{urlencode({'clientId': client_id})}")
        return found[0]["id"] if found else None


def mailpit(method, path):
    connection = http.client.HTTPConnection("127.0.0.1", int(os.environ["MAILPIT_PORT"]), timeout=10)
    connection.request(method, "/api/v1/" + path)
    body = connection.getresponse().read()
    connection.close()
    return json.loads(body) if method == "GET" else None


def mails(address):
    """Messages to an address, newest first."""
    found = mailpit("GET", "search?" + urlencode({"query": f"to:{address}", "limit": 50}))["messages"]
    return [mailpit("GET", "message/" + message["ID"]) for message in found]


class Forms(html.parser.HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.forms, self.current = {}, None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.current = {"action": attrs.get("action"), "fields": {}}
            self.forms[attrs.get("id")] = self.current
        elif tag == "input" and self.current is not None and attrs.get("name"):
            if attrs.get("type") == "hidden":
                self.current["fields"][attrs["name"]] = attrs.get("value") or ""

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


class Browser:
    """One browser profile. After each step `forms` lists the forms shown; `code` is set on success."""

    def __init__(self):
        self.cookies, self.url, self.text, self.forms, self.code = {}, None, "", {}, None

    def _go(self, method, url, data=None):
        for _ in range(12):
            headers = {"Accept-Language": "en", "Accept": "text/html"}
            if self.cookies:
                headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            if data is not None:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            status, received, text = http_request(method, url, headers, data)
            for line in received.get_all("Set-Cookie") or []:
                name, _, rest = line.partition("=")
                value = rest.split(";")[0]
                if value and "Max-Age=0" not in line:
                    self.cookies[name] = value
                else:
                    self.cookies.pop(name, None)
            if status in (302, 303):
                url = urljoin(url, received["Location"])
                query = parse_qs(urlsplit(url).query)
                # Consoles are clients too, so their redirect URI is on the same host.
                if not url.startswith(PUBLIC) or (url.startswith(self.redirect_uri) and "code" in query):
                    self.code, self.url, self.forms = query.get("code", [None])[0], url, {}
                    return self
                method, data = "GET", None
                continue
            self.url, self.text, self.status, self.headers = url, text, status, received
            self.forms = Forms(text).forms
            return self
        raise AssertionError("redirect loop")

    def authorize(self, realm, client_id, redirect_uri, **extra):
        self.code, self.redirect_uri = None, redirect_uri
        self.verifier = secrets.token_urlsafe(48)
        query = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
                 "scope": "openid", "state": "s", "nonce": "n", "code_challenge_method": "S256",
                 "code_challenge": b64url(hashlib.sha256(self.verifier.encode()).digest()), **extra}
        query = {k: v for k, v in query.items() if v is not None}
        return self._go("GET", f"{PUBLIC}/realms/{realm}/protocol/openid-connect/auth?{urlencode(query)}")

    def submit(self, form, **fields):
        if form not in self.forms:
            raise AssertionError(f"form {form} not shown; got {self.shown()}")
        shown = self.forms[form]
        return self._go("POST", shown["action"], urlencode({**shown["fields"], **fields}))

    def open(self, url):
        """Follow a link from an email in this browser."""
        return self._go("GET", url)

    def password(self, username, password):
        return self.submit("kc-form-login", username=username, password=password)

    def shown(self):
        title = re.search(r'id="kc-page-title"[^>]*>\s*([^<]*)', self.text)
        return f"{sorted(map(str, self.forms))} {title.group(1).strip() if title else ''} code={bool(self.code)}"

    def js(self, name):
        """A string argument of the WebAuthn script on the page."""
        return json.loads(re.search(rf'\b{name} ?: ("[^"]*")', self.text).group(1))

    def redeem(self, realm, client_id, client_secret, base=INTERNAL, verifier=None):
        return token_request(realm, {
            "grant_type": "authorization_code", "code": self.code, "redirect_uri": self.redirect_uri,
            "client_id": client_id, "client_secret": client_secret,
            "code_verifier": verifier or self.verifier}, base)


class Totp:
    """An authenticator app. Each code is used once, so it waits for a fresh period if needed."""

    def __init__(self, key, last=0):
        self.key, self.last = key, last

    def code(self):
        period = max(self.last + 1, int(time.time()) // 30)
        while period - int(time.time()) // 30 > 1:  # the server accepts one period ahead
            time.sleep(0.5)
        self.last = period
        digest = hmac.new(self.key.encode(), struct.pack(">Q", period), hashlib.sha1).digest()
        offset = digest[-1] & 15
        return f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7fffffff) % 10**6:06d}"


def cbor(value):
    def head(major, number):
        if number < 24:
            return bytes([major << 5 | number])
        if number < 256:
            return bytes([major << 5 | 24, number])
        return bytes([major << 5 | 25]) + struct.pack(">H", number)
    if isinstance(value, int):
        return head(0, value) if value >= 0 else head(1, -1 - value)
    if isinstance(value, bytes):
        return head(2, len(value)) + value
    if isinstance(value, str):
        return head(3, len(value.encode())) + value.encode()
    return head(5, len(value)) + b"".join(cbor(k) + cbor(v) for k, v in value.items())


class Passkey:
    """A software authenticator holding one discoverable ES256 credential."""

    def __init__(self):
        self.credential_id = secrets.token_bytes(32)
        self.pem = subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout"],
                                  check=True, capture_output=True).stdout
        public = subprocess.run(["openssl", "ec", "-pubout", "-outform", "DER"], input=self.pem,
                                check=True, capture_output=True).stdout
        self.x, self.y = public[-64:-32], public[-32:]
        self.user_handle = None

    @staticmethod
    def _client_data(kind, challenge):
        return json.dumps({"type": kind, "challenge": challenge, "origin": PUBLIC,
                           "crossOrigin": False}).encode()

    def register(self, browser):
        assert browser.js("rpId") == RP_ID, browser.js("rpId")
        self.user_handle = browser.js("userid")
        key = cbor({1: 2, 3: -7, -1: 1, -2: self.x, -3: self.y})
        auth_data = (hashlib.sha256(RP_ID.encode()).digest() + b"\x45" + bytes(4) + bytes(16)
                     + struct.pack(">H", len(self.credential_id)) + self.credential_id + key)
        return browser.submit(
            "register",
            clientDataJSON=b64url(self._client_data("webauthn.create", browser.js("challenge"))),
            attestationObject=b64url(cbor({"fmt": "none", "attStmt": {}, "authData": auth_data})),
            publicKeyCredentialId=b64url(self.credential_id), authenticatorLabel="test passkey",
            transports="internal")

    def authenticate(self, browser, verified=True):
        client_data = self._client_data("webauthn.get", browser.js("challenge"))
        auth_data = (hashlib.sha256(RP_ID.encode()).digest() + (b"\x05" if verified else b"\x01") + bytes(4))
        with tempfile.NamedTemporaryFile() as key:
            key.write(self.pem)
            key.flush()
            signature = subprocess.run(
                ["openssl", "dgst", "-sha256", "-sign", key.name],
                input=auth_data + hashlib.sha256(client_data).digest(), check=True, capture_output=True).stdout
        return browser.submit(
            "webauth", clientDataJSON=b64url(client_data), authenticatorData=b64url(auth_data),
            signature=b64url(signature), credentialId=b64url(self.credential_id),
            userHandle=self.user_handle)
