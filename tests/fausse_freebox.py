"""Fausse Freebox (API v8) : login, droits, serveur WireGuard, comptes VPN et adresses fixes, d'après la documentation de la box."""
import base64
import hashlib
import hmac
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CLE = base64.b64encode(b"k" * 32).decode()


class Box:
    def __init__(self):
        self.uid, self.jeton, self.statut, self.droit = "abc123", None, "pending", False
        self.defi, self.sessions, self.ecrits = "defi", set(), []
        self.conf = {"enabled": False, "id": "wireguard", "type": "wireguard", "port": 51820, "min_port": 1, "max_port": 65535,
                     "ip_start": "192.168.27.65", "ip_end": "192.168.27.95", "conf_wireguard": {"mtu": 1360}}
        self.comptes = [{"login": "tablette", "type": "wireguard", "ip_reservation": "192.168.27.65"},
                        {"login": "ancien", "type": "standard", "ip_reservation": "192.168.27.66"}]
        self.connexions, self.fixes, self.ip, self.version, self.telecharge = [], [], "192.168.1.146", "16.1", True

    def refus(self, code, statut=403):
        return statut, {"success": False, "error_code": code, "msg": "refus"}

    def repondre(self, m, p, b, h):
        ok = lambda r=None: (200, {"success": True, "result": r})  # noqa: E731
        if p == "/api_version":
            return 200, {"uid": self.uid, "api_version": self.version, "box_model_name": "Freebox v8 (r1)", "api_base_url": "/api/"}
        p = p.removeprefix("/api/v8")
        if p == "/login/authorize/":
            self.jeton, self.statut = secrets.token_urlsafe(16), "pending"
            self.appli = b["app_id"]
            return ok({"app_token": self.jeton, "track_id": 42})
        if p == "/login/authorize/42":
            return ok({"status": self.statut, "challenge": self.defi})
        if p == "/login/":
            self.defi = secrets.token_urlsafe(8)
            return ok({"logged_in": False, "challenge": self.defi})
        if p == "/login/session/":
            bon = self.statut == "granted" and b["app_id"] == self.appli and hmac.compare_digest(
                b["password"], hmac.new(self.jeton.encode(), self.defi.encode(), hashlib.sha1).hexdigest())
            if not bon:
                return self.refus("invalid_token")
            s = secrets.token_urlsafe(8); self.sessions.add(s)
            return ok({"session_token": s, "permissions": {"settings": self.droit, "calls": True}})
        if h.get("X-Fbx-App-Auth") not in self.sessions:
            return self.refus("auth_required")
        if p == "/login/logout/":
            self.sessions.discard(h["X-Fbx-App-Auth"])
            return ok()
        if (m != "GET" or "download_config" in p) and not self.droit:
            return self.refus("insufficient_rights")
        if m != "GET":
            self.ecrits.append((m, p, b))
        if p == "/vpn/wireguard/config/":
            self.conf.update(b or {})
            return ok(self.conf)
        if p == "/vpn/connection/":
            return ok(self.connexions) if self.connexions else (200, {"success": True})
        if p == "/vpn/ip_pool/":
            return ok({"reservations": [{"login": u["login"], "ip": u["ip_reservation"]} for u in self.comptes]})
        if p == "/vpn/user/" and m == "GET":
            return ok(self.comptes)
        if p == "/vpn/user/":
            if any(u["login"] == b["login"] or u["ip_reservation"] == b["ip_reservation"] for u in self.comptes):
                return self.refus("exist", 200)
            self.comptes.append(b)
            return ok(b)
        if p.startswith("/vpn/user/"):
            self.comptes = [u for u in self.comptes if u["login"] != p.rsplit("/", 1)[1]]
            return ok()
        if p.startswith("/vpn/download_config/wireguard/"):
            u = next((u for u in self.comptes if u["login"] == p.split("/")[4]), None)
            if not u or not self.telecharge:
                return self.refus("noent", 200)
            return 200, (f"[Interface]\nPrivateKey = {CLE}\nAddress = {u['ip_reservation']}/32\nDNS = 212.27.38.253\nMTU = 1360\n\n[Peer]\nPublicKey = {CLE}\n"
                         f"PresharedKey = {CLE}\nEndpoint = 203.0.113.7:{self.conf['port']}\nAllowedIPs = 0.0.0.0/0, 192.168.27.64/27, 192.168.1.0/24\n")
        if p == "/dhcp/dynamic_lease/":
            return ok([{"mac": "02:00:00:00:00:01", "ip": self.ip}])
        if p == "/dhcp/static_lease/":
            if m == "POST":
                self.fixes.append(b)
            return ok(self.fixes)
        return self.refus("inval", 404)


def servir(port=0):
    """(serveur, box). En HTTP : la vérification du certificat est essayée à part."""
    box = Box()

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            n = int(self.headers.get("content-length") or 0)
            statut, r = box.repondre(self.command, self.path, json.loads(self.rfile.read(n) or b"null") if n else None, self.headers)
            d = (r if isinstance(r, str) else json.dumps(r)).encode()
            self.send_response(statut); self.send_header("content-length", str(len(d))); self.end_headers(); self.wfile.write(d)
        do_POST = do_PUT = do_DELETE = do_GET

        def log_message(self, *a):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, box
