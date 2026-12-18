"""Petit fournisseur OpenID Connect de test (annuaire factice), local, pour les tests et les essais à la main.

Il signe de vrais jetons RS256 (clé RSA 2048 générée au démarrage) et publie :
    /.well-known/openid-configuration, /jwks, /authorize (page de connexion), /token, /userinfo
Le flux « code » vérifie PKCE (S256), l'identifiant et le secret du client, et l'adresse de retour.

Essai à la main :
    python tests/fake_oidc.py --port 8601 --client seydam --secret secret-de-test \
        --redirect http://localhost:8590/api/auth/oidc/callback
puis, dans Seydam : émetteur http://127.0.0.1:8601, client « seydam », secret « secret-de-test ».
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwk_of(key, kid: str) -> dict:
    n = key.public_key().public_numbers()
    return {"kty": "RSA", "kid": kid, "use": "sig", "alg": "RS256",
            "n": b64(n.n.to_bytes((n.n.bit_length() + 7) // 8, "big")), "e": b64(n.e.to_bytes(3, "big"))}


def sign(claims: dict, key, kid: str = "k1", alg: str = "RS256", header: dict | None = None) -> str:
    """Jeton JWS compact ; alg « none » ou « HS256 » pour les tests de refus."""
    h = {"alg": alg, "typ": "JWT", "kid": kid, **(header or {})}
    si = f"{b64(json.dumps(h).encode())}.{b64(json.dumps(claims).encode())}"
    if alg == "none":
        return si + "."
    if alg == "HS256":
        import hmac
        return si + "." + b64(hmac.new(b"secret", si.encode(), hashlib.sha256).digest())
    return si + "." + b64(key.sign(si.encode(), padding.PKCS1v15(), hashes.SHA256()))


class FakeOIDC:
    def __init__(self, client_id: str = "seydam", client_secret: str = "secret-de-test", redirect: str | None = None, port: int = 0):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "k1"
        self.client_id, self.client_secret, self.redirect = client_id, client_secret, redirect
        self.codes: dict[str, dict] = {}
        # identité renvoyée à la prochaine connexion (modifiable par les tests)
        self.user = {"sub": "u-123", "preferred_username": "jeanne.martin@exemple.fr", "email": "jeanne.martin@exemple.fr",
                     "email_verified": True, "name": "Jeanne Martin", "groups": ["seydam-ingenieurs"]}
        self.tamper: str | None = None  # "expired", "nonce", "aud", "signature", "none", "hs256", "iss" : jeton volontairement mauvais
        self.token_requests: list[dict] = []
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silencieux
                pass

            def _json(self, obj, status=200):
                b = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                u = urlsplit(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if u.path == "/.well-known/openid-configuration":
                    return self._json(me.discovery())
                if u.path == "/jwks":
                    return self._json({"keys": [jwk_of(me.key, me.kid)]})
                if u.path == "/userinfo":
                    return self._json({"sub": me.user["sub"], "email": me.user.get("email")})
                if u.path == "/authorize":
                    page = (f"<!doctype html><meta charset=utf-8><title>Annuaire de test</title><h1>Annuaire de test</h1>"
                            f"<form method=post action=/authorize>"
                            + "".join(f'<input type=hidden name="{html.escape(k)}" value="{html.escape(v)}">' for k, v in q.items())
                            + f'<label>Identifiant <input name=login value="{html.escape(me.user["preferred_username"])}"></label>'
                            f'<label>Groupes <input name=groups value="{html.escape(",".join(me.user.get("groups") or []))}"></label>'
                            f"<button id=ok>Se connecter</button></form>").encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(page)
                    return
                self._json({"error": "not_found"}, 404)

            def do_POST(self):
                u = urlsplit(self.path)
                n = int(self.headers.get("Content-Length") or 0)
                form = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
                if u.path == "/authorize":  # « connexion » : émet un code lié au nonce et au défi PKCE
                    if form.get("login"):
                        me.user = {**me.user, "preferred_username": form["login"], "email": form["login"],
                                   "sub": "u-" + hashlib.sha256(form["login"].encode()).hexdigest()[:10]}
                    if "groups" in form:
                        me.user = {**me.user, "groups": [g for g in form["groups"].split(",") if g]}
                    code = me.issue_code(form)
                    self.send_response(303)
                    self.send_header("Location", form["redirect_uri"] + "?" + urlencode({"code": code, "state": form.get("state", "")}))
                    self.end_headers()
                    return
                if u.path == "/token":
                    hdr = self.headers.get("Authorization") or ""
                    me.token_requests.append({"form": form, "auth": hdr})
                    status, body = me.exchange(form, hdr)
                    return self._json(body, status)
                self._json({"error": "not_found"}, 404)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.port = self.httpd.server_address[1]
        self.issuer = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def discovery(self) -> dict:
        i = self.issuer
        return {"issuer": i, "authorization_endpoint": f"{i}/authorize", "token_endpoint": f"{i}/token", "jwks_uri": f"{i}/jwks",
                "userinfo_endpoint": f"{i}/userinfo", "response_types_supported": ["code"], "subject_types_supported": ["public"],
                "id_token_signing_alg_values_supported": ["RS256"], "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"]}

    def issue_code(self, q: dict) -> str:
        code = secrets.token_urlsafe(16)
        self.codes[code] = {"nonce": q.get("nonce"), "challenge": q.get("code_challenge"), "redirect": q.get("redirect_uri"),
                            "client": q.get("client_id"), "exp": time.time() + 60}
        return code

    def id_token(self, nonce: str | None) -> str:
        now = int(time.time())
        c = {"iss": self.issuer, "aud": self.client_id, "iat": now, "exp": now + 300, "nonce": nonce, **self.user}
        t = self.tamper
        if t == "expired":
            c.update(iat=now - 4000, exp=now - 3600)
        elif t == "nonce":
            c["nonce"] = "pas-le-bon"
        elif t == "aud":
            c["aud"] = "une-autre-application"
        elif t == "iss":
            c["iss"] = "http://127.0.0.1:1"
        elif t == "future":
            c.update(iat=now + 3600, exp=now + 7200)
        if t == "signature":
            other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            return sign(c, other, self.kid)
        if t == "none":
            return sign(c, None, self.kid, "none")
        if t == "hs256":
            return sign(c, None, self.kid, "HS256")
        return sign(c, self.key, self.kid)

    def exchange(self, form: dict, auth_hdr: str) -> tuple[int, dict]:
        cid, sec = form.get("client_id"), form.get("client_secret")
        if auth_hdr.startswith("Basic "):
            from urllib.parse import unquote
            cid, _, sec = base64.b64decode(auth_hdr[6:]).decode().partition(":")
            cid, sec = unquote(cid), unquote(sec)
        if cid != self.client_id or (self.client_secret and sec != self.client_secret):
            return 401, {"error": "invalid_client"}
        c = self.codes.pop(form.get("code") or "", None)
        if not c or c["exp"] < time.time() or c["redirect"] != form.get("redirect_uri"):
            return 400, {"error": "invalid_grant"}
        ver = form.get("code_verifier") or ""
        if b64(hashlib.sha256(ver.encode()).digest()) != c["challenge"]:
            return 400, {"error": "invalid_grant", "error_description": "PKCE"}
        return 200, {"access_token": secrets.token_urlsafe(16), "token_type": "Bearer", "expires_in": 300, "id_token": self.id_token(c["nonce"])}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Annuaire OpenID Connect factice (tests)")
    ap.add_argument("--port", type=int, default=8601)
    ap.add_argument("--client", default="seydam")
    ap.add_argument("--secret", default="secret-de-test")
    ap.add_argument("--user", default="jeanne.martin@exemple.fr")
    ap.add_argument("--groups", default="seydam-ingenieurs")
    a = ap.parse_args()
    f = FakeOIDC(a.client, a.secret, port=a.port)
    f.user.update(preferred_username=a.user, email=a.user, groups=[g for g in a.groups.split(",") if g])
    print(f"Annuaire de test : {f.issuer}", flush=True)
    f.httpd.serve_forever()
