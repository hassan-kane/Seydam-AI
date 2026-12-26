"""Téléphone et autres appareils : QR code à usage unique, explorateur de dossiers, actions réservées à l'ordinateur, application installable."""
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

PW = "cheval agrafe batterie correcte"


@pytest.fixture()
def home(tmp_path, monkeypatch):
    from seydam import auth, telephone
    from seydam.config import P
    monkeypatch.setattr(P, "home", tmp_path / "seydam")
    monkeypatch.setattr(P, "logs", tmp_path / "seydam" / "logs")
    monkeypatch.setattr(P, "state", tmp_path / "seydam" / "state.json")
    P.home.mkdir()
    monkeypatch.setitem(auth.LISTEN, "host", "0.0.0.0")
    monkeypatch.setitem(auth.LISTEN, "proxy", False)
    monkeypatch.setattr(auth, "SCRYPT", {"n": 2 ** 12, "r": 8, "p": 1})
    monkeypatch.setattr(telephone, "adresses", lambda: ["192.168.1.20", "10.0.0.5"])
    auth._IP_FAILS.clear(); telephone._LIENS.clear()
    return tmp_path


@pytest.fixture()
def app(home):
    from seydam import auth, auth_web
    auth.create_user("alice", PW, "proprietaire")
    a = FastAPI(); auth_web.install(a)
    return a


def _pc(app):
    c = TestClient(app, base_url="https://localhost", client=("127.0.0.1", 1))
    assert c.post("/api/auth/login", json={"name": "alice", "password": PW}).status_code == 200
    return c


def _tel(app):
    return TestClient(app, base_url="https://192.168.1.20", client=("192.168.1.40", 2))


def _jeton(pc):
    r = pc.post("/api/auth/telephone/lien", json={})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["reseau"] and d["liens"][0]["lien"].startswith("https://192.168.1.20:443/login#tel=") and "<svg" in d["liens"][0]["svg"]
    return d["liens"][0]["lien"].split("#tel=")[1]


def test_qr_code_usage_unique(app):
    from seydam import auth, telephone
    pc, tel = _pc(app), _tel(app)
    assert tel.get("/api/auth/me").status_code == 401
    j = _jeton(pc)
    assert j not in str(telephone._LIENS)  # seule l'empreinte est gardée
    assert tel.post("/api/auth/telephone/info", json={"jeton": j}).json() == {"nom": "alice"}
    r = tel.post("/api/auth/telephone/connexion", json={"jeton": j})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
    assert tel.get("/api/auth/me").json()["user"]["name"] == "alice"
    assert telephone.METHODE in [s["method"] for s in auth.list_sessions(auth.by_name("alice")["id"])]
    assert _tel(app).post("/api/auth/telephone/connexion", json={"jeton": j}).status_code == 403  # déjà servi
    for mauvais in ("", "x", None, 12):
        assert _tel(app).post("/api/auth/telephone/connexion", json={"jeton": mauvais}).status_code == 403


def test_qr_code_tombe_avec_la_session_et_le_temps(app, monkeypatch):
    from seydam import auth, telephone
    pc, tel = _pc(app), _tel(app)
    a = _jeton(pc); b = _jeton(pc)
    assert tel.post("/api/auth/telephone/info", json={"jeton": a}).status_code == 403  # remplacé par le suivant
    pc.post("/api/auth/logout")
    assert tel.post("/api/auth/telephone/connexion", json={"jeton": b}).status_code == 403
    pc = _pc(app); j = _jeton(pc)
    vrai = time.time
    monkeypatch.setattr(telephone.time, "time", lambda: vrai() + telephone.DUREE + 1)
    assert tel.post("/api/auth/telephone/connexion", json={"jeton": j}).status_code == 403
    monkeypatch.undo()


def test_qr_code_compte_desactive_et_cle_api(app):
    from seydam import auth
    auth.create_user("bob", PW, "membre")
    c = TestClient(app, base_url="https://localhost", client=("127.0.0.1", 1))
    c.post("/api/auth/login", json={"name": "bob", "password": PW})
    j = _jeton(c)
    d = auth.load(); d["users"][auth.by_name("bob")["id"]]["disabled"] = True; auth.save(d)
    assert _tel(app).post("/api/auth/telephone/connexion", json={"jeton": j}).status_code == 403
    k = auth.create_api_key(auth.by_name("alice")["id"], "test")
    seul = TestClient(app, base_url="https://localhost", client=("127.0.0.1", 1), headers={"Authorization": f"Bearer {k}"})
    assert seul.post("/api/auth/telephone/lien", json={}).status_code == 400  # une clé d'API n'ouvre jamais de session


def test_sans_acces_reseau_ni_connexion(app, monkeypatch):
    from seydam import auth
    assert _tel(app).post("/api/auth/telephone/lien", json={}).status_code == 401
    pc = _pc(app)
    monkeypatch.setitem(auth.LISTEN, "host", "127.0.0.1")
    assert pc.post("/api/auth/telephone/lien", json={}).json() == {"reseau": False}


def test_application_installable(app):
    c = _tel(app)
    m = c.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.json()["display"] == "standalone" and m.headers["content-type"].startswith("application/manifest+json")
    sw = c.get("/sw.js")
    assert sw.status_code == 200 and "javascript" in sw.headers["content-type"] and "caches" not in sw.text


def test_devant_l_ordinateur_ou_non(home, monkeypatch):
    from fastapi import HTTPException
    from seydam import auth, auth_web
    assert auth_web._adresse_d_ici("127.0.0.1") and not auth_web._adresse_d_ici("192.0.2.7") and not auth_web._adresse_d_ici("x")
    monkeypatch.setattr(auth_web, "_adresse_d_ici", lambda ip: ip == "192.168.1.20")
    t = auth_web.CLIENT.set("127.0.0.1")
    try:
        assert auth_web.client_local()
        auth_web.CLIENT.set("192.168.1.20"); assert auth_web.client_local()  # l'ordinateur par sa propre adresse
        auth_web.CLIENT.set("192.168.1.40"); assert not auth_web.client_local()
        with pytest.raises(HTTPException):
            auth_web.require_local("non")
        auth_web.CLIENT.set("127.0.0.1"); monkeypatch.setitem(auth.LISTEN, "proxy", True)
        assert not auth_web.client_local()  # derrière un proxy, tout le monde vient de 127.0.0.1
    finally:
        auth_web.CLIENT.reset(t)


def test_explorateur_de_dossiers(home, monkeypatch):
    from seydam import workspace
    perso = home / "perso"
    for d in ("Projets/site", "Documents", ".cache", "$Recycle"):
        (perso / d).mkdir(parents=True)
    (perso / "secret.txt").write_text("x")
    monkeypatch.setattr(workspace.Path, "home", classmethod(lambda cls: cls(str(perso))))
    r = workspace.explorer(None)
    assert [d["nom"] for d in r["dossiers"]] == ["Documents", "Projets"] and not r["choisissable"]  # jamais de fichier ni de dossier caché
    p = workspace.explorer(r["dossiers"][1]["path"])
    assert p["choisissable"] and p["parent"] == r["path"] and [d["nom"] for d in p["dossiers"]] == ["site"]
    assert "seydam" not in [d["nom"] for d in workspace.explorer(str(home))["dossiers"]]  # dossier interne écarté
    for interdit in (str(home / "seydam"), str(home / "absent"), str(perso / "secret.txt"), "\0"):
        with pytest.raises(workspace.WorkspaceError):
            workspace.explorer(interdit)
    assert workspace._disques()


def test_l_ordinateur_sait_si_un_telephone_arrive(app):
    from seydam import telephone
    telephone._ARRIVE["t"] = 0
    pc = _pc(app)
    pc.get("/login")
    assert pc.get("/api/auth/telephone/arrive?depuis=60").json() == {"arrive": False}      # l'ordinateur lui-même ne compte pas
    tel = _tel(app); tel.get("/login")
    assert pc.get("/api/auth/telephone/arrive?depuis=60").json() == {"arrive": True}
    assert tel.get("/api/auth/telephone/arrive").status_code == 401                        # réservé à une personne connectée


def test_reessayer_laisse_le_navigateur_montrer_son_avertissement():
    from pathlib import Path
    sw = (Path(__file__).parent.parent / "seydam/ui/sw.js").read_text(encoding="utf-8")
    assert "unregister()" in sw and sw.index("unregister()") < sw.index("location.replace('/')")
