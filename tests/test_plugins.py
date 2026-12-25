"""Plugins de la communauté : rien ne s'installe sans la signature de l'équipe, et une application reste enfermée."""
import base64
import importlib.util
import io
import json
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from seydam import kitpkg, maj, plugins, skills
from test_auth import PW, PW2, app, client, home, login  # noqa: F401

_s = importlib.util.spec_from_file_location("outil_plugins", Path(__file__).resolve().parents[1] / "outils" / "plugins.py")
outil = importlib.util.module_from_spec(_s)
_s.loader.exec_module(outil)
CLE = Ed25519PrivateKey.generate()
PUB = base64.b64encode(CLE.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
signer = lambda brut, k=CLE: base64.b64encode(k.sign(brut))  # noqa: E731
PAGE = "<!doctype html><title>Dés</title><button onclick=\"this.textContent=1+Math.floor(Math.random()*6)\">Lancer</button>"


def paquet(version="1.0.0", kid="awa.des", html=PAGE, licence="MIT", **plus):
    s = skills.create({"name": "Règles des dés", "description": "Explique les jeux de dés.", "instructions": "Explique la règle simplement.", "auto": True}, None)
    try:
        return kitpkg.export({"id": kid, "name": "Dés", "version": version, "description": "Lancer des dés.", "author": "Awa", "license": licence, **plus},
                             [s["id"]], [], [], False, [], apps=[{"name": "Dés", "html": html}] if html else None)[1]
    finally:
        skills.delete(s["id"])


@pytest.fixture
def equipe(home, tmp_path, monkeypatch):
    """Dépôt de l'équipe dans un dossier ; Seydam le lit à la place du réseau."""
    d = tmp_path / "plugins"
    monkeypatch.setattr(outil, "DOSSIER", d)
    monkeypatch.setattr(maj, "CLE_EDITEUR", PUB)
    demandes = []

    def lire(c, adresse, maxi):
        demandes.append(adresse)
        f = d / "catalogue" / adresse.removeprefix(plugins.DEPOT)
        return f.read_bytes() if f.exists() else None
    monkeypatch.setattr(plugins, "_telecharger", lire)

    class E:
        dossier, vues = d, demandes

        def proposer(self, data):
            f = tmp_path / "p.seydamkit"
            f.write_bytes(data)
            return outil.deplier(f)

        def publier(self, oui=True, cle=CLE):
            return outil.catalogue(lambda k, voir: oui, lambda b: signer(b, cle))
    return E()


def admin():
    from seydam import server
    c = client(server.app, "127.0.0.1")
    c.headers["Origin"] = "http://localhost:8090"
    return c


def installer(c, kid="awa.des"):
    p = c.post("/api/plugins/apercu", json={"id": kid})
    assert p.status_code == 200, p.text
    r = c.post("/api/kit-packages/install", json={"token": p.json()["token"], "consent": {"accept": True}})
    assert r.status_code == 200, r.text
    return p.json(), r.json()


def test_du_depot_a_l_ecran(equipe, app):
    equipe.proposer(paquet())
    assert equipe.publier()["numero"] == 1 and equipe.publier() is None        # rien de neuf : rien à signer
    c = admin()
    e = c.post("/api/plugins/chercher", json={}).json()
    assert [(p["id"], p["version"], p["installe"]) for p in e["plugins"]] == [("awa.des", "1.0.0", None)]
    p, r = installer(c)
    assert p["valide"] and not p["refuse"] and p["risks"] == [] and p["apps"][0]["name"] == "Dés"
    assert skills.get(r["items"]["skills"][0])["visibility"] == "tous"
    a = r["items"]["apps"][0]
    page = c.get(f"/api/plugins/app/awa.des/{a['id']}")
    csp = page.headers.get_list("content-security-policy")
    assert page.status_code == 200 and "Lancer" in page.text and csp == [plugins.CADRE]
    assert "allow-same-origin" not in csp[0] and "connect-src 'none'" in csp[0] and "default-src 'none'" in csp[0]
    # nouvelle version, puis désinstallation : l'ancienne page et la dernière disparaissent du disque
    import shutil
    shutil.rmtree(equipe.dossier / "sources" / "awa.des")
    equipe.proposer(paquet("1.1.0"))
    equipe.publier()
    assert c.post("/api/plugins/chercher", json={}).json()["plugins"][0] | {"neuf": True, "version": "1.1.0", "installe": "1.0.0"} == c.get("/api/plugins").json()["plugins"][0]
    installer(c)
    assert len(list(kitpkg._apps().iterdir())) == 1
    c.delete("/api/kit-packages/awa.des")
    assert not list(kitpkg._apps().iterdir()) and c.get(f"/api/plugins/app/awa.des/{a['id']}").status_code == 404


def test_sans_signature_de_l_equipe_rien(equipe, app, monkeypatch):
    equipe.proposer(paquet())
    c = admin()
    equipe.publier(cle=Ed25519PrivateKey.generate())        # signé par quelqu'un d'autre
    assert "pas signé" in c.post("/api/plugins/chercher", json={}).json()["detail"] and c.get("/api/plugins").json()["plugins"] == []
    cat = equipe.dossier / "catalogue"
    (cat / "catalogue.sig").unlink()
    assert c.post("/api/plugins/chercher", json={}).status_code == 400
    brut = (cat / "catalogue.json").read_bytes()
    (cat / "catalogue.sig").write_bytes(signer(brut))
    f = cat / "paquets" / "awa.des-1.0.0.seydamkit"
    bon = f.read_bytes()
    assert c.post("/api/plugins/chercher", json={}).status_code == 200
    f.write_bytes(paquet(html=PAGE + "<!-- autre -->"))      # paquet remplacé sur le serveur
    r = c.post("/api/plugins/apercu", json={"id": "awa.des"})
    assert r.status_code == 400 and "validé" in r.json()["detail"]
    f.write_bytes(bon)
    # sans clé d'éditeur : aucun catalogue, et aucune demande sur le réseau
    monkeypatch.setattr(maj, "CLE_EDITEUR", "")
    n = len(equipe.vues)
    e = c.post("/api/plugins/chercher", json={}).json()
    assert not e["ouvert"] and e["plugins"] == [] and len(equipe.vues) == n and plugins.fiche(bon) is None


def test_un_ancien_catalogue_ne_cache_pas_un_retrait(equipe, app):
    equipe.proposer(paquet())
    equipe.publier()
    c = admin()
    c.post("/api/plugins/chercher", json={})
    _, r = installer(c)
    cat = equipe.dossier / "catalogue"
    vieux = {n: (cat / n).read_bytes() for n in ("catalogue.json", "catalogue.sig")}
    (equipe.dossier / "retires.json").write_text(json.dumps([{"id": "awa.des", "versions": ["1.0.0"], "raison": "Dés truqués."}]), encoding="utf-8")
    equipe.publier()
    n = len(equipe.vues)
    plugins.suivre()                                        # la veille quotidienne suffit à l'apprendre
    assert len(equipe.vues) > n
    a, sk = r["items"]["apps"][0]["id"], r["items"]["skills"][0]
    assert c.get(f"/api/plugins/app/awa.des/{a}").status_code == 410 and skills.get(sk)["auto"] is False
    e = c.get("/api/plugins").json()
    assert e["plugins"] == [] and e["retires"][0]["raison"] == "Dés truqués."
    assert any(x["genre"] == "plugin" and x["raison"] == "Dés truqués." for x in c.get("/api/notifications").json()["avis"])
    for nom, b in vieux.items():
        (cat / nom).write_bytes(b)
    assert "plus ancien" in c.post("/api/plugins/chercher", json={}).json()["detail"] and c.get("/api/plugins").json()["retires"]


def test_la_veille_ne_demande_rien_sans_plugin(equipe, app):
    plugins.suivre()
    assert equipe.vues == []


def test_une_application_d_ailleurs_est_refusee(equipe, app):
    data = paquet()
    p = kitpkg.preview(data, None)
    assert p["signature"]["own"] and not p["refuse"]         # faite ici : on peut l'essayer avant de la proposer
    for f in kitpkg._keys().glob("*.pem"):                   # la même, vue d'un autre Seydam
        f.unlink()
    p = kitpkg.preview(data, None)
    assert p["refuse"] and not p["valide"]
    kitpkg.trust(p["signature"]["keyFingerprint"])           # « éditeur de confiance » ne suffit pas pour du code
    with pytest.raises(kitpkg.KitError, match="pas validées"):
        kitpkg.install(kitpkg.preview(data, None)["token"], {"accept": True}, None, None, True, True)
    sans = json.loads(zipfile.ZipFile(io.BytesIO(paquet(html=None))).read("manifest.json"))
    assert sans["formatVersion"] == 1                        # lisible par un ancien Seydam


def test_ce_que_l_equipe_refuse(equipe):
    d = equipe.proposer(paquet())
    k, non, voir = outil.controler(d)
    assert k and non == [] and voir == []
    assert outil.emballer(d) == outil.emballer(d)
    import shutil

    def essai(**kw):
        shutil.rmtree(equipe.dossier / "sources", ignore_errors=True)
        return outil.controler(equipe.proposer(paquet(**kw)))
    assert "licence" in essai(licence="Tous droits réservés")[1][0]
    assert "auteur.nom" in essai(kid="des-seuls")[1][0]
    assert "invisibles" in essai(html=PAGE + "\u202eabc")[1][0]
    assert "invisibles" in essai(description="Lancer des dés.\u200b", html=PAGE)[1][0]
    v = essai(html=PAGE + "<script>fetch('https://exemple.org')</script>")[2]
    assert any("adresse" in x for x in v) and any("réseau" in x for x in v)
    m = {"manifest": {"id": "a.b", "license": "MIT", "author": "x", "description": "y"}, "mcp": [{"name": "o"}], "capabilities": {"web": True},
         "zim": [{"url": "https://exemple.org/a.zim"}], "skills": [], "collections": [], "apps": []}
    assert len(plugins.interdits(m)) == 3
    # le contrôle échoue : le plugin n'entre pas dans le catalogue ; et un numéro déjà publié ne change plus de contenu
    essai(licence="?")
    assert equipe.publier() is None
    essai()
    assert equipe.publier(oui=False) is None and equipe.publier()["plugins"]
    essai(html=PAGE + " ")
    with pytest.raises(SystemExit, match="nouveau numéro"):
        equipe.publier()


def test_seul_un_administrateur_choisit(equipe, app):
    equipe.proposer(paquet())
    equipe.publier()
    plugins.chercher()
    from seydam import auth
    auth.create_user("admin", PW, "admin")
    auth.create_user("bob", PW2)
    c = admin()
    login(c, "bob", PW2)
    assert c.get("/api/plugins").json()["peut"] is False
    assert c.post("/api/plugins/apercu", json={"id": "awa.des"}).status_code == 403


def test_fonction_desactivee(equipe, app):
    c = admin()
    c.put("/api/fonctions", json={"plugins": False})
    assert c.get("/api/plugins").status_code == 403
