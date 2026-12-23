"""Cloudflare and Google for the tests: answers on their host names inside the Compose network.

It keeps no state. The caller writes the wanted answer into the Turnstile token and the identity into
the code of the login at Google.
"""
import base64
import hashlib
import json
import os
import ssl
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def numbers(der):
    """The numbers of an RSA key: version, n, e, d and more."""
    def head(at):
        size, at = der[at + 1], at + 2
        if size & 0x80:
            count = size & 0x7f
            size, at = int.from_bytes(der[at:at + count]), at + count
        return at, at + size
    parts, (at, _) = [], head(0)
    while at < len(der):
        start, at = head(at)
        parts.append(der[start:at])
    if len(parts) < 9:  # PKCS#8, which has the key of PKCS#1 in its third part
        return numbers(parts[2])
    return [int.from_bytes(part) for part in parts]


with open("/outside.key", encoding="ascii") as pem:
    _, N, E, D = numbers(base64.b64decode("".join(pem.read().splitlines()[1:-1])))[:4]
SIZE = (N.bit_length() + 7) // 8


def sign(content):
    """A JWT with RS256."""
    text = ".".join(b64url(json.dumps(part).encode()) for part in ({"alg": "RS256", "kid": "test", "typ": "JWT"}, content))
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(text.encode()).digest()
    padded = b"\x00\x01" + b"\xff" * (SIZE - len(digest) - 3) + b"\x00" + digest
    return text + "." + b64url(pow(int.from_bytes(padded), D, N).to_bytes(SIZE))


def siteverify(form):
    if form.get("secret") != os.environ["TURNSTILE_SECRET_KEY"]:
        return 200, {"success": False, "error-codes": ["invalid-input-secret"]}
    try:
        answer = json.loads(form["response"])
    except (KeyError, ValueError):
        return 200, {"success": False, "error-codes": ["invalid-input-response"]}
    return answer.pop("status", 200), answer


def token(form):
    code = json.loads(form["code"])
    challenge = b64url(hashlib.sha256(form.get("code_verifier", "").encode()).digest())
    if (form.get("client_id"), form.get("client_secret")) != (
            os.environ["GOOGLE_CLIENT_ID"], os.environ["GOOGLE_CLIENT_SECRET"]) or code.pop("challenge") != challenge:
        return 400, {"error": "invalid_grant"}
    now = int(time.time())
    identity = {"iss": "https://accounts.google.com", "aud": form["client_id"], "iat": now, "exp": now + 3600, **code}
    return 200, {"access_token": "test", "token_type": "Bearer", "expires_in": 3600, "id_token": sign(identity)}


def certs():
    return 200, {"keys": [{"kty": "RSA", "alg": "RS256", "use": "sig", "kid": "test",
                           "n": b64url(N.to_bytes(SIZE)), "e": b64url(E.to_bytes(3))}]}


class Handler(BaseHTTPRequestHandler):
    def answer(self, status, body):
        body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.answer(*certs() if (self.headers["Host"], self.path) == ("www.googleapis.com", "/oauth2/v3/certs") else (404, {}))

    def do_POST(self):
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        routes = {("challenges.cloudflare.com", "/turnstile/v0/siteverify"): siteverify,
                  ("oauth2.googleapis.com", "/token"): token}
        route = routes.get((self.headers["Host"], self.path))
        self.answer(*route(form) if route else (404, {}))


server = ThreadingHTTPServer(("", 443), Handler)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("/outside.pem", "/outside.key")
server.socket = context.wrap_socket(server.socket, server_side=True)
server.serve_forever()
