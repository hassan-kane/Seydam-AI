"""Cours d'une discussion : plan, exercices vérifiés avant d'être montrés, correction par l'exécution, droits, demandes au modèle."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from seydam import auth_web, config, contexte, cours, labo, server, store

PLAN = {"subject": "Python", "level": "debutant", "chapters": [
    {"title": "Chapitre 1 : Bases", "lessons": ["1.1 Afficher", "Leçon 2 : Variables", "Types de base : apprenez à déclarer des variables et à comprendre les types"]},
    {"title": "2. Suite", "lessons": [{"title": "Boucles"}, "Exercices pratiques"]}]}
CODE = {"kind": "code", "title": "Double", "statement": "Écris `double(n)`.", "language": "python", "starter": "def double(n):\n    pass", "solution": "def double(n):\n    return 2 * n", "tests": "assert double(2) == 4"}
CHOIX = {"kind": "choice", "title": "Type", "statement": "Type de 3.0 ?", "choices": ["int", "float"], "answer": "float"}
CALCUL = {"kind": "calculation", "title": "Dé", "statement": "Probabilité d'un 6 ?", "answer": "0.1667", "solution": "une face sur six"}


def faux_labo(langue, code, entree="", fichiers=None, duree=60, qui=""):
    """Exécute pour de vrai le petit Python des tests, dans ce processus."""
    sorties = []
    try:
        exec(code, {"print": lambda *a: sorties.append(" ".join(map(str, a)))})  # noqa: S102
        return {"ok": True, "arret": None, "elements": [{"t": "out", "x": "\n".join(sorties)}] if sorties else []}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "arret": None, "elements": [{"t": "err", "x": repr(e)}]}


@pytest.fixture(autouse=True)
def lieu(monkeypatch, tmp_path):
    monkeypatch.setattr(config.P, "home", tmp_path)
    monkeypatch.setattr(config.P, "state", tmp_path / "state.json")
    monkeypatch.setattr(config.P, "conv", tmp_path / "conv", raising=False)
    monkeypatch.setattr(labo, "prete", lambda l: l == "python")
    monkeypatch.setattr(labo, "langues_pretes", lambda: ["python"])
    monkeypatch.setattr(labo, "executer", faux_labo)
    monkeypatch.setattr(labo, "texte", lambda r, n=0: str(r["elements"]))


def test_plan():
    c = cours.creer("c1", None, PLAN)
    assert [(n, l["titre"]) for n, l in cours._lecons(c)] == [("1.1", "Afficher"), ("1.2", "Variables"), ("1.3", "Types de base"), ("2.1", "Boucles")]
    assert [x["titre"] for x in c["chapitres"]] == ["Bases", "Suite"]
    with pytest.raises(cours.CoursError):
        cours.creer("c1", None, {"subject": "x", "chapters": [{"title": "a", "lessons": ["b"]}]})
    cours.marquer("c1", "1.2", True)
    assert dict(cours._lecons(cours.creer("c1", None, PLAN)))["1.2"]["faite"]   # plan refait : l'acquis reste
    assert cours.ouvrir("c1", "9.9") is None and cours.lire("../x") is None


@pytest.mark.parametrize("change, dit", [
    ({"solution": "def double(n):\n    return n"}, "ne passe pas"), ({"solution": ""}, "solution"), ({"starter": CODE["solution"], "statement": "Écris la fonction."}, "réussit déjà"),
    ({"language": "cobol"}, "pas installé"), ({"title": ""}, "title"), ({"tests": "assert triple(1) == 3"}, "triple"), ({"tests": "", "solution": "x = 1"}, "afficher"),
    ({**CHOIX, "answer": "str"}, "answer"), ({**CHOIX, "choices": ["float", "float"]}, "différentes"), ({"kind": "essai"}, "incomplet")])
def test_exercice_refuse(change, dit):
    cours.creer("c1", None, PLAN)
    with pytest.raises(cours.CoursError, match=dit):
        cours.exercice("c1", {**CODE, **change})
    assert not cours.lire("c1")["exercices"]


def test_correction_et_secrets():
    cours.creer("c1", None, PLAN); cours.ouvrir("c1", "1.1")
    ids = [cours.exercice("c1", a)["id"] for a in (CODE, CHOIX, CALCUL)]
    v = json.dumps(cours.vue(cours.lire("c1")))
    assert "return 2" not in v and "assert" not in v and "0.1667" not in v and '"bonne"' not in v
    assert not cours.essayer("c1", ids[0], "def double(n):\n    return n")["reussi"]
    assert not cours.essayer("c1", ids[1], 0)["reussi"] and not cours.essayer("c1", ids[2], "0,5")["reussi"]
    with pytest.raises(cours.CoursError):
        cours.essayer("c1", ids[2], " ")
    for i, bon in zip(ids, ("def double(n):\n    return n + n", 1, "0,1667")):
        r = cours.essayer("c1", i, bon)
        assert r["reussi"] and r["exercice"]["essais"] == 2 and r["exercice"]["solution"]
    assert r["cours"]["faites"] == 1
    assert "1/4 leçons acquises" in cours.situation(cours.lire("c1"))


def test_solution_vue_ne_compte_pas():
    cours.creer("c1", None, PLAN); cours.ouvrir("c1", "1.1")
    i = cours.exercice("c1", CHOIX)["id"]
    assert cours.reveler("c1", i)["exercice"]["solution"] == "float"
    assert cours.essayer("c1", i, 1)["cours"]["faites"] == 0
    cours.oublier_exercices("c1", [i])
    assert not cours.lire("c1")["exercices"]


def test_retours_echappes():
    cours.creer("c1", None, PLAN)
    assert cours.exercice("c1", {**CHOIX, "statement": "Un.\\n\\nDeux."})["enonce"] == "Un.\n\nDeux."
    assert cours._md(r"\nu et $\nabla$", 99) == r"\nu et $\nabla$"


def demander(monkeypatch, reponses, n=1):
    vus = []

    async def faux(runtime, corps):
        vus.append(corps["messages"][-1]["content"])
        r = reponses.pop(0)
        return r if isinstance(r, str) else json.dumps(r)
    monkeypatch.setattr(contexte, "_demander", faux)
    cours.creer("c1", None, PLAN); cours.ouvrir("c1", "1.1")

    async def tout():
        return [e async for e in cours.donner("c1", {"model": "x"}, "La leçon", n) if e["type"] == "tool_end"]
    return asyncio.run(tout()), vus


def test_exercices_demandes_par_seydam(monkeypatch):
    fins, vus = demander(monkeypatch, ["pas de json", {**CODE, "solution": "x"}, "```json\n" + json.dumps(CODE) + "\n```", CHOIX, "float.\nREPONSE: 2"], 2)
    assert [f["summary"] for f in fins] == ["Double", "Type"] and len(cours.lire("c1")["exercices"]) == 2
    assert "JSON" in vus[1] and "ne passe pas" in vus[2] and "À ne pas refaire : Double" in vus[3]
    assert "Seydam" not in vus[4] and '"answer"' not in vus[4]   # le deuxième avis ne voit pas la réponse


def test_deuxieme_avis(monkeypatch):
    fins, vus = demander(monkeypatch, [CHOIX, "REPONSE: 1, 2", CALCUL, "REPONSE: 0.5", CALCUL, "**REPONSE:** 0.1667"])
    assert "exercice" in fins[0] and "1, 2" in vus[2] and "0.5" in vus[4] and len(cours.lire("c1")["exercices"]) == 1


def test_rien_de_fiable(monkeypatch):
    fins, _ = demander(monkeypatch, [{**CODE, "solution": "x"}] * 3)
    assert "exercice" not in fins[0] and "ne passe pas" in fins[0]["stderr"] and not cours.lire("c1")["exercices"]


def test_plan_ecrit_au_lieu_de_l_outil(monkeypatch):
    a, reste = cours.plan_ecrit("Voici :\n```json\n" + json.dumps({"name": "create_course", "arguments": PLAN}) + " }\n```\nBon courage {ami}.")
    assert a == PLAN and reste == "Voici :\n\nBon courage {ami}."
    assert cours.plan_ecrit("rien {ici}") == (None, "rien {ici}")
    reponses = ["pas un plan", json.dumps(PLAN)]

    async def faux(runtime, corps):
        return reponses.pop(0)
    monkeypatch.setattr(contexte, "_demander", faux)

    async def tout(cid, texte):
        return [e async for e in cours.planifier(cid, None, {"model": "x"}, "Je veux apprendre Python", texte)]
    evs = asyncio.run(tout("c2", json.dumps(PLAN)))
    assert evs[1]["cours"] and evs[2] == {"type": "replace", "text": ""} and len(reponses) == 2   # plan récupéré, rien redemandé
    assert asyncio.run(tout("c3", "Bonjour"))[-1]["cours"] and not reponses and cours.lire("c3")


def test_depart_qui_donne_la_reponse():
    cours.creer("c1", None, PLAN)
    assert cours.exercice("c1", {**CODE, "starter": CODE["solution"]})["depart"] == ""


def test_exercice_en_double():
    cours.creer("c1", None, PLAN)
    cours.exercice("c1", CHOIX)
    with pytest.raises(cours.CoursError, match="existe déjà"):
        cours.exercice("c1", {**CHOIX, "title": "type"})


def test_outils_et_droit():
    c = cours.creer("c1", None, PLAN)
    nom = lambda o: [x["function"]["name"] for x in o]
    assert nom(cours.outils(None)) == ["create_course"] and nom(cours.outils(c)) == ["create_exercise", "create_course"] and cours.outils(c, True) == []
    assert "1.2 Variables" in cours.consigne(c)
    assert [x["id"] for x in cours.lister(None)] == ["c1"] and cours.lister("autre") == []


def test_routes(monkeypatch):
    monkeypatch.setattr(store, "get", lambda cid: {"id": "c1", "owner": None, "messages": []} if cid == "c1" else None)
    c = TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555))
    assert c.get("/api/cours/zz").status_code == 404 and c.get("/api/cours/c1").status_code == 404
    cours.creer("c1", None, PLAN); i = cours.exercice("c1", CHOIX)["id"]
    h = {"Origin": "http://localhost"}
    assert c.get("/api/cours/c1").json()["total"] == 4 and len(c.get("/api/cours").json()["cours"]) == 1
    assert c.post(f"/api/cours/c1/exercices/{i}", json={"reponse": 1}, headers=h).json()["reussi"]
    assert c.post("/api/cours/c1/exercices/non", json={"reponse": 1}, headers=h).status_code == 400
    assert c.post("/api/cours/c1/lecon", json={"n": "1.1", "faite": True}, headers=h).json()["faites"] == 1
    assert c.post("/api/cours/c1/lecon", json={"n": "7", "faite": True}, headers=h).status_code == 400

    def refuse(conv, droit):
        raise server.HTTPException(403, "non")
    monkeypatch.setattr(auth_web, "conv_access", refuse)
    assert c.get("/api/cours/c1").status_code == 403 and c.post(f"/api/cours/c1/exercices/{i}", json={"solution": True}, headers=h).status_code == 403


def test_notions_a_connaitre_avant(tmp_path, monkeypatch):
    monkeypatch.setattr(config.P, "home", tmp_path)
    pre = [{"title": "Vecteurs", "why": "Les données sont des vecteurs."}, "Probabilités", {"title": "vecteurs", "why": "double"}, {"why": "sans titre"}]
    c = cours.creer("b" * 12, None, {**PLAN, "prerequisites": pre})
    assert [(p["titre"], p["pourquoi"]) for p in cours.vue(c)["prerequis"]] == [("Vecteurs", "Les données sont des vecteurs."), ("Probabilités", "")]
    assert "Vecteurs (pas encore vue)" in cours.situation(c)
    c = cours.prerequis("b" * 12, 0, "revu")
    assert "Vecteurs (revue)" in cours.situation(c)
    assert cours.creer("b" * 12, None, {**PLAN, "prerequisites": pre})["prerequis"][0]["etat"] == "revu"      # plan refait : rien n'est perdu
    with pytest.raises(cours.CoursError):
        cours.prerequis("b" * 12, 9, "connu")
    ancien = cours.lire("b" * 12); ancien.pop("prerequis")            # cours créé avant cette version
    assert cours.vue(ancien)["prerequis"] is None and "Notions préalables" not in cours.situation(ancien)


def test_lettres_des_choix_retirees():
    a = {"kind": "choice", "statement": "Moyenne ?\n\n- Option A : 8 k€\n- Option B : 7 k€", "choices": ["Option A : 8 k€", "Option B : 7 k€"], "answer": "Option B : 7 k€"}
    cours._sans_lettres(a)
    assert a["choices"] == ["8 k€", "7 k€"] and a["answer"] == "7 k€" and a["statement"] == "Moyenne ?"
    b = {"kind": "choice", "statement": "Que vaut x ?", "choices": ["A) 20", "B) -24"], "answer": "B"}
    cours._sans_lettres(b)
    assert b["choices"] == ["20", "-24"] and b["answer"] == "-24"
    d = {"kind": "choice", "statement": "Lequel ?", "choices": ["A. Turing", "J. von Neumann"], "answer": "A. Turing"}   # des initiales, pas des lettres
    cours._sans_lettres(d)
    assert d["choices"] == ["A. Turing", "J. von Neumann"] and d["answer"] == "A. Turing"
