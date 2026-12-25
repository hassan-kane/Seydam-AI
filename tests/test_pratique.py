"""Cours de langue pratiqués en conversation : langue reconnue, leçon donnée au partenaire, fautes reprises dans les exercices."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from seydam import auth_web, cours, cours_web, server, store
from seydam.kits import langlearn, voicechat
from test_cours import lieu  # noqa: F401

PLAN = {"subject": "Anglais", "level": "debutant", "chapters": [{"title": "Débuts", "lessons": ["Se présenter", "Le présent simple", "Au restaurant"]}]}
REPONSE = "Nice! Where do you live?\n<note>\nERREUR: I am live in Paris => I live in Paris | pas de « am »\nERREUR: He go => He goes | s\nMOT: live = habiter\n</note>"


@pytest.fixture
def convs(monkeypatch):
    d = {"c1": {"id": "c1", "owner": None, "messages": [{"role": "user", "content": "Leçon 1.1", "lecon": "1.1"}, {"role": "assistant", "content": "TEXTE DE LA LEÇON"}]},
         "v1": {"id": "v1", "owner": None, "messages": [{"role": "user", "content": "Pratiquons"}, {"role": "assistant", "content": "Hi!"},
                                                       {"role": "user", "content": "I am live in Paris"}, {"role": "assistant", "content": REPONSE}]}}
    monkeypatch.setattr(store, "get", d.get)
    cours.creer("c1", None, PLAN)
    return d


@pytest.mark.parametrize("matiere,code", [("Anglais", "en"), ("Apprendre l'anglais", "en"), ("Anglais des affaires", "en"), ("Learn Spanish for beginners", "es"), ("Deutsch A1", "de"),
                                          ("İngilizce", "en"), ("英语", "en"), ("Arabe standard moderne", "ar"), ("Italian cooking", None), ("Histoire de l'arabe", None),
                                          ("Littérature anglaise", None), ("Python", None), ("Intelligence artificielle", None)])
def test_langue_du_cours(matiere, code):
    assert cours.langue_apprise({"matiere": matiere}) == code


def test_consigne_du_partenaire(convs):
    l = cours_web.pour_pratique({"id": "c1", "n": "1.1"})
    p = voicechat.learn_prompt({"lang": "en", "level": "A1", "native": "fr", "lecon": l})
    assert "Se présenter" in p and "TEXTE DE LA LEÇON" in p and "jamais pour un doute" in p
    assert cours_web.pour_pratique({"id": "c1", "n": "9.9"}) is None and cours_web.pour_pratique(None) is None
    with pytest.raises(server.HTTPException):
        cours_web.pour_pratique({"id": "absent", "n": "1.1"})


def test_bilan_revient_au_cours(convs):
    c = TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555), headers={"Origin": "http://localhost"})
    r = c.post("/api/voice/learn/recap", json={"conversationId": "v1", "lang": "en", "level": "A1", "startIndex": 1, "cours": {"id": "c1", "n": "1.1"}}).json()
    assert r["turns"] == 1 and len(r["errors"]) == 2
    l = cours.vue(cours.lire("c1"))
    assert l["langue"] == "en" and l["chapitres"][0]["lecons"][0]["pratique"] == 1 and l["chapitres"][0]["lecons"][1]["pratique"] == 0
    dit = cours._consigne_langue(cours.lire("c1"), "1.1")
    assert "I live in Paris" in dit and "He goes" in dit and '"choice"' in dit
    assert "He goes" not in cours._consigne_langue(cours.lire("c1"), "1.2")
    # mal reconnue : la correction ne compte plus, ni dans le cours ni dans la révision
    assert len(c.post(f"/api/voice/learn/sessions/{r['id']}/retirer", json={"said": "He go"}).json()["errors"]) == 1
    assert "He goes" not in cours._consigne_langue(cours.lire("c1"), "1.1") and "He go" not in str(langlearn.review(None, "en"))
    assert c.post("/api/voice/learn/sessions/absent/retirer", json={"said": "x"}).status_code == 404
    cours.creer("c1", None, {**PLAN, "chapters": [{"title": "Neuf", "lessons": ["Voyager", "Se présenter", "Au restaurant"]}]})   # plan refait : la pratique suit sa leçon
    assert cours.pratique(cours.lire("c1"), "1.2")["tours"] == 1


def test_cours_d_un_autre(convs, monkeypatch):
    def refus(conv, droit):
        if not conv or conv["id"] == "c1":
            raise server.HTTPException(404, "non")
        return conv
    monkeypatch.setattr(auth_web, "conv_access", refus)
    c = TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555), headers={"Origin": "http://localhost"})
    assert c.post("/api/voice/learn/recap", json={"conversationId": "v1", "cours": {"id": "c1", "n": "1.1"}}).status_code == 404
    assert "pratiques" not in cours.lire("c1")


def test_exercices_de_langue_a_choix(convs, monkeypatch):
    vu = []

    async def fabriquer(cid, runtime, consigne, lecon, genre=None):
        vu.append((consigne, genre))
        return None, "non"
    monkeypatch.setattr(cours, "fabriquer", fabriquer)

    async def go():
        return [e async for e in cours.donner("c1", {}, "texte", 1)]
    asyncio.run(go())
    assert vu[0][1] == "choice" and "cours de langue" in vu[0][0]
    cours.creer("c2", None, {**PLAN, "subject": "Python"})
    asyncio.run(_tout(cours.donner("c2", {}, "texte", 1)))
    assert vu[1][1] is None and "cours de langue" not in vu[1][0]


async def _tout(g):
    return [e async for e in g]


def test_releve_de_fin_de_seance(convs, monkeypatch):
    """Le relevé remplace les notes prises au vol ; un doute ou une phrase juste ne compte jamais."""
    import json

    from seydam import contexte

    async def demander(runtime, corps):
        assert "1. I am want a table\n2. purple elephant tax\n3. thank you" in corps["messages"][0]["content"]
        return json.dumps({"errors": [{"n": 1, "fix": "I want a table", "why": "pas de am", "kind": "language"}, {"n": 2, "fix": "People", "why": "?", "kind": "transcription"},
                                      {"n": 3, "fix": "Thank you.", "why": "point", "kind": "language"}, {"n": 9, "fix": "x", "why": "", "kind": "language"}], "words": [{"word": "bill", "meaning": "addition"}]})
    monkeypatch.setattr(contexte, "_demander", demander)
    ms = [{"role": "user", "content": "I am want a table"}, {"role": "assistant", "content": REPONSE}, {"role": "user", "content": "purple elephant tax"}, {"role": "user", "content": "thank you"}]
    r = asyncio.run(langlearn.corriger({"model": "m"}, ms, "en", "fr"))
    assert r["errors"] == [{"said": "I am want a table", "fix": "I want a table", "why": "pas de am"}]
    s = langlearn.recap(ms, "en", "A1", releve=r)
    assert len(s["errors"]) == 1 and [w["word"] for w in s["words"]] == ["live", "bill"]


def test_choix_qui_se_valent_refuses(convs):
    a = {"kind": "choice", "title": "t", "statement": "Demande un café.", "choices": ["I would like a coffee.", "I would like a coffee?"], "answer": "I would like a coffee."}
    with pytest.raises(cours.CoursError, match="ponctuation"):
        cours.exercice("c1", dict(a), False, "1.1")
    with pytest.raises(cours.CoursError, match="contient déjà"):
        cours.exercice("c1", {**a, "statement": "Complète : I would like a coffee", "choices": ["I would like a coffee.", "I am like a coffee."]}, False, "1.1")
