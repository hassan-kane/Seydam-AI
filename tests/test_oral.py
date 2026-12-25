"""Épreuve orale des cours de langue : après l'écrit, transcrite ici, jugée sur le sens, sans jamais croire la page."""
import asyncio
import json

import pytest
from test_cours import PLAN, lieu  # noqa: F401

from seydam import contexte, cours, examen, oral
from seydam.kits import tts, vad, voice

LIRE = ["We live in a big house.", "She likes red apples very much.", "The weather is nice this morning."]
DIRE = ["What do you do at the weekend?", "Where would you like to travel?", "What did you eat this morning?"]


@pytest.fixture(autouse=True)
def pret(monkeypatch):
    examen._EN_COURS.clear(); examen._PREPARE.clear(); oral._JUGE.clear()
    monkeypatch.setattr(oral, "manque", lambda: None)
    monkeypatch.setattr(voice, "preload", lambda: True)
    monkeypatch.setattr(vad, "analyse", lambda w: {"ok": w != b"silence", "speech": 1.0, "trimmed": w})
    monkeypatch.setattr(voice, "detect_language", lambda w, l: {"lang": "fr", "p": 0.95} if w == b"francais" else {"lang": "en", "p": 0.9})
    monkeypatch.setattr(voice, "transcribe_turn", lambda w, *a: {"text": w.decode()})
    yield
    examen._EN_COURS.clear(); examen._PREPARE.clear(); oral._JUGE.clear()


@pytest.fixture
def modele(monkeypatch):
    m = {"avis": lambda t: {"on_topic": True, "understandable": True, "correction": ""}, "vu": []}

    async def demander(runtime, corps):
        t = corps["messages"][0]["content"]
        m["vu"].append(t)
        return json.dumps({"read": ["I have 3 cats at home.", *LIRE], "ask": ["Not a question here.", *DIRE]} if "Tu prépares" in t else m["avis"](t))
    monkeypatch.setattr(contexte, "_demander", demander)
    return m


def cours_reussi(matiere="Anglais"):
    cours.creer("c1", None, {**PLAN, "subject": matiere})
    examen._ecrire("c1", {**examen.lire("c1"), "reussi": True})
    examen._ajouter_acquis(None, {"id": "c1", "matiere": matiere, "niveau": "debutant", "date": 1, "notions": []})


def commencer():
    async def go():
        examen.lancer("c1", None, {"model": "m"}, {}, True)
        await examen._PREPARE["c1"]
    asyncio.run(go())
    examen.commencer("c1", None, False)


def passer(dire):
    while (e := examen.etat("c1"))["etat"] == "encours":
        r = dire(e["question"])
        if r is None:
            examen.repondre("c1", e["question"]["id"], None)
        else:
            assert oral.repondre("c1", e["question"]["id"], r.encode()) is None

    async def juger():
        async def trouver():
            return {"model": "m"}
        oral.corriger("c1", None, trouver)
        await oral._JUGE["c1"]
    asyncio.run(juger())
    return examen.lire("c1")["oral"]


BIEN = lambda q: q["enonce"] if q["genre"] == "lire" else "I go to the park with my friends"  # noqa: E731


def test_l_ecran_ne_voit_jamais_la_preparation_interrompue(modele, monkeypatch):
    cours_reussi()
    vrai, vus = examen._ecrire, []
    monkeypatch.setattr(examen, "_ecrire", lambda cid, d: (vus.append((d["actuel"]["etat"], cid in examen._PREPARE)), vrai(cid, d)))
    commencer()
    assert ("pret", True) in vus


def test_seulement_apres_l_ecrit_et_pour_une_langue(modele):
    cours.creer("c1", None, {**PLAN, "subject": "Anglais"})
    with pytest.raises(examen.ExamenError, match="examen écrit"):
        examen.verifier_ouverture("c1", True)
    cours_reussi("Python")
    with pytest.raises(examen.ExamenError, match="cours de langue"):
        examen.verifier_ouverture("c1", True)
    assert examen.etat("c1")["oral"] is None


def test_reussie_puis_au_profil(modele):
    cours_reussi(); commencer()
    q = examen.lire("c1")["actuel"]["questions"]
    assert [x["enonce"] for x in q] == LIRE + DIRE            # chiffre et fausse question écartés
    e = examen.etat("c1")
    assert e["oral"]["actif"] and e["question"]["genre"] == "lire" and DIRE[0] not in json.dumps(e)
    assert examen.occupe(None)
    o = passer(BIEN)
    assert o["reussi"] and o["essais"][-1]["lu"] == o["essais"][-1]["dit"] == 3 and not examen.occupe(None)
    assert examen.lire("c1")["reussi"] and examen.acquis(None)[0]["oral"] and "oral compris" in examen.pour_modele(None)
    with pytest.raises(examen.ExamenError, match="déjà réussi"):
        examen.verifier_ouverture("c1", True)


def test_deux_sur_trois_dans_chaque_partie(modele, monkeypatch):
    cours_reussi(); commencer()
    modele["avis"] = lambda t: {"on_topic": "travel" in t.split("Question :")[-1], "understandable": True, "correction": "I go there."}
    o = passer(BIEN)
    assert not o["reussi"] and (o["essais"][-1]["lu"], o["essais"][-1]["dit"]) == (3, 1) and o["essais"][-1]["lignes"][-1]["correction"] == "I go there."
    assert examen.lire("c1")["reussi"] and "oral" not in examen.acquis(None)[0]     # l'écrit reste acquis
    with pytest.raises(examen.ExamenError, match="dix minutes"):
        examen.verifier_ouverture("c1", True)
    monkeypatch.setattr(examen, "ATTENTE_S", 0)
    examen.verifier_ouverture("c1", True)


def test_la_page_ne_peut_pas_repondre_a_la_place_de_la_voix(modele):
    cours_reussi(); commencer()
    e = examen.etat("c1")
    examen.repondre("c1", e["question"]["id"], e["question"]["enonce"])
    assert examen.lire("c1")["actuel"]["reponses"] == [None]


def test_silence_et_autre_langue_se_refont(modele):
    cours_reussi(); commencer()
    assert oral.repondre("c1", "o0", b"silence") == "silence" and examen.etat("c1")["i"] == 0
    assert oral.repondre("c1", "o5", b"x") == "retard"
    for _ in range(3):
        examen.repondre("c1", examen.etat("c1")["question"]["id"], None)
    assert oral.repondre("c1", "o3", b"francais") == "langue" and examen.etat("c1")["i"] == 3


def test_le_temps_de_transcription_est_rendu(modele, monkeypatch):
    cours_reussi(); commencer()
    import time
    t = [time.time()]
    monkeypatch.setattr(time, "time", lambda: t[0])

    def lent(w, *a):
        t[0] += 80
        assert examen.etat("c1")["i"] == 0        # la page demande l'état pendant ce temps : rien n'est perdu
        with pytest.raises(examen.ExamenError, match="écoute déjà"):
            oral.repondre("c1", "o0", b"encore")
        return {"text": ""}
    monkeypatch.setattr(voice, "transcribe_turn", lent)
    assert oral.repondre("c1", "o0", b"bla") == "silence"
    e = examen.etat("c1")
    assert e["i"] == 0 and e["reste"] >= 58
    monkeypatch.setattr(voice, "transcribe_turn", lambda *a: (_ for _ in ()).throw(RuntimeError("arrêtée")))
    with pytest.raises(RuntimeError):
        oral.repondre("c1", "o0", b"bla")
    assert "recu" not in examen.lire("c1")["actuel"]     # la personne peut recommencer


def test_modele_en_panne_n_est_pas_une_faute(modele):
    cours_reussi(); commencer()
    modele["avis"] = lambda t: {"rien": 1}
    o = passer(BIEN)
    assert o["essais"][-1]["arret"] == "juge" and not o["reussi"]
    examen.verifier_ouverture("c1", True)                # sans attendre dix minutes


def test_sorties_et_rien_dit(modele):
    cours_reussi(); commencer()
    for _ in range(3):
        examen.sortie("c1")
    assert passer(BIEN)["essais"][-1]["arret"] == "sorties"


def test_mots_reconnus():
    assert oral.reconnus("Où est la gare ?", "ou est la gare") == 1
    assert oral.reconnus(LIRE[0], "We live in a pig house") >= 0.7 > oral.reconnus(LIRE[0], "we like it")
    assert oral.reconnus("أين المحطة", "اين المحطة") == 1


def test_routes(modele, monkeypatch):
    from fastapi.testclient import TestClient

    from seydam import cours_web, server, store
    cid, conv = "c1", {"id": "c1", "owner": None, "messages": []}
    monkeypatch.setattr(store, "get", lambda x: conv if x == cid else None)
    cours.creer(cid, None, {**PLAN, "subject": "Anglais"})
    examen._ecrire(cid, {**examen.lire(cid), "reussi": True})

    async def moteur(_cid):
        return {"model": "m"}
    monkeypatch.setattr(cours_web, "_runtime", moteur)
    import time
    with TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5000), headers={"Origin": "http://localhost"}) as c:
        def attendre(etat):
            for _ in range(200):
                e = c.get(f"/api/cours/{cid}/examen").json()
                if e["etat"] == etat:
                    return e
                time.sleep(0.02)
            raise AssertionError(e)
        assert c.post(f"/api/cours/{cid}/examen", json={"action": "preparer", "oral": True}).status_code == 200
        attendre("pret")
        e = c.post(f"/api/cours/{cid}/examen", json={"action": "commencer"}).json()
        u = f"/api/cours/{cid}/examen/oral?id="
        assert c.post(u + "o0", content=b"x" * (oral.OCTETS_MAX + 1)).status_code == 413
        assert c.post(u + "o0", content=b"silence").json()["dit"] == "silence"
        while e["etat"] == "encours":
            e = c.post(u + e["question"]["id"], content=BIEN(e["question"]).encode()).json()
        assert attendre(None)["oral"]["reussi"]
