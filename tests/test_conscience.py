"""Conscience : capacités constatées et non récitées, vie privée face à un modèle externe, entourage avec accord, souvenirs effaçables."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from seydam import agent, auth, config, conscience, identite, labo, server
from seydam.kits import memory


@pytest.fixture(autouse=True)
def lieu(monkeypatch, tmp_path):
    monkeypatch.setattr(config.P, "home", tmp_path)
    monkeypatch.setattr(config.P, "state", tmp_path / "state.json")
    monkeypatch.setattr(memory, "_index", None)
    conscience.oublier()
    yield tmp_path
    conscience.oublier()


def etat(cid, **k):
    return next(c["etat"] for c in conscience.capacites(**k) if c["id"] == cid)


def test_capacites_constatees(monkeypatch):
    monkeypatch.setattr(labo, "langues_pretes", lambda: [])
    assert etat("labo") == "installer" and etat("fichiers") == "pret"
    monkeypatch.setattr(labo, "langues_pretes", lambda: ["python"])
    assert etat("labo") == "pret"
    st = {**config.load(), "fonctions": {"labo": False}}
    st["kits"] = {**st["kits"], "web": False}
    assert etat("labo", st=st) == "desactive" and etat("web", st=st) == "desactive"

    def casse():
        raise OSError
    monkeypatch.setattr(labo, "langues_pretes", casse)
    assert etat("labo") == "installer"   # vérification impossible : rien n'est promis


def test_droits(monkeypatch):
    monkeypatch.setattr(auth, "can", lambda u, p, d=None: p != "atelier.use")
    assert etat("atelier") == "droit" and etat("studio") == "pret"


def test_consignes_a_jour(monkeypatch):
    monkeypatch.setattr(labo, "langues_pretes", lambda: [])
    t = identite.texte("m")
    assert "Pas encore installé" in t and "calculs scientifiques" in t.split("Pas encore installé")[1].split(". ")[0]
    assert t == identite.texte("m")   # stable d'un message à l'autre
    st = config.load(); st["fonctions"] = {"cours": False}; config.save(st)
    assert "cours suivis" in identite.texte("m").split("Désactivé")[1]   # un réglage changé compte tout de suite


def test_modele_externe(monkeypatch):
    st = config.load(); st["hardware"] = {"os": {"name": "SystemeX"}, "cpu": {"name": "PuceY"}, "ram": {"total": 2**34}, "gpus": []}; config.save(st)
    assert "PuceY" in conscience.dire("surroundings", None) and "16 Go" in conscience.dire("surroundings", None)
    ailleurs = conscience.dire("surroundings", None, True)
    assert "PuceY" not in ailleurs and "SystemeX" not in ailleurs
    assert "Limites" in conscience.dire("capabilities", None)
    assert "PuceY" in identite.texte("m") and "PuceY" not in identite.texte("m", "Serveur Lyon") and "PuceY" not in conscience.tout(None, True)


def retenir(**args):
    return asyncio.run(agent._run_tool("remember", args, {"kits": set(), "owner": None, "sources": [], "files": {}}, {}))


def test_entourage_avec_accord():
    assert "Non retenu" in retenir(fact="Sa sœur s'appelle Awa", about="relative")[0] and not memory.all_items()
    retenir(fact="Préfère les réponses courtes", about="self")
    auth.set_prefs(auth.LOCAL["id"], entourage=True)
    retenir(fact="Sa sœur s'appelle Awa", about="relative")
    assert {m.get("sujet") for m in memory.all_items()} == {None, "proche"}
    assert "[proche] Sa sœur" in conscience.dire("person", None) and "acceptés" in conscience.dire("person", None)


def test_routes():
    c = TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555))
    h = {"Origin": "http://localhost"}
    r = c.get("/api/conscience").json()
    assert {x["etat"] for x in r["capacites"]} <= {"pret", "installer", "desactive", "droit"} and r["entourage"] is False and r["autour"]
    assert c.put("/api/auth/prefs", json={"entourage": True}, headers=h).json()["prefs"]["entourage"] is True
    memory.add("a"); memory.add("b"); memory.add("à un autre", owner="autre")
    assert c.delete("/api/memory", headers=h).json()["effaces"] == 2 and [m["text"] for m in memory._load()] == ["à un autre"]
