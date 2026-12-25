"""Réglages → Fonctions : désactiver pour l'instance (routes refusées, rien en fond) ou masquer pour soi."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_auth import PW, PW2, app, client, home, login  # noqa: E402,F401  (fixtures réutilisées)


def test_desactiver_pour_tous_puis_reactiver(app):
    c = client(app, "127.0.0.1")
    from seydam import fonctions
    assert all(v for k, v in c.get("/api/status").json()["fonctions"].items() if k not in fonctions.EN_OPTION)
    assert c.get("/api/schedule").status_code == 200
    r = c.put("/api/fonctions", json={"taches": False, "sentinelle": False, "inconnue": False}).json()["fonctions"]
    assert r["taches"] is False and r["sentinelle"] is False and r["studio"] is True and "inconnue" not in r
    r = c.get("/api/schedule")
    assert r.status_code == 403 and r.json()["code"] == "feature.off"
    assert c.get("/api/sentinelle/etat").status_code == 403 and c.get("/api/schedule/feed").status_code == 200
    assert c.put("/api/fonctions", json={"taches": True}).json()["fonctions"]["sentinelle"] is False      # les autres ne bougent pas
    assert c.get("/api/schedule").status_code == 200
    assert c.put("/api/fonctions", json=["taches"]).status_code == 400


def test_atelier_coupe_refuse_un_dossier_de_travail(app, tmp_path, monkeypatch):
    from seydam import server
    monkeypatch.setattr(server, "user_model", lambda *a: "essai")
    c = client(app, "127.0.0.1")
    (tmp_path / "p").mkdir()
    c.put("/api/fonctions", json={"atelier": False})
    r = c.post("/api/chat", json={"content": "bonjour", "settings": {"workspace": {"path": str(tmp_path / "p")}}})
    assert r.status_code == 403 and r.json()["code"] == "feature.off"


def test_rien_ne_tourne_en_fond(app, monkeypatch):
    from seydam import fonctions, scheduler
    monkeypatch.setattr(scheduler, "load_all", lambda: (_ for _ in ()).throw(AssertionError("ne doit pas être lu")))
    fonctions.modifier({"taches": False})
    assert scheduler.Scheduler().tick() == []


def test_membre_masque_pour_lui_sans_toucher_aux_autres(app):
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    a, b = client(app), client(app)
    login(a, "alice", PW); login(b, "bob", PW2)
    assert b.put("/api/fonctions", json={"voix": False}).status_code == 403
    assert b.put("/api/auth/prefs", json={"masquees": ["voix", "inconnue", 3]}).json()["prefs"]["masquees"] == ["voix"]
    assert a.get("/api/status").json()["fonctions"]["voix"] is True and "masquees" not in a.get("/api/auth/prefs").json()["prefs"]
    assert b.put("/api/auth/prefs", json={"masquees": []}).json()["prefs"]["masquees"] == []
