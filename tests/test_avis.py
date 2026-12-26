"""Cloche des notifications et page Veille : chacun ne voit que ce qui le regarde, et ce qui est lu le reste."""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_auth import PW, PW2, app, client, home, login  # noqa: E402,F401  (fixtures réutilisées)

UI = Path(__file__).parent.parent / "seydam" / "ui"


def garnir(ids: dict):
    """Une tâche par personne, un modèle découvert et une faille."""
    from seydam import modelwatch, progres, scheduler
    for uid, nom in ids.items():
        t = scheduler.create({"name": nom, "prompt": "fais", "schedule": {"type": "daily", "time": "08:00"}}, uid)
        L = scheduler.load_all()
        x = next(x for x in L if x["id"] == t["id"])
        x["history"] = [{"ts": time.time(), "status": "terminé", "convId": "c1", "excerpt": f"Résultat de {nom}"},
                        {"ts": time.time() - 30 * 86400, "status": "terminé", "excerpt": "vieux"}]
        scheduler.save_all(L)
    d = modelwatch.load(); d["results"] = [{"repo": "org/m", "name": "M", "created": "2026-12-01T00:00:00Z", "tps": 20}]; modelwatch.save(d)
    progres._ecrire({**progres._lire(), "veille": {"active": True, "date": time.time(), "failles": [
        {"paquet": "p", "version": "1", "id": "G-1", "corrige": "2", "lien": "https://osv.dev/x", "resume": "r"}], "articles": [], "erreurs": [], "composants": 1}})


def test_chacun_ses_avis(app):
    from seydam import auth
    a = auth.create_user("alice", PW, "admin"); b = auth.create_user("bob", PW2, "membre")
    ca = client(app, "10.1.2.3"); login(ca, "alice", PW); cb = client(app, "10.1.2.4"); login(cb, "bob", PW2)
    garnir({a["id"]: "Rapport d'Alice", b["id"]: "Rapport de Bob"})
    A, B = ca.get("/api/notifications").json()["avis"], cb.get("/api/notifications").json()["avis"]
    assert {x["genre"] for x in A} == {"tache", "modele", "faille"} and {x["genre"] for x in B} == {"tache"}
    assert {x["nom"] for x in B} == {"Rapport de Bob"} and "Bob" not in str(A)
    assert [x["vu"] for x in B] == [False, True]                       # le vieux résultat n'est plus « à lire »
    assert cb.get("/api/veille").status_code == 403 and ca.get("/api/veille").json()["failles"][0]["id"] == "G-1"
    # lu par l'un, pas par l'autre ; et cela reste lu
    ids = [x["id"] for x in A]
    assert ca.post("/api/notifications/vues", json={"ids": [*ids, "nouv:veille"]}).status_code == 200
    r = ca.get("/api/notifications").json()
    assert all(x["vu"] for x in r["avis"]) and r["nouveautes"] == ["veille"]
    r = cb.get("/api/notifications").json()
    assert not r["avis"][0]["vu"] and r["nouveautes"] == []
    cb.cookies.clear()
    assert cb.get("/api/notifications").status_code == 401


def test_valeurs_refusees_et_fonction_coupee(app):
    from seydam import avis_web
    c = client(app, "127.0.0.1")
    for ids in (None, "tache:x", ["autre:x"], ["tache:"], [1], ["nouv:a\nb"], ["nouv:x"] * 101, ["nouv:" + "x" * 201]):
        assert c.post("/api/notifications/vues", json={"ids": ids}).status_code == 400
    garnir({None: "Point"})
    assert "tache" in {x["genre"] for x in c.get("/api/notifications").json()["avis"]}
    c.put("/api/fonctions", json={"taches": False})
    assert "tache" not in {x["genre"] for x in c.get("/api/notifications").json()["avis"]}
    for i in range(avis_web.MAX_VUS + 5):                              # le fichier ne grossit pas sans fin
        if i % 100 == 0:
            avis_web.marquer(None, [f"nouv:{i + k}" for k in range(100)])
    assert len(avis_web.vus(None)) == avis_web.MAX_VUS
    avis_web._fichier().write_text("abîmé", encoding="utf-8")
    assert c.get("/api/notifications").status_code == 200


def test_alerte_de_sentinelle(app, monkeypatch):
    from seydam.sentinelle import centre, surveillance
    monkeypatch.setattr(surveillance, "nombre", lambda: 1)
    monkeypatch.setattr(centre, "lire_journal", lambda: {"entrees": [{"type": "alerte", "t": time.time() + 5}]})
    x = client(app, "127.0.0.1").get("/api/notifications").json()["avis"]
    assert [(a["genre"], a["n"], a["vu"]) for a in x] == [("sentinelle", 1, False)]


def test_ecran_principal():
    page = (UI / "index.html").read_text(encoding="utf-8")
    for i in ("avisBtn", "plusBtn", "plusMenu", "micBtn", "talkBtn", "ordreBtn"):
        assert page.count(f'id="{i}"') == 1
    js = "".join((UI / f).read_text(encoding="utf-8") for f in ("app.js", "saisie.js", "assistant.js", "conscience.js", "schedule.js", "savoirs.js", "nouveautes.js"))
    for i in ("kitsBtn", "kitsSideBtn", "themeBtn", "modelPill", "scBadge"):      # retirés : plus rien ne doit les chercher
        assert f'id="{i}"' not in page and f"#{i}" not in js
    assert 'class="toggle-chip" id="equipeBtn"' in page and "#equipeBtn" not in (UI / "saisie.js").read_text(encoding="utf-8")   # à portée de main, pas dans « + »
    # chaque ligne des menus actionne un bouton qui existe toujours (les raccourcis clavier s'en servent aussi)
    partout = page + js + (UI / "gouvernance.js").read_text(encoding="utf-8")
    for cible in re.findall(r"\['#(\w+)'", (UI / "saisie.js").read_text(encoding="utf-8")):
        assert f'id="{cible}"' in partout or f"id = '{cible}'" in partout, cible
    # la veille n'est plus dans Progrès, les nouveautés plus dans À propos
    assert "/api/veille" not in (UI / "progres.js").read_text(encoding="utf-8") and "Nouveautes?.monter" not in js
