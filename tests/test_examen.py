"""Examen de fin de cours : questions neuves et vérifiées, réponses jamais envoyées, temps et sorties tenus par le serveur, notions acquises."""
import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from seydam import contexte, cours, examen, server, store
from test_cours import CALCUL, CHOIX, PLAN, lieu  # noqa: F401

H = {"Origin": "http://localhost"}


@pytest.fixture(autouse=True)
def propre():
    examen._EN_COURS.clear(); examen._PREPARE.clear()
    yield
    examen._EN_COURS.clear(); examen._PREPARE.clear()


@pytest.fixture
def modele(monkeypatch):
    """Écrit une question différente à chaque demande ; `vu` garde les demandes reçues."""
    vu = []

    async def demander(runtime, corps):
        q = corps["messages"][-1]["content"]
        if "REPONSE: suivi" in q:
            return "REPONSE: 2"
        vu.append(q)
        n = len(vu)
        return json.dumps({**CHOIX, "title": f"Q{n}", "statement": f"Question {n} ?", "choices": [f"faux {n}", f"vrai {n}", f"non {n}"], "answer": f"vrai {n}", "solution": f"SECRET{n}"})
    monkeypatch.setattr(contexte, "_demander", demander)
    return vu


def finir_cours():
    cours.creer("c1", None, PLAN)
    for n in ("1.1", "1.2", "1.3", "2.1"):
        cours.marquer("c1", n, True)


def preparer():
    async def go():
        examen.lancer("c1", None, {"model": "m"}, {"1.1": "Texte de la leçon."})
        await examen._PREPARE["c1"]
    asyncio.run(go())


def repondre_tout(juste=lambda q: True):
    while (e := examen.etat("c1"))["etat"] == "encours":
        q = next(x for x in examen.lire("c1")["actuel"]["questions"] if x["id"] == e["question"]["id"])
        examen.repondre("c1", q["id"], q["bonne"] if juste(q) else (q["bonne"] + 1) % len(q["choix"]))
    examen.corriger("c1", None)
    return examen.lire("c1")


def test_seulement_a_la_fin_du_cours(modele):
    cours.creer("c1", None, PLAN)
    with pytest.raises(examen.ExamenError, match="toutes les leçons"):
        examen.verifier_ouverture("c1")
    finir_cours()
    preparer()
    a = examen.lire("c1")["actuel"]
    assert a["etat"] == "pret" and sorted(q["lecon"] for q in a["questions"]) == sorted(["1.1", "1.2", "1.3", "2.1"] * 2)   # chaque notion
    assert "Texte de la leçon." in modele[0] and "Question 1 ?" in modele[1]    # la seconde ne refait pas la première


def test_reponses_jamais_envoyees(modele):
    finir_cours(); preparer()
    assert "question" not in examen.etat("c1")
    examen.commencer("c1", None, False)
    e = examen.etat("c1")
    t = json.dumps(e)
    assert set(e["question"]) == {"id", "genre", "enonce", "choix", "langue", "depart"} and "SECRET" not in t and "bonne" not in t and "dernier\": null" in t
    assert t.count("Question ") == 1                                          # les autres questions non plus
    assert examen.repondre("c1", "autre", 0) == "retard"                      # pas de retour en arrière ni de saut


def test_reussi_puis_au_profil(modele):
    finir_cours(); preparer(); examen.commencer("c1", None, False)
    assert examen.occupe(None)
    d = repondre_tout()
    assert d["reussi"] and not examen.occupe(None) and d["essais"][-1]["score"] == 100
    a = examen.acquis(None)
    assert [x["matiere"] for x in a] == ["Python"] and "Boucles" in a[0]["notions"] and "Python" in examen.pour_modele(None)
    assert examen.acquis("autre") == [] and examen.pour_modele("autre") == ""
    c2 = cours.creer("c2", None, {**PLAN, "subject": "IA", "prerequisites": ["Bases de Python", "Vecteurs"]})
    assert [p["etat"] for p in c2["prerequis"]] == ["connu", None]             # déjà validé : coché d'avance
    examen.supprimer("c1")
    assert examen.acquis(None)                                                 # conversation supprimée : l'acquis reste
    examen.oublier_acquis(None, "c1")
    assert not examen.acquis(None)


def test_rattrapage_sur_ce_qui_manque(modele, monkeypatch):
    finir_cours(); preparer(); examen.commencer("c1", None, False)
    d = repondre_tout(lambda q: q["lecon"] != "1.2")
    assert not d.get("reussi") and d["essais"][-1]["score"] == 75 and [x["n"] for x in d["essais"][-1]["aRevoir"]] == ["1.2"] and not examen.acquis(None)
    with pytest.raises(examen.ExamenError, match="dix minutes"):
        examen.verifier_ouverture("c1")
    monkeypatch.setattr(examen, "ATTENTE_S", 0)
    avant = {x["t"] for x in d["posees"]}
    preparer()
    a = examen.lire("c1")["actuel"]
    assert {q["lecon"] for q in a["questions"]} == {"1.2"} and not avant & {q["enonce"] for q in a["questions"]}   # neuves
    examen.commencer("c1", None, False)
    assert repondre_tout()["reussi"] and examen.acquis(None)


def test_trop_faible_tout_est_a_repasser(modele, monkeypatch):
    monkeypatch.setattr(examen, "ATTENTE_S", 0)
    finir_cours(); preparer(); examen.commencer("c1", None, False)
    repondre_tout(lambda q: q["lecon"] == "1.1")
    preparer()
    assert len({q["lecon"] for q in examen.lire("c1")["actuel"]["questions"]}) == 4


def test_une_seule_des_deux_questions_ne_suffit_pas(modele):
    finir_cours(); preparer(); examen.commencer("c1", None, False)
    vues = set()
    d = repondre_tout(lambda q: q["lecon"] in vues or bool(vues.add(q["lecon"])))
    assert d["essais"][-1]["score"] == 0 and d["essais"][-1]["justes"] == 4


def test_temps_tenu_par_le_serveur(modele, monkeypatch):
    finir_cours(); preparer(); examen.commencer("c1", None, False)
    q, t = examen.etat("c1")["question"]["id"], time.time()
    monkeypatch.setattr(examen.time, "time", lambda: t + 100)
    assert examen.repondre("c1", q, 0) == "retard" and examen.lire("c1")["actuel"]["i"] == 1
    monkeypatch.setattr(examen.time, "time", lambda: t + 5000)                 # page fermée : l'examen se termine seul
    assert examen.etat("c1")["etat"] == "correction" and not examen.occupe(None)
    examen.corriger("c1", None)
    assert examen.lire("c1")["essais"][-1]["justes"] == 0


def test_plus_de_temps(modele):
    finir_cours(); preparer(); examen.commencer("c1", None, True)
    assert examen.etat("c1")["duree"] == 2 * examen.TEMPS["choix"]
    assert repondre_tout()["essais"][-1]["plus"] and examen.acquis(None)[0]["plus"]


def test_trois_sorties(modele):
    finir_cours(); preparer(); examen.commencer("c1", None, False)
    examen.sortie("c1"); examen.sortie("c1")
    assert examen.etat("c1")["sorties"] == 2
    examen.sortie("c1"); examen.corriger("c1", None)
    b = examen.lire("c1")["essais"][-1]
    assert b["arret"] == "sorties" and b["score"] == 0 and b["lignes"] == []    # ni validation ni correction


def test_calcul_illisible_se_reecrit(monkeypatch):
    async def demander(runtime, corps):
        return "REPONSE: 0.1667" if "REPONSE: suivi" in corps["messages"][-1]["content"] else json.dumps({**CALCUL, "statement": f"Dé {time.perf_counter_ns()} ?"})
    monkeypatch.setattr(contexte, "_demander", demander)
    monkeypatch.setattr(cours, "_juger_calcul", lambda r, a, t: None if r == "???" else r == a)
    finir_cours(); preparer(); examen.commencer("c1", None, False)
    q = examen.etat("c1")["question"]["id"]
    assert examen.repondre("c1", q, "???") == "illisible" and examen.etat("c1")["i"] == 0
    assert examen.repondre("c1", q, "0.2") is None and examen.etat("c1")["i"] == 1    # fausse : rien n'est dit


def test_notion_sans_question_fiable(monkeypatch):
    async def demander(runtime, corps):
        return "pas de JSON"
    monkeypatch.setattr(contexte, "_demander", demander)
    finir_cours(); preparer()
    assert examen.etat("c1")["etat"] == "echec" and "Boucles" in examen.etat("c1")["manquent"]


def test_plan_change_et_redemarrage(modele):
    finir_cours(); preparer()
    cours.creer("c1", None, {**PLAN, "chapters": [{"title": "Autre", "lessons": ["a1", "b1", "c1"]}]})
    assert examen.lire("c1")["actuel"] is None
    finir_cours(); preparer(); examen.commencer("c1", None, False)
    examen._EN_COURS.clear()                                                   # Seydam redémarre pendant l'examen
    assert examen.etat("c1")["etat"] == "encours" and examen.occupe(None)


def test_routes(modele, monkeypatch):
    conv = {"id": "c1", "owner": None, "messages": []}
    monkeypatch.setattr(store, "get", lambda cid: conv if cid == "c1" else None)
    finir_cours(); preparer()
    c = TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555), headers=H)
    u = "/api/cours/c1/examen"
    assert c.get("/api/cours/c1").json()["examen"] == {"ouvert": True, "reussi": False, "etat": "pret", "oral": False}
    assert c.get(u).json()["etat"] == "pret" and c.post(u, json={"action": "rien"}).status_code == 400
    assert c.post(u, json={"action": "commencer"}).json()["question"]
    with pytest.raises(server.HTTPException, match="examen") as refus:         # toute question passe par là, quel que soit l'appareil
        asyncio.run(server._preparer({"content": "Aide-moi"}, {}, conv, "m"))
    assert refus.value.status_code == 409
    assert c.post("/api/assistant", json={"phrase": "aide-moi"}).status_code == 409
    e = c.post(u, json={"action": "abandonner"}).json()
    assert e["etat"] is None and e["dernier"]["arret"] == "abandon" and c.get("/api/cours").json()["acquis"] == []
    cours_autre = cours.lire("c1"); cours_autre["owner"] = "autre"; cours._ecrire("c1", cours_autre)
    assert c.get(u).status_code == 403
