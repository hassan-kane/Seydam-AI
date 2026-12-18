"""« Mot de passe oublié ? » : code affiché sur l'ordinateur, essais limités, autres appareils refusés, double authentification."""
import pytest
from test_auth import PW, PW2, app, client, home, login  # noqa: F401  (fixtures réutilisées)

NEUF = "bateau violet sous la pluie"


class Fenetre:
    def __init__(self):
        self.ouverte = True

    def poll(self):
        return None if self.ouverte else 0

    def kill(self):
        self.ouverte = False


@pytest.fixture()
def ecran(monkeypatch):
    """Remplace la fenêtre réelle : aucun test n'affiche quoi que ce soit."""
    from seydam import recuperation
    vus = []

    def ouvrir(code, lang):
        f = Fenetre()
        vus.append((code, lang, f))
        return f
    monkeypatch.setattr(recuperation, "_ouvrir_fenetre", ouvrir)
    monkeypatch.setattr(recuperation, "_confirmer_identite", lambda lang: "absent")   # jamais de vraie demande pendant les tests
    recuperation._DEMANDE.clear()
    yield vus
    recuperation._DEMANDE.clear()


def _ticket(c):
    r = c.post("/api/auth/oubli", json={"lang": "en"})
    assert r.status_code == 200, r.text
    return r.json()["ticket"]


def test_parcours_complet(app, ecran):
    from seydam import auth, recuperation
    a = auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    tel = client(app); login(tel, "alice", PW)
    pc = client(app, "127.0.0.1")
    r = pc.post("/api/auth/oubli", json={"lang": "en"})
    t, (code, lang, fen) = r.json()["ticket"], ecran[0]
    assert lang == "en" and len(code) == 8 and code not in r.text
    assert code not in str(recuperation._DEMANDE) and t not in str(recuperation._DEMANDE)   # empreintes seulement
    # pas de changement sans le code
    assert pc.post("/api/auth/oubli/mot-de-passe", json={"ticket": t, "compte": a["id"], "password": NEUF}).status_code == 403
    r = pc.post("/api/auth/oubli/code", json={"ticket": t, "code": f"{code[:4]} {code[4:]}"})
    assert [c["name"] for c in r.json()["comptes"]] == ["alice", "bob"] and not fen.ouverte
    faible = pc.post("/api/auth/oubli/mot-de-passe", json={"ticket": t, "compte": a["id"], "password": "court"})
    assert faible.status_code == 400                                                        # refusé, et la demande reste utilisable
    r = pc.post("/api/auth/oubli/mot-de-passe", json={"ticket": t, "compte": a["id"], "password": NEUF})
    assert r.status_code == 200 and pc.get("/api/conversations").status_code == 200         # connecté
    assert tel.get("/api/conversations").status_code == 401                                 # anciennes sessions fermées
    assert client(app).post("/api/auth/login", json={"name": "alice", "password": PW}).status_code == 401
    login(client(app), "alice", NEUF)
    assert pc.post("/api/auth/oubli/mot-de-passe", json={"ticket": t, "compte": a["id"], "password": PW}).status_code == 403  # usage unique


def test_refuse_depuis_un_autre_appareil_ou_un_proxy(app, ecran, monkeypatch):
    from seydam import auth
    auth.create_user("alice", PW, "admin")
    r = client(app, "10.1.2.3").post("/api/auth/oubli", json={})
    assert r.status_code == 403 and r.json()["code"] == "recover.local_only"
    monkeypatch.setitem(auth.LISTEN, "proxy", True)
    assert client(app, "127.0.0.1").post("/api/auth/oubli", json={}).status_code == 403
    assert not ecran


def test_essais_limites_expiration_et_demande_unique(app, ecran, monkeypatch):
    from seydam import auth, recuperation
    auth.create_user("alice", PW, "admin")
    pc = client(app, "127.0.0.1")
    t1 = _ticket(pc); t2 = _ticket(pc)
    assert not ecran[0][2].ouverte                                                          # la nouvelle demande remplace l'ancienne
    assert pc.post("/api/auth/oubli/code", json={"ticket": t1, "code": ecran[0][0]}).json()["code"] == "recover.expired"
    faux = "00000000" if ecran[1][0] != "00000000" else "11111111"
    codes = [pc.post("/api/auth/oubli/code", json={"ticket": t2, "code": faux}).status_code for _ in range(5)]
    assert codes == [401] * 4 + [403] and not ecran[1][2].ouverte
    assert pc.post("/api/auth/oubli/code", json={"ticket": t2, "code": ecran[1][0]}).status_code == 403   # même le bon code
    t3 = _ticket(pc)
    recuperation._DEMANDE["fin"] = 0
    assert pc.post("/api/auth/oubli/code", json={"ticket": t3, "code": ecran[2][0]}).status_code == 403


def test_double_authentification_toujours_demandee(app, ecran, monkeypatch):
    from seydam import auth
    u = auth.create_user("alice", PW, "admin")
    with auth._LOCK:
        d = auth.load(); d["users"][u["id"]]["totp"] = {"enabled": True, "secret": "JBSWY3DPEHPK3PXP"}; auth.save(d)
    pc = client(app, "127.0.0.1"); t = _ticket(pc)
    pc.post("/api/auth/oubli/code", json={"ticket": t, "code": ecran[0][0]})
    r = pc.post("/api/auth/oubli/mot-de-passe", json={"ticket": t, "compte": u["id"], "password": NEUF})
    assert r.status_code == 200 and r.json()["pending"] and "set-cookie" not in r.headers


def test_comptes_sans_mot_de_passe_ou_desactives_absents(app, ecran):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("annuaire", None, "membre")
    b = auth.create_user("bob", PW2, "membre")
    with auth._LOCK:
        d = auth.load(); d["users"][b["id"]]["disabled"] = True; auth.save(d)
    pc = client(app, "127.0.0.1"); t = _ticket(pc)
    r = pc.post("/api/auth/oubli/code", json={"ticket": t, "code": ecran[0][0]})
    assert [c["name"] for c in r.json()["comptes"]] == ["alice"]
    assert pc.post("/api/auth/oubli/mot-de-passe", json={"ticket": t, "compte": b["id"], "password": NEUF}).status_code == 404


def test_sans_ecran_message_clair(app, ecran, monkeypatch):
    from seydam import auth, recuperation
    auth.create_user("alice", PW, "admin")
    monkeypatch.setattr(recuperation, "_ouvrir_fenetre", lambda code, lang: None)
    r = client(app, "127.0.0.1").post("/api/auth/oubli", json={})
    assert r.status_code == 503 and r.json()["code"] == "recover.no_screen"


def test_windows_hello_refuse_puis_confirme(app, ecran, monkeypatch):
    from seydam import auth, recuperation
    auth.create_user("alice", PW, "admin")
    pc = client(app, "127.0.0.1")
    monkeypatch.setattr(recuperation, "_confirmer_identite", lambda lang: "refuse")
    r = pc.post("/api/auth/oubli", json={})
    assert r.status_code == 403 and r.json()["code"] == "recover.not_confirmed" and not ecran   # aucun code affiché
    monkeypatch.setattr(recuperation, "_confirmer_identite", lambda lang: "confirme")
    _ticket(pc)
    assert len(ecran) == 1
    with recuperation._OUVERTURE:
        r = pc.post("/api/auth/oubli", json={})
    assert r.status_code == 409 and r.json()["code"] == "recover.busy" and len(ecran) == 1
    assert ecran[0][2].ouverte                                       # la demande valable n'est pas annulée par une autre refusée


@pytest.mark.parametrize("sortie,attendu", [
    ("dispo=Available\r\nresultat=Verified\r\n", "confirme"), ("dispo=Available\nresultat=Canceled\n", "refuse"),
    ("dispo=Available\nresultat=RetriesExhausted", "refuse"), ("dispo=Available\nresultat=Timeout", "refuse"),
    ("dispo=Available\n", "refuse"), ("dispo=NotConfiguredForUser\n", "absent"), ("dispo=DeviceNotPresent", "absent"), ("", "absent")])
def test_lecture_de_windows_hello(sortie, attendu):
    from seydam.recuperation import _lire_hello
    assert _lire_hello(sortie) == attendu


def test_etat_dit_si_la_recuperation_est_possible_ici(app):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    assert client(app, "127.0.0.1").get("/api/auth/state").json()["oubliIci"] is True
    assert client(app).get("/api/auth/state").json()["oubliIci"] is False


def test_programme_de_la_fenetre_valide():
    from seydam import recuperation
    compile(recuperation.FENETRE, "fenetre", "exec")
    assert all(len(t) == 4 for t in recuperation.TEXTES.values())


def test_meme_logo_partout():
    """Page de connexion, application, page « ne répond pas » : le symbole de la charte, jamais une ancienne version."""
    import re
    from seydam.auth_web import UI
    lire = lambda f: (UI / f).read_text(encoding="utf-8")  # noqa: E731
    traits = lambda s: re.findall(r'<path d="(M32 32L[^"]+)"', s)  # noqa: E731
    ref = traits(lire("brand/symbole.svg"))
    assert len(ref) == 3
    for f in ("login.html", "index.html", "sw.js", "brand/favicon.svg"):
        assert traits(lire(f))[:3] == ref, f
