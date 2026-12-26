"""Nom « ordinateur.local » et certificat reconnu par le téléphone : clés d'accès, sans rien changer aux adresses chiffrées."""
import socket
import ssl
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_ecoute import https  # noqa: E402,F401
from test_telephone import _pc, _tel, app, home  # noqa: E402,F401


@pytest.fixture(autouse=True)
def machine(monkeypatch):
    from seydam import nomlocal
    nomlocal._CTX.clear()
    monkeypatch.setattr(nomlocal.socket, "gethostname", lambda: "Atelier-PC")


def _vu(port, nom, ctx=None):
    """Certificat présenté par le serveur quand on demande ce nom."""
    if not ctx:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection(("127.0.0.1", port), timeout=10) as s, ctx.wrap_socket(s, server_hostname=nom) as t:
        return t.getpeercert(True)


def test_certificat_choisi_selon_le_nom_sans_redemarrer(https):
    from seydam import auth_web, nomlocal
    habituel = ssl.PEM_cert_to_DER_cert((auth_web.P.home / "tls" / "cert.pem").read_text())
    assert _vu(https, "atelier-pc.local") == habituel and nomlocal.actif() is None     # rien de préparé : rien ne change
    assert nomlocal.creer() is True
    racine = nomlocal.autorite()
    assert nomlocal.creer() is False and nomlocal.autorite() == racine                 # un téléphone déjà réglé le reste
    ctx = ssl.create_default_context(cadata=racine)                                     # le téléphone, une fois l'autorité installée
    ctx.verify_flags |= ssl.VERIFY_X509_STRICT
    assert _vu(https, "atelier-pc.local", ctx) != habituel
    for autre in ("localhost", "127.0.0.1", "autre.local"):                            # adresses chiffrées et machines reliées : comme avant
        assert _vu(https, autre) == habituel
    with pytest.raises(ssl.SSLCertVerificationError):
        _vu(https, "localhost", ctx)


def test_autorite_limitee_et_cle_detruite(https):
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    from seydam import nomlocal
    nomlocal.creer()
    racine = x509.load_der_x509_certificate(nomlocal.autorite())
    nc = racine.extensions.get_extension_for_class(x509.NameConstraints)
    assert nc.critical and [str(n.value) for n in nc.value.permitted_subtrees] == ["atelier-pc.local", "127.0.0.1/32"]
    pub = lambda k: k.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)  # noqa: E731
    d = nomlocal._dossier()
    cles = [f for f in d.iterdir() if b"PRIVATE KEY" in f.read_bytes()]
    assert [f.name for f in cles] == ["cle.pem"]                                        # une seule clé, et ce n'est pas celle de l'autorité
    assert pub(serialization.load_pem_private_key(cles[0].read_bytes(), None).public_key()) != pub(racine.public_key())
    certs = [x509.load_pem_x509_certificate((d / f"cert-{i}.pem").read_bytes()) for i in range(nomlocal.NOMBRE)]
    for i, c in enumerate(certs):
        c.verify_directly_issued_by(racine)
        assert (c.not_valid_after_utc - c.not_valid_before_utc).days <= 825 and c.not_valid_after_utc <= racine.not_valid_after_utc
        assert not i or c.not_valid_before_utc < certs[i - 1].not_valid_after_utc       # jamais de trou entre deux


def test_certificat_suivant_et_machine_renommee(https, monkeypatch):
    from cryptography import x509
    from seydam import nomlocal
    nomlocal.creer()
    un = _vu(https, "atelier-pc.local")
    vrai = time.time
    monkeypatch.setattr(nomlocal.time, "time", lambda: vrai() + 790 * 86400)
    c = nomlocal._contexte(); assert nomlocal._CTX["k"][2] == 1 and c
    monkeypatch.setattr(nomlocal.time, "time", vrai)
    monkeypatch.setattr(nomlocal.socket, "gethostname", lambda: "Bureau")
    assert nomlocal.actif() is None and nomlocal.autorite() is None
    assert nomlocal.creer() is True and _vu(https, "bureau.local") != un
    assert x509.load_der_x509_certificate(_vu(https, "bureau.local")).subject.rfc4514_string() == "CN=bureau.local"


@pytest.mark.parametrize("h, attendu", [("MacBook-de-Awa.local", "macbook-de-awa.local"), ("PC", "pc.local"), ("été", None), ("a_b", None), ("localhost", None), ("x" * 64, None), ("", None)])
def test_nom_utilisable(monkeypatch, h, attendu):
    from seydam import nomlocal
    monkeypatch.setattr(nomlocal.socket, "gethostname", lambda: h)
    assert nomlocal.nom() == attendu


def test_parcours_du_telephone(app):
    from fastapi.testclient import TestClient
    from seydam import auth, auth_web
    pc, tel = _pc(app), _tel(app)
    assert tel.get("/api/auth/telephone/seydam.crt").status_code == 401 and tel.post("/api/auth/telephone/nom", json={}).status_code == 401
    jeton = pc.post("/api/auth/telephone/lien", json={}).json()["liens"][0]["lien"].split("#tel=")[1]
    h = {"Origin": "https://192.168.1.20"}
    assert tel.post("/api/auth/telephone/connexion", json={"jeton": jeton}, headers=h).status_code == 200
    assert tel.get("/api/auth/telephone/nom").json()["possible"] is False                # pas de HTTPS de Seydam : rien à proposer
    auth_web.ensure_cert()
    assert tel.get("/api/auth/telephone/nom").json() == {"possible": True, "actif": False, "adresse": "https://atelier-pc.local:443"}
    assert tel.get("/api/auth/telephone/seydam.crt").status_code == 404 and tel.post("/api/auth/telephone/passer", json={}, headers=h).status_code == 400
    assert tel.post("/api/auth/telephone/nom", json={}, headers=h).json()["actif"] is True
    r = tel.get("/api/auth/telephone/seydam.crt")
    assert r.headers["content-type"] == "application/x-x509-ca-cert" and b"PRIVATE" not in r.content
    assert tel.get("/api/auth/state").json()["nomUrl"] == "https://atelier-pc.local:443" and pc.get("/api/auth/state").json()["nomUrl"] is None
    # le lien ouvre le même compte sous le nom, une seule fois ; là, une clé d'accès peut être enrôlée
    lien = tel.post("/api/auth/telephone/passer", json={}, headers=h).json()["lien"]
    assert lien.startswith("https://atelier-pc.local:443/login#tel=")
    nom = TestClient(app, base_url="https://atelier-pc.local", client=("192.168.1.40", 3)); o = {"Origin": "https://atelier-pc.local"}
    assert nom.post("/api/auth/telephone/connexion", json={"jeton": lien.split("#tel=")[1]}, headers=o).status_code == 200
    assert nom.post("/api/auth/telephone/connexion", json={"jeton": lien.split("#tel=")[1]}, headers=o).status_code == 403
    opts = nom.post("/api/auth/passkey/register/options", json={}, headers=o).json()
    assert opts["rp"]["id"] == "atelier-pc.local"
    assert tel.post("/api/auth/passkey/register/options", json={}, headers=h).status_code == 400   # par l'adresse chiffrée : toujours refusé
    auth.LISTEN["proxy"] = True
    assert tel.get("/api/auth/telephone/nom").json()["possible"] is False                # derrière un proxy, l'entreprise a son propre nom
