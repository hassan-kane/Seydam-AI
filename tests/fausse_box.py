"""Fausse box pour l'ouverture de port : NAT-PMP, PCP et UPnP IGD, en boucle locale seulement (rien ne va sur le réseau réel)."""
import ipaddress
import re
import socket
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SERVICE = "urn:schemas-upnp-org:service:WANIPConnection:1"


class Box:
    """`parle` : protocoles connus. `ouverts` : {port externe: (client, port interne, durée)}."""

    def __init__(self, *parle, externe="203.0.113.7"):
        self.parle, self.externe, self.ouverts, self.demandes = set(parle), externe, {}, []
        self.lieu = None                # adresse de description à annoncer à la place de la vraie
        self.controle = "/ctl"
        self.sans_duree = self.refuse = False
        self.xml = None
        self.pmp = self._udp(self._pmp)
        self.ssdp = self._udp(self._ssdp)
        box = self

        class H(BaseHTTPRequestHandler):
            def _rendre(self, statut, t):
                d = t.encode()
                self.send_response(statut); self.send_header("content-length", str(len(d))); self.end_headers(); self.wfile.write(d)

            def do_GET(self):
                box.demandes.append("GET " + self.path)
                self._rendre(200, box.xml or f'<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:device-1-0"><device><serviceList><service><serviceType>{SERVICE}</serviceType>'
                                             f'<controlURL>{box.controle}</controlURL></service></serviceList></device></root>')

            def do_POST(self):
                t = self.rfile.read(int(self.headers["content-length"])).decode()
                self._rendre(*box._soap(self.headers["SOAPAction"].strip('"').split("#")[1], dict(re.findall(r"<(New\w+)>([^<]*)</", t))))

            def log_message(self, *a):
                pass
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def _udp(self, repondre):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0))

        def boucle():
            while True:
                try:
                    m, de = s.recvfrom(2048)
                except ConnectionResetError:
                    continue
                except OSError:
                    return
                for r in repondre(m, de) or []:
                    try:
                        s.sendto(r, de)
                    except OSError:   # la fausse box vient d'être éteinte
                        return
        threading.Thread(target=boucle, daemon=True).start()
        return s

    def _pmp(self, m, de):
        if m[0] == 0 and "natpmp" in self.parle:
            if m[1] == 0:
                return [struct.pack("!BBHI", 0, 128, 0, 1) + socket.inet_aton(self.externe)]
            _, _, _, i, e, d = struct.unpack("!BBHHHI", m)
            if self.refuse:
                return [struct.pack("!BBHIHHI", 0, 129, 2, 1, i, 0, 0)]
            self._noter(e or None, de[0], i, d)
            return [struct.pack("!BBHIHHI", 0, 129, 0, 1, i, e, d)]
        if m[0] == 2 and "pcp" in self.parle:
            duree = struct.unpack("!I", m[4:8])[0]
            tete = struct.pack("!BBBBII12x", 2, 128 | m[1], 0, 0, duree, 1)
            if m[1] == 0:
                return [tete]
            i, e = struct.unpack("!HH", m[40:44])
            self._noter(e or None, de[0], i, duree)
            fin = struct.pack("!HH", i, e) + ipaddress.IPv6Address(f"::ffff:{self.externe}").packed
            # d'abord une réponse à la question d'un autre (nonce étranger) : elle doit être ignorée
            return [tete + b"\0" * 12 + m[36:40] + struct.pack("!HH", i, 6666) + fin[4:], tete + m[24:40] + fin]
        return None

    def _noter(self, e, client, i, duree):
        if duree:
            self.ouverts[e] = (client, i, duree)
        else:
            self.ouverts = {k: v for k, v in self.ouverts.items() if v[:2] != (client, i)}

    def _ssdp(self, m, _de):
        if "upnp" in self.parle and b"M-SEARCH" in m:
            return [f"HTTP/1.1 200 OK\r\nST: x\r\nLOCATION: {self.lieu or f'http://127.0.0.1:{self.http.server_port}/desc.xml'}\r\n\r\n".encode()]
        return None

    def _soap(self, action, a):
        self.demandes.append(action)
        ok = lambda t="": (200, f'<s:Envelope xmlns:s="x"><s:Body><u:{action}Response xmlns:u="{SERVICE}">{t}</u:{action}Response></s:Body></s:Envelope>')  # noqa: E731
        non = lambda c: (500, f'<s:Envelope xmlns:s="x"><s:Body><s:Fault><detail><UPnPError><errorCode>{c}</errorCode></UPnPError></detail></s:Fault></s:Body></s:Envelope>')  # noqa: E731
        port = int(a.get("NewExternalPort") or 0)
        if action == "GetExternalIPAddress":
            return ok(f"<NewExternalIPAddress>{self.externe}</NewExternalIPAddress>")
        if action == "GetSpecificPortMappingEntry":
            return ok(f"<NewInternalClient>{self.ouverts[port][0]}</NewInternalClient>") if port in self.ouverts else non(714)
        if action == "DeletePortMapping":
            return ok() if self.ouverts.pop(port, None) else non(714)
        if self.refuse:
            return non(606)
        if self.sans_duree and a["NewLeaseDuration"] != "0":
            return non(725)
        self.ouverts[port] = (a["NewInternalClient"], int(a["NewInternalPort"]), int(a["NewLeaseDuration"]))
        return ok()

    def brancher(self, monkeypatch):
        """Seydam prend cette box pour la sienne ; aucune adresse réelle n'est plus jointe."""
        from seydam import portail
        monkeypatch.setattr(portail, "passerelle", lambda: "127.0.0.1")
        monkeypatch.setattr(portail, "ipv6", lambda: None)
        monkeypatch.setattr(portail, "PORT_PMP", self.pmp.getsockname()[1])
        monkeypatch.setattr(portail, "PORT_SSDP", self.ssdp.getsockname()[1])
        monkeypatch.setattr(portail, "GROUPE", self.ssdp.getsockname())
        monkeypatch.setattr(portail, "ESSAIS_PMP", (0.3,)); monkeypatch.setattr(portail, "ATTENTE_SSDP", 0.6)
        return self

    def fermer(self):
        self.pmp.close(); self.ssdp.close(); self.http.shutdown(); self.http.server_close()
