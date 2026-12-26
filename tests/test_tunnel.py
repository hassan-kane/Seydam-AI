"""Accès hors de chez soi, cas général : ouverture du port par la box (simulée), tunnel, appareils, droits.

L'essai réel (wireproxy de chaque côté, en boucle locale) demande le composant : SEYDAM_ESSAI_TUNNEL=1 le télécharge, ou
SEYDAM_ESSAI_TUNNEL=<chemin> prend celui-là. Sous Windows, le programme officiel écoute sur toutes les cartes, ce qui fait apparaître
la question du pare-feu : ne pas le lancer sur un poste personnel."""
import asyncio
import base64
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from fausse_box import Box  # noqa: E402

from seydam import auth, auth_web, config, dehors, errors, portail, server, telephone, tunnel  # noqa: E402

CLE = base64.b64encode(b"k" * 32).decode()
REGLAGE = (f"\ufeff[Interface]\r\nPrivateKey = {CLE}\r\nAddress = 192.168.178.201/24, fd00::2/64\r\nDNS = 192.168.178.1\r\n\r\n[Peer]\r\nPublicKey = {CLE}\r\n"
           f"PresharedKey = {CLE}\r\nAllowedIPs = 192.168.178.0/24,0.0.0.0/0\r\nEndpoint = maison.exemple.fr:51820\r\nPersistentKeepalive = 25\r\n")


@pytest.fixture()
def box(monkeypatch):
    faites = []

    def creer(*parle, **k):
        faites.append(Box(*parle, **k).brancher(monkeypatch))
        return faites[-1]
    monkeypatch.setattr(portail, "publique", lambda ip: ip == "203.0.113.7")      # adresse de documentation, prise ici pour une vraie
    yield creer
    for b in faites:
        b.fermer()


class FauxProc:
    def __init__(self):
        self.fini = None

    def poll(self):
        return self.fini

    def terminate(self):
        self.fini = 0
    kill = terminate

    def wait(self, _=None):
        return 0


@pytest.fixture()
def seul(monkeypatch, tmp_path):
    """Seydam sans vrai tunnel : le programme et la porte sont remplacés, la configuration qu'ils recevraient est gardée."""
    monkeypatch.setattr(tunnel.P, "home", tmp_path)
    confs = []

    def lancer(d):
        if not tunnel._VIF.get("proc") and (d["voie"] == "relais" or d["appareils"]):
            confs.append(tunnel._conf(d, 5555)); tunnel._VIF.update(proc=FauxProc(), info=1)
    monkeypatch.setattr(tunnel, "_lancer", lancer)
    monkeypatch.setattr(tunnel, "_mesures", lambda _i: {})
    monkeypatch.setattr(tunnel, "installer", lambda: None)
    monkeypatch.setattr(tunnel.auth, "needs_setup", lambda: False)
    yield confs
    tunnel.arreter()


# ── La box ouvre le port ──────────────────────────────────────────────────────
@pytest.mark.parametrize("p", ["natpmp", "pcp", "upnp"])
def test_ouvrir_renouveler_fermer(box, p):
    b = box(p)
    r = portail.sonder("127.0.0.1")
    assert r["methode"] == p and not b.ouverts                                     # constater n'ouvre rien
    o = portail.ouvrir(r, 21000, 21000)
    assert o["port"] == 21000 and o["duree"] and o["adresse"] == "203.0.113.7" and b.ouverts[21000][:2] == ("127.0.0.1", 21000)
    assert portail.ouvrir(r, 21000, 21000)["port"] == 21000 and len(b.ouverts) == 1
    portail.fermer(r, 21000, 21000)
    assert not b.ouverts


def test_upnp_ne_prend_pas_le_port_dun_autre(box):
    b = box("upnp")
    b.ouverts[21000] = ("192.168.1.9", 21000, 0)
    r = portail.sonder("127.0.0.1")
    o = portail.ouvrir(r, 21000, 21000)
    assert o["port"] != 21000 and b.ouverts[21000][0] == "192.168.1.9"
    portail.fermer(r, 21000, 21000)
    assert 21000 in b.ouverts


def test_upnp_sans_duree_et_refus(box):
    b = box("upnp"); b.sans_duree = True
    r = portail.sonder("127.0.0.1")
    assert portail.ouvrir(r, 21000, 21000)["port"] == 21000 and b.ouverts[21000][2] == 0
    b.refuse = True
    with pytest.raises(portail.PortailError, match="refusé"):
        portail.ouvrir(r, 21001, 21001)
    n = box("natpmp"); n.refuse = True
    with pytest.raises(portail.PortailError, match="refusé"):
        portail.ouvrir(portail.sonder("127.0.0.1"), 21000, 21000)


@pytest.mark.parametrize("lieu", ["http://192.168.1.50:80/d.xml", "http://exemple.fr/d.xml", "https://127.0.0.1/d.xml", "http://127.0.0.1@exemple.fr/", "file:///etc/passwd", "http://127.0.0.1:x/"])
def test_description_ailleurs_refusee(box, monkeypatch, lieu):
    b = box("upnp"); b.lieu = lieu
    monkeypatch.setattr(portail.httpx, "Client", lambda **_k: pytest.fail("une adresse inattendue a été appelée"))
    assert portail.sonder("127.0.0.1") is None


def test_commande_ailleurs_et_xml_piege(box):
    b = box("upnp"); b.controle = "http://192.168.1.50/ctl"
    assert portail.sonder("127.0.0.1") is None and b.demandes == ["GET /desc.xml"]
    for x in ('<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>', "pas du xml", "<a>" + "b" * portail.MAX_XML + "</a>"):
        b.xml = x
        assert portail.sonder("127.0.0.1") is None


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS n'a que 127.0.0.1")
def test_reponse_dun_autre_appareil_ignoree(box, monkeypatch):
    b = box()
    autre = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); autre.bind(("127.0.0.2", 0))

    def usurper(_m, de):
        autre.sendto(f"HTTP/1.1 200 OK\r\nLOCATION: http://127.0.0.1:{b.http.server_port}/desc.xml\r\n\r\n".encode(), de)
    b._ssdp = usurper
    s = b._udp(usurper)
    monkeypatch.setattr(portail, "GROUPE", s.getsockname())
    assert portail.sonder("127.0.0.1") is None and b.demandes == []
    s.close(); autre.close()


def test_adresses_publiques():
    for ip in ("192.168.1.4", "10.0.0.1", "100.64.3.2", "172.20.1.1", "127.0.0.1", "169.254.1.1", "fe80::1", "fd00::1", "", None, "x"):
        assert not portail.publique(ip)
    assert portail.publique("8.8.8.8") and portail.publique("2606:4700::1111")


# ── Constater, conseiller ─────────────────────────────────────────────────────
def test_conseil_selon_le_reseau(box, monkeypatch):
    box("upnp")
    v = tunnel.verifier()
    assert v["voie"] == "auto" and v["ouvre"] and v["libre"]
    box("natpmp", externe="100.64.0.9")
    v = tunnel.verifier()
    assert v["voie"] == "relais" and v["libre"] is False                           # adresse partagée : rien ne peut entrer
    monkeypatch.setattr(portail, "ipv6", lambda: "2606:4700::9")
    assert tunnel.verifier()["voie"] == "ipv6"
    box()
    assert tunnel.verifier()["voie"] == "main"
    monkeypatch.setattr(portail, "passerelle", lambda: None)
    monkeypatch.setattr(auth_web, "adresse_principale", lambda: "192.168.1.3")
    assert tunnel.verifier()["voie"] == "relais"
    monkeypatch.setattr(auth_web, "adresse_principale", lambda: "203.0.113.7")
    assert tunnel.verifier()["voie"] == "main"


def test_rien_sans_demande(seul, monkeypatch, tmp_path):
    """Lire l'état et démarrer Seydam n'interrogent ni la box ni la Freebox."""
    for m, f in ((portail, "passerelle"), (portail, "sonder"), (portail, "ipv6"), (dehors, "decouvrir")):
        monkeypatch.setattr(m, f, lambda *a: pytest.fail("réseau interrogé sans demande"))
    e = tunnel.etat()
    assert not e["actif"] and e["voie"] is None and not e["appareils"] and not (tmp_path / "tunnel.json").exists()
    tunnel.brancher(None)
    assert not tunnel._VIF


# ── Tunnel et appareils ───────────────────────────────────────────────────────
def test_appareils(box, seul, tmp_path):
    b = box("natpmp")
    with pytest.raises(dehors.DehorsError, match="Ouvre d'abord"):
        tunnel.ajouter("x")
    tunnel.ouvrir("auto")
    r = tunnel.ajouter("Téléphone d'Awa")
    d = json.loads((tmp_path / "tunnel.json").read_text("utf-8"))
    x = tunnel.lire_reglage(r["texte"])
    assert x["bout"] == f"203.0.113.7:{d['port']}" and x["permis"] == [f"{d['reseau']}.1/32"] and "\nDNS" not in r["texte"]      # une clé au hasard peut contenir ces lettres
    assert x["cle"] not in json.dumps(d) and d["cle"] not in r["texte"]            # la clé de l'appareil n'est pas gardée, celle de Seydam ne sort pas
    assert list(b.ouverts) == [d["port"]] and r["svg"].startswith("<svg")
    r2 = tunnel.ajouter("Tablette")
    a, t = json.loads((tmp_path / "tunnel.json").read_text("utf-8"))["appareils"]
    assert a["ip"] != t["ip"] and a["pub"] != t["pub"] and a["psk"] != t["psk"] and seul[-1].count("[Peer]") == 2
    assert f"AllowedIPs = {a['ip']}/32" in seul[-1] and "Target = 127.0.0.1:5555" in seul[-1] and seul[-1].count("[TCPServerTunnel]") == 1
    tunnel.refaire(a["id"])
    assert a["pub"] not in seul[-1] and t["pub"] in seul[-1]                        # nouvelle clé : l'ancienne ne vaut plus rien
    assert tunnel.retirer(r2["id"]) == "Tablette" and t["pub"] not in seul[-1]
    with pytest.raises(dehors.DehorsError, match="n'existe plus"):
        tunnel.retirer(r2["id"])
    b.externe = "203.0.113.7"
    tunnel.basculer(False)
    assert not b.ouverts and not tunnel._VIF and not tunnel.etat()["actif"]
    tunnel.oublier()
    assert not (tmp_path / "tunnel.json").exists()


def test_adresse_changee_signalee(box, seul, monkeypatch):
    b = box("natpmp")
    tunnel.ouvrir("auto"); tunnel.ajouter("x")
    assert not tunnel.etat()["appareils"][0]["perime"]
    monkeypatch.setattr(portail, "publique", lambda ip: True)
    b.externe = "203.0.113.99"
    d = tunnel._charger(); tunnel._port(d); tunnel._garder(d)
    assert tunnel.etat()["appareils"][0]["perime"]


def test_adresse_partagee_rien_ne_reste_ouvert(box, seul, tmp_path):
    b = box("natpmp", externe="100.64.0.9")
    with pytest.raises(dehors.DehorsError, match="partagée"):
        tunnel.ouvrir("auto")
    assert not b.ouverts and not tunnel._VIF and not (tmp_path / "tunnel.json").exists()


@pytest.mark.parametrize("a,m", [("192.168.1.2", "chez toi"), ("maison.local", "chez toi"), ("127.0.0.1", "chez toi"), ("", "illisible"), ("a b", "illisible"),
                                 ("x.fr\nPostUp = y", "illisible"), ("https://x.fr", "illisible"), ("1.2.3", "illisible")])
def test_adresse_a_la_main(seul, a, m):
    with pytest.raises(dehors.DehorsError, match=m):
        tunnel.ouvrir("main", a)
    assert not tunnel.etat()["actif"]


def test_ouvert_a_la_main(seul):
    for p in ("80", "70000", "x", "-1"):
        with pytest.raises(dehors.DehorsError, match="1024"):
            tunnel.ouvrir("main", "Maison.Exemple.fr", p)
    tunnel.ouvrir("main", "Maison.Exemple.fr", "41000")
    assert "Endpoint = maison.exemple.fr:41000" in tunnel.ajouter("x")["texte"] and "ListenPort = 41000" in seul[-1]


def test_relais(seul):
    tunnel.relier(REGLAGE)
    assert "Endpoint = maison.exemple.fr:51820" in seul[-1] and "ListenPort = 41000" not in seul[-1] and "DNS" not in seul[-1]
    e = tunnel.etat()
    assert e["relais"]["serveur"] == "maison.exemple.fr:51820" and e["lien"].startswith("https://192.168.178.201:") and CLE not in json.dumps(e)
    with pytest.raises(dehors.DehorsError, match="Ouvre d'abord"):
        tunnel.ajouter("x")


@pytest.mark.parametrize("avant,apres", [(CLE, "abc"), ("maison.exemple.fr:51820", "x"), ("maison.exemple.fr:51820", "a b:1"), ("192.168.178.201/24", "x"),
                                         ("[Peer]", "[Autre]"), ("[Peer]", f"[Peer]\nPublicKey = {CLE}\n[Peer]"), ("51820", "99999"), ("0.0.0.0/0", "0.0.0.0/99")])
def test_reglage_refuse(avant, apres):
    with pytest.raises(dehors.DehorsError, match="illisible"):
        tunnel.lire_reglage(REGLAGE.replace(avant, apres))


def test_importer_le_reglage_dune_box(seul, monkeypatch, tmp_path):
    monkeypatch.setattr(dehors, "_adresse", lambda: None)
    with pytest.raises(dehors.DehorsError, match="réseau"):
        tunnel.importer(REGLAGE)
    monkeypatch.setattr(dehors, "_adresse", lambda: "https://192.168.178.20:8090")
    monkeypatch.setattr(dehors, "_ici", lambda: "192.168.178.20")
    r = tunnel.importer(REGLAGE)
    assert tunnel.lire_reglage(r["texte"])["permis"] == ["192.168.178.20/32"] and "DNS" not in r["texte"]
    assert not list(tmp_path.iterdir())                                            # rien n'est gardé


# ── Droits ────────────────────────────────────────────────────────────────────
ROUTES = [("GET", "/api/dehors"), ("POST", "/api/dehors/verifier"), ("POST", "/api/dehors/tunnel"), ("PUT", "/api/dehors/tunnel"), ("DELETE", "/api/dehors/tunnel"),
          ("POST", "/api/dehors/relais"), ("POST", "/api/dehors/importer"), ("POST", "/api/dehors/appareils"), ("POST", "/api/dehors/appareils/x/code"),
          ("DELETE", "/api/dehors/appareils/x"), ("GET", "/api/dehors/freebox")]


@pytest.fixture()
def comptes(monkeypatch, tmp_path):
    monkeypatch.setattr(auth.P, "home", tmp_path)
    return auth.create_user("awa", "Mot-de-passe-long-1", "admin")


def test_administrateur_seulement(comptes, monkeypatch):
    for f in ("verifier", "ouvrir", "basculer", "oublier", "relier", "importer", "ajouter", "refaire", "retirer", "etat"):
        monkeypatch.setattr(tunnel, f, lambda *a: pytest.fail("atteint sans droit"))
    jeton = auth.create_session(auth.create_user("ben", "Mot-de-passe-long-2", "membre")["id"], "127.0.0.1", "", "test")
    with TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555), cookies={auth_web.COOKIE: jeton}) as c:
        for m, u in ROUTES:
            assert c.request(m, u, headers={"Origin": "http://localhost"}).status_code == 403, (m, u)
    with TestClient(server.app, base_url="http://localhost", client=("192.168.1.9", 5555)) as c:
        for m, u in ROUTES:
            assert c.request(m, u).status_code in (401, 421), (m, u)


def test_codes_des_messages():
    for m in (portail.MUETTE, portail.REFUS, tunnel.ILLISIBLE):
        assert (errors.classify(m)[0] or "").startswith("tunnel.")
    import re
    src = Path(tunnel.__file__).read_text("utf-8")
    for m in re.findall(r'DehorsError\("([^"]+)"\)', src):
        assert errors.classify(m)[0], m


# ── La porte : tout ce qui sort du tunnel vient de loin ───────────────────────
@pytest.fixture()
def seydam(comptes, monkeypatch):
    """Vrai serveur, limité à cet ordinateur, dans un fil."""
    monkeypatch.setitem(auth.LISTEN, "host", "127.0.0.1"); monkeypatch.setitem(auth.LISTEN, "proxy", False)
    monkeypatch.setattr(auth_web, "local_addresses", lambda: [])
    p = config.load; monkeypatch.setattr(tunnel.config, "load", lambda: {**p(), "server": {**p()["server"], "port": 8090}})
    s = server._Serveur(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="warning", timeout_graceful_shutdown=2))
    s.capture_signals = lambda: __import__("contextlib").nullcontext()
    f = threading.Thread(target=lambda: asyncio.run(s.serve()), daemon=True); f.start()
    while not s.started:
        time.sleep(0.02)
    yield s.servers[0].sockets[0].getsockname()[1]
    s.should_exit = True; f.join(15)
    assert not f.is_alive() and not tunnel._VIF


def _connexion_exigee(c: httpx.Client, base: str):
    assert c.get(f"{base}/api/status").status_code == 401                          # un seul compte et connexion automatique : elle ne vaut pas ici
    assert c.get(f"{base}/api/status", headers={"X-Forwarded-For": "127.0.0.1", "X-Real-IP": "127.0.0.1"}).status_code == 401
    assert c.post(f"{base}/api/auth/setup", json={"name": "pirate", "password": "Mot-de-passe-long-3"}).status_code in (403, 409)
    assert c.get(f"{base}/", follow_redirects=False).headers["location"] == "/login"
    r = c.post(f"{base}/api/auth/login", json={"name": "awa", "password": "Mot-de-passe-long-1"})
    assert r.status_code == 200 and "secure" in r.headers["set-cookie"].lower()
    e = c.get(f"{base}/api/status").json()
    assert e["user"]["name"] == "awa" and e["clientLocal"] is False


def test_la_porte_exige_la_connexion(seydam):
    s, fil, port = tunnel._ouvrir_porte("10.99.3.1")
    try:
        with httpx.Client(verify=False, trust_env=False) as c:
            assert c.get(f"https://127.0.0.1:{port}/login").status_code == 421      # autre nom que l'adresse du tunnel
            c.headers["Host"] = "10.99.3.1:8090"
            _connexion_exigee(c, f"https://127.0.0.1:{port}")
    finally:
        s.should_exit = True; fil.result(10)


# ── Essai réel, client et serveur WireGuard en boucle locale ──────────────────
ESSAI = os.environ.get("SEYDAM_ESSAI_TUNNEL")


def _libre(genre=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, genre) as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


class Telephone:
    """Un appareil : wireproxy avec le réglage donné, et des prises locales vers des ports de Seydam dans le tunnel."""

    def __init__(self, exe, dossier, reglage, hote, ports=(8090,)):
        self.ports = {p: _libre() for p in ports}
        f = dossier / f"tel-{time.time_ns()}.conf"
        f.write_text(reglage + "".join(f"\n[TCPClientTunnel]\nBindAddress = 127.0.0.1:{l}\nTarget = {hote}:{p}\n" for p, l in self.ports.items()), "utf-8")
        self.p = subprocess.Popen([str(exe), "-s", "-c", str(f)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def repond(self, port=8090, delai=15.0):
        fin, c = time.monotonic() + delai, ssl._create_unverified_context()
        while time.monotonic() < fin:
            try:
                with socket.create_connection(("127.0.0.1", self.ports[port]), 2) as s:
                    s.settimeout(3)
                    with c.wrap_socket(s) as t:
                        return bool(t.version())
            except OSError:
                time.sleep(0.2)
        return False

    def fermer(self):
        self.p.kill(); self.p.wait()


@pytest.fixture()
def exe(comptes, tmp_path):
    if ESSAI == "1":
        tunnel.installer()
    else:
        tunnel._exe().parent.mkdir(parents=True); shutil.copy2(ESSAI, tunnel._exe())
    return tunnel._exe()


@pytest.mark.skipif(not ESSAI, reason="essai réel : SEYDAM_ESSAI_TUNNEL")
def test_essai_reel(exe, seydam, box, monkeypatch, tmp_path):
    b = box("natpmp", externe="127.0.0.1")
    monkeypatch.setattr(portail, "publique", lambda ip: ip == "127.0.0.1")
    tunnel.ouvrir("auto")
    r = tunnel.ajouter("Téléphone"); autre = tunnel.ajouter("Tablette")
    assert not list((tmp_path / "tunnel").glob("*.conf"))                          # les clés ne restent pas dans un second fichier
    hote = tunnel._hote(tunnel._charger())
    porte = tunnel._VIF["porte"].servers[0].sockets[0].getsockname()[1]
    tel = Telephone(exe, tmp_path, r["texte"], hote, (8090, seydam, porte, 22))
    voleur = Telephone(exe, tmp_path, r["texte"].replace(tunnel.lire_reglage(r["texte"])["cle"], tunnel._paire()[0]), hote)
    try:
        assert tel.repond()
        with httpx.Client(verify=False, trust_env=False, headers={"Host": f"{hote}:8090"}, timeout=10) as c:
            _connexion_exigee(c, f"https://127.0.0.1:{tel.ports[8090]}")
            assert len(c.get(f"https://127.0.0.1:{tel.ports[8090]}/ui/app.js").content) > 100_000
        assert not any(tel.repond(p, 2) for p in (seydam, porte, 22))               # rien d'autre que le port de Seydam
        assert not voleur.repond(delai=4)                                          # clé inconnue : pas de réponse
        e = {a["nom"]: a for a in tunnel.etat()["appareils"]}
        assert e["Téléphone"]["connecte"] and not e["Tablette"]["connecte"]
        tunnel.retirer(r["id"])
        assert not tel.repond(delai=8)                                             # retiré : plus d'accès
        tab = Telephone(exe, tmp_path, autre["texte"], hote)
        assert tab.repond(); tab.fermer()                                          # les autres gardent le leur
        proc = tunnel._VIF["proc"]
        tunnel.basculer(False)
        assert proc.poll() is not None and not b.ouverts
    finally:
        tel.fermer(); voleur.fermer()


@pytest.mark.skipif(not ESSAI, reason="essai réel : SEYDAM_ESSAI_TUNNEL")
def test_essai_reel_relais(exe, seydam, tmp_path):
    """Seydam sort vers un serveur WireGuard : ici, l'autre bout écoute et ouvre Seydam."""
    (ks, ps), (kc, pc), port = tunnel._paire(), tunnel._paire(), _libre(socket.SOCK_DGRAM)
    serveur = Telephone(exe, tmp_path, f"[Interface]\nPrivateKey = {ks}\nAddress = 10.88.0.1/32\nListenPort = {port}\n\n[Peer]\nPublicKey = {pc}\nAllowedIPs = 10.88.0.2/32\n", "10.88.0.2")
    try:
        tunnel.relier(f"[Interface]\nPrivateKey = {kc}\nAddress = 10.88.0.2/32\n[Peer]\nPublicKey = {ps}\nEndpoint = 127.0.0.1:{port}\nAllowedIPs = 10.88.0.0/24\n")
        assert serveur.repond(delai=20) and tunnel.etat()["relais"]["connecte"]
        with httpx.Client(verify=False, trust_env=False, headers={"Host": "10.88.0.2:8090"}, timeout=10) as c:
            _connexion_exigee(c, f"https://127.0.0.1:{serveur.ports[8090]}")
    finally:
        serveur.fermer()


@pytest.mark.skipif(not ESSAI, reason="essai réel : SEYDAM_ESSAI_TUNNEL")
def test_configuration_lue_par_le_programme(exe, tmp_path):
    d = {**tunnel._neuf(), "voie": "main", "appareils": [{"pub": CLE, "psk": CLE, "ip": "10.99.0.2"}]}
    for i, t in enumerate((tunnel._conf(d, 5555), tunnel._conf({**d, "voie": "relais", "relais": tunnel.lire_reglage(REGLAGE.replace("maison.exemple.fr", "203.0.113.7"))}, 5555))):
        f = tmp_path / f"{i}.conf"; f.write_text(t, "utf-8")
        assert "Config OK" in subprocess.run([str(exe), "-n", "-c", str(f)], capture_output=True, text=True).stdout


def test_composants_epingles():
    assert all(len(h) == 64 and n.startswith("wireproxy_") for n, h in tunnel.COMPOSANTS.values()) and telephone and tunnel.SOURCE.startswith("https://github.com/")
