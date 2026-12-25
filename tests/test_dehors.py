"""Accès hors de chez soi : liaison, droits, accès WireGuard et réglage du téléphone, avec une fausse Freebox."""
import configparser
import datetime
import json
import ssl
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from fausse_freebox import CLE, servir  # noqa: E402

from seydam import auth, conscience, dehors, errors, server  # noqa: E402


@pytest.fixture()
def box(monkeypatch, tmp_path):
    monkeypatch.setattr(dehors.P, "home", tmp_path)
    s, b = servir()
    monkeypatch.setattr(dehors, "BASE", f"http://127.0.0.1:{s.server_port}")
    monkeypatch.setattr(dehors.telephone, "adresses", lambda: ["192.168.1.146", "172.20.0.1"])
    monkeypatch.setattr(dehors, "_ouvert", lambda: True)
    dehors._DEMANDE.clear()
    yield b
    dehors._DEMANDE.clear()
    s.shutdown(); s.server_close()


@pytest.fixture()
def liee(box):
    dehors.relier()
    box.statut, box.droit = "granted", True
    assert dehors.etat()["liee"]
    return box


def lire(t):
    p = configparser.ConfigParser(delimiters=("=",)); p.optionxform = str; p.read_string(t)
    return p


def test_liaison_pas_a_pas(box, tmp_path):
    e = dehors.etat()
    assert e["box"]["nom"].startswith("Freebox") and not e["liee"] and e["demande"] is None
    dehors.relier()
    assert dehors.etat()["demande"] == "attente" and not (tmp_path / "dehors.json").exists()   # rien n'est gardé avant l'accord
    box.statut = "granted"
    e = dehors.etat()
    assert e["liee"] and e["demande"] is None and e["droit"] is False and not e["actif"]
    assert json.loads((tmp_path / "dehors.json").read_text())["jeton"] == box.jeton
    with pytest.raises(dehors.DehorsError, match="droit de modifier"):
        dehors.ajouter("téléphone")
    assert box.ecrits == [] and not box.sessions      # rien changé, et chaque session refermée


@pytest.mark.parametrize("statut,rendu", [("denied", "refus"), ("timeout", "delai"), ("unknown", "refus")])
def test_refus_sur_la_box(box, statut, rendu, tmp_path):
    dehors.relier(); box.statut = statut
    e = dehors.etat()
    assert e["demande"] == rendu and not e["liee"] and not (tmp_path / "dehors.json").exists()


def test_ajout_dun_telephone(liee, tmp_path):
    r = dehors.ajouter("Téléphone d'Awa")
    assert r["login"] == "seydam-telephone-d-awa" and r["svg"].startswith("<svg") and liee.conf["enabled"] and liee.conf["port"] == 51820
    c = lire(r["texte"])
    assert c["Peer"]["AllowedIPs"] == "192.168.1.146/32" and "DNS" not in c["Interface"]       # seul Seydam passe par la maison
    assert c["Interface"]["Address"] == "192.168.27.67/32" and c["Peer"]["Endpoint"] == "203.0.113.7:51820" and c["Peer"]["PersistentKeepalive"] == "25"
    assert CLE not in (tmp_path / "dehors.json").read_text()
    assert dehors.ajouter("Téléphone d'Awa")["login"] == "seydam-telephone-d-awa-2"
    liee.connexions = [{"user": r["login"], "authenticated": True, "auth_time": 1766000000}]
    e = dehors.etat()
    assert [a["connecte"] for a in e["acces"]] == [True, False] and e["autres"] == 1 and "tablette" not in json.dumps(e)
    assert dehors.montrer(r["login"])["texte"] == r["texte"]
    dehors.retirer(r["login"])
    assert {u["login"] for u in liee.comptes} == {"tablette", "ancien", "seydam-telephone-d-awa-2"}


@pytest.mark.parametrize("login", ["tablette", "ancien", "seydam-", "seydam-../ancien", "seydam-x/../../wireguard", ""])
def test_ne_touche_pas_aux_autres_acces(liee, login):
    for f in (dehors.retirer, dehors.montrer):
        with pytest.raises(dehors.DehorsError, match="pas été créé par Seydam"):
            f(login)
    assert liee.ecrits == []


def test_ajout_rate_ne_laisse_rien(liee):
    liee.telecharge = False
    with pytest.raises(dehors.DehorsError):
        dehors.ajouter("x")
    assert len(liee.comptes) == 2


def test_adresse_internet_partagee(liee):
    liee.conf.update(min_port=32768, max_port=49151)
    dehors.ajouter("x")
    assert 32768 <= liee.conf["port"] <= 49151 and dehors.etat()["partagee"]


def test_plus_de_place(liee):
    liee.conf.update(ip_end="192.168.27.66")
    with pytest.raises(dehors.DehorsError, match="plus de place"):
        dehors.ajouter("x")


def test_adresse_fixe(liee):
    assert dehors.etat()["fixe"] is False
    dehors.fixer(); dehors.fixer()
    assert [(f["ip"], f["mac"]) for f in liee.fixes] == [("192.168.1.146", "02:00:00:00:00:01")] and dehors.etat()["fixe"] is True


def test_autorisation_retiree_ou_autre_box(liee):
    liee.uid = "autre"
    assert dehors.etat()["erreur"]["code"] == "autre_box"
    liee.uid, liee.statut = "abc123", "denied"
    e = dehors.etat()["erreur"]
    assert e["code"] == "invalid_token" and e["msgCode"] == "dehors.revoquee"


def test_reglage_illisible():
    for t in ("", "bonjour", "[Interface]\nPrivateKey = a\n", "[Interface]\nPrivateKey = a\n[Peer]\nPublicKey = b\n"):
        with pytest.raises(dehors.DehorsError, match="illisible"):
            dehors.reduire(t, "192.168.1.2")


def test_une_fausse_box_est_refusee(monkeypatch, tmp_path):
    """Certificat valable en apparence, mais pas signé par Free : aucune demande ne lui est envoyée."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    k, nom, t = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")]), datetime.datetime.now(datetime.timezone.utc)
    cert = x509.CertificateBuilder().subject_name(nom).issuer_name(nom).public_key(k.public_key()).serial_number(1).not_valid_before(t).not_valid_after(
        t + datetime.timedelta(days=1)).add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False).sign(k, hashes.SHA256())
    f = tmp_path / "c.pem"
    f.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    vus = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            vus.append(self.path)
    s = HTTPServer(("127.0.0.1", 0), H); c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(f)
    s.socket = c.wrap_socket(s.socket, server_side=True); s.handle_error = lambda *a: None
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(dehors, "BASE", f"https://localhost:{s.server_port}")
    assert dehors.decouvrir() is None and vus == []
    s.shutdown(); s.server_close()
    x = ssl.create_default_context(cafile=str(dehors.RACINES)).get_ca_certs()
    assert {dict(p[0] for p in c["subject"])["commonName"] for c in x} == {"Freebox ECC Root CA", "Freebox Root CA"}


def test_routes(liee, tmp_path):
    with TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555)) as c:
        o = {"Origin": "http://localhost"}
        r = c.post("/api/dehors/freebox/acces", json={"nom": "Mobile"}, headers=o)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store" and r.json()["etat"]["acces"][0]["nom"] == "mobile"
        assert c.put("/api/dehors/freebox", json={"actif": False}, headers=o).json()["actif"] is False
        assert c.delete("/api/dehors/freebox/acces/tablette", headers=o).status_code == 400
        assert c.get("/api/dehors/freebox", headers={"Authorization": "Bearer sk-seydam-x"}).status_code in (401, 403)
        r = c.delete("/api/dehors/freebox/relier", headers=o).json()
        assert r["liee"] is False and len(liee.comptes) == 3
    journal = (dehors.P.logs / "audit.log").read_text("utf-8")
    assert "dehors_acces_ajoute" in journal and CLE not in journal and CLE not in "".join(f.read_text("utf-8", "replace") for f in tmp_path.glob("*.json"))


def test_qr_codes_entiers():
    """Un QR code sans viewBox garde sa taille propre et se fait rogner par la page : il devient illisible."""
    from seydam import telephone
    source = Path(auth.__file__).read_text("utf-8")
    for svg in (telephone._svg("court"), telephone._svg("long " * 60)):
        entete = svg[:svg.index(">")]
        assert "viewBox" in entete and " width=" not in entete
    assert source.count("segno.make(") == source.count("omitsize=True") == 1


def test_messages_et_droits():
    from seydam import auth_web
    assert auth_web.rule_for("/api/dehors/freebox/acces", "GET") == ("reglages.admin",)
    for m in dehors.MESSAGES.values():
        assert (errors.classify(m)[0] or "").startswith("dehors.")
    assert "dehors" in {c[0] for c in conscience.CAPACITES}


def test_nom_de_la_machine_sans_reponse(monkeypatch):
    """Sur certains Mac, traduire le nom de la machine bloque plus de 30 s : l'adresse utile reste donnée tout de suite."""
    import time

    from seydam import auth_web, telephone
    monkeypatch.setattr(auth_web, "_NOMS", {"fil": None, "adresses": []})
    monkeypatch.setattr(auth_web, "DELAI_NOM", 0.2)
    monkeypatch.setattr(auth_web, "adresse_principale", lambda: "192.168.1.20")
    appels = []
    monkeypatch.setattr(auth_web.socket, "getaddrinfo", lambda *a, **k: (appels.append(1), time.sleep(2), [])[2])
    t = time.monotonic()
    assert telephone.adresses() == ["192.168.1.20"] == auth_web.local_addresses()
    assert time.monotonic() - t < 1.5 and len(appels) == 1
