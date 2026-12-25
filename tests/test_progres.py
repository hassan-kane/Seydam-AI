"""Progrès : corrections privées à chaque compte, essai isolé, rien d'appliqué sans essai ni accord, retour arrière, veille."""
import asyncio
import json

import pytest

from seydam import auth, config, errors, progres, skills
from seydam.kits import learn


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    h = tmp_path / "h"; h.mkdir()
    monkeypatch.setattr(config.P, "home", h)
    monkeypatch.setattr(learn, "_index", None)
    learn._anciens.clear()
    return h


def corr(n, uid=None, rating="down", correction="Réponds en trois points."):
    learn.record(f"c{n}", 1, f"Question numéro {n} sur les contrats", "Un long texte.", rating, correction, None, uid)


REP = json.dumps({"progres": [{"titre": "Trois points", "pourquoi": "Tu demandes toujours trois points.", "competence": None, "description": "Questions sur les contrats",
                              "consignes": "Réponds en trois points.", "cas": [1, 2, 99, "x"]}, {"titre": "Sans preuve", "consignes": "x", "cas": []}, "bruit"]})


def proposer(uid=None, comps=()):
    cas = progres.a_etudier(uid)
    p = progres.comprendre("Voici : " + REP, cas, list(comps))
    progres.ajouter(uid, p)
    return p[0]


def essai(p, bonnes):
    """bonnes(question, avec) → le modèle répond-il bien ?"""
    async def repondre(q, s):
        return "bien" if bonnes(q, bool(s) and "trois points" in s["instructions"]) else "mal"

    async def juger(m):
        a, b = (m.split(f"Réponse {x} :\n")[1].split("\n")[0] for x in "AB")
        return "**Réponse A**" if (a, b) == ("bien", "mal") else "B." if (a, b) == ("mal", "bien") else "EGAL"
    r = asyncio.run(progres.essayer(p, progres.questions(p, None), repondre, juger))
    return progres.changer(None, p["id"], essai=r)


def test_corrections_privees(monkeypatch):
    monkeypatch.setattr(auth, "legacy_owner", lambda: "chef")
    corr(1, "awa"); corr(2, None)
    assert [x["convId"] for x in learn.avis("awa")] == ["c1"] and [x["convId"] for x in learn.avis(None)] == ["c2"]
    vus = []
    monkeypatch.setattr(learn, "_idx", lambda: type("I", (), {"search": lambda s, q, k, flt: vus.extend(d for d in docs if flt(d)) or []})())
    docs = [{"key": "c1:1", "owner": "awa"}, {"key": "c2:1", "owner": None}, {"key": "perdue:1"}]
    monkeypatch.setattr(auth, "load", lambda: {"users": {"chef": {}, "awa": {}}})
    learn.examples("x", owner="awa"); assert vus == docs[:1]
    vus.clear(); learn.examples("x"); assert vus == docs[1:2]      # avis d'une conversation supprimée : à personne quand il y a plusieurs comptes


def test_parcours_nouvelle_competence():
    corr(1); corr(2); corr(3, rating="up", correction=None)
    p = proposer()
    assert len(p["cles"]) == 2 and len(progres.liste(None)) == 1 and progres.a_etudier(None) == []     # déjà étudiées : pas reproposées
    with pytest.raises(progres.ProgresError, match="Essaie d'abord"):
        progres.appliquer(None, p["id"])
    p = essai(p, lambda q, avec: avec or "numéro 3" in q)
    assert (p["essai"]["mieux"], p["essai"]["pareil"], p["essai"]["pire"]) == (2, 1, 0)
    p = progres.appliquer(None, p["id"])
    s = skills.get(p["creee"])
    assert s["instructions"] == "Réponds en trois points." and s["auto"] and set(s["tools"]) == set(skills.TOOLS)
    with pytest.raises(progres.ProgresError):
        progres.appliquer(None, p["id"])
    progres.annuler(None, p["id"])
    assert skills.get(s["id"]) is None and progres.trouver(None, p["id"])["etat"] == "annulee"


def test_essai_qui_abime_ne_s_applique_pas():
    corr(1); corr(2); corr(3, rating="up", correction=None)
    p = essai(proposer(), lambda q, avec: avec != ("numéro 3" in q))       # corrige deux réponses, en abîme une validée
    assert (p["essai"]["mieux"], p["essai"]["pire"]) == (2, 1)
    with pytest.raises(progres.ProgresError, match="dégradé"):
        progres.appliquer(None, p["id"])


def test_competence_existante_et_retour():
    global REP
    s = skills.create({"name": "Contrats", "instructions": "Sois bref."}, None)
    avant, REP = REP, REP.replace('"competence": null', f'"competence": "{s["id"]}"')
    try:
        corr(1); corr(2)
        p = essai(proposer(comps=[s]), lambda q, avec: avec)
        progres.appliquer(None, p["id"])
        assert skills.get(s["id"])["instructions"] == "Réponds en trois points." and skills.get(s["id"])["name"] == "Contrats"
        skills.update(s["id"], {"instructions": "À ma façon."})
        with pytest.raises(progres.ProgresError, match="modifié"):
            progres.annuler(None, p["id"])                  # ne jette jamais le travail de la personne
        skills.update(s["id"], {"instructions": p["consignes"]})
        progres.annuler(None, p["id"])
        assert skills.get(s["id"])["instructions"] == "Sois bref."
        p2 = progres.comprendre(REP, progres.learn.avis(None), [])      # compétence d'un autre : jamais visée
        assert p2[0]["competence"] is None
    finally:
        REP = avant


def test_essai_isole_et_panne():
    st = {"kits": {"web": True, "learn": True, "memory": True, "code": True}, "x": 1}
    assert not any(progres.etat_isole(st)["kits"].values()) and st["kits"]["learn"]
    corr(1); corr(2)
    p = proposer()

    async def rien(q, s):
        return ""
    with pytest.raises(progres.ProgresError):
        asyncio.run(progres.essayer(p, progres.questions(p, None), rien, None))
    assert progres.trouver(None, p["id"])["essai"] is None
    with pytest.raises(progres.ProgresError):
        progres.comprendre("désolé", [], [])


def test_messages_connus():
    import inspect
    import re
    from seydam import progres_web
    for m in re.findall(r'ProgresError\("([^"]+)"\)', inspect.getsource(progres) + inspect.getsource(progres_web)):
        assert errors.classify(m)[0], m


RSS = b"""<?xml version="1.0"?><rss><channel><item><title> Faille  X </title><link>https://a.fr/x</link><pubDate>Thu, 24 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Piege</title><link>javascript:alert(1)</link><pubDate>Thu, 24 Dec 2026 10:00:00 +0000</pubDate></item></channel></rss>"""


def test_veille(monkeypatch):
    from seydam import maj
    monkeypatch.setattr(maj, "chercher", dict)
    a = progres.lire_flux(RSS, "ia", "S")
    assert [x["titre"] for x in a] == ["Faille X"]
    with pytest.raises(ValueError):
        progres.lire_flux(b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', "ia", "S")
    assert not progres.veille_due(1e12)                    # éteinte tant que personne ne l'allume
    progres.regler_veille(True); assert progres.veille_due(1e12)

    class R:
        def __init__(self, j=None, content=b""): self.j, self.content = j, content
        def json(self): return self.j
        def raise_for_status(self): pass

    class C:
        def __init__(self, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, u, json):
            envoye.append(json); return R({"results": [{"vulns": [{"id": "GHSA-1"}, {"id": "PYSEC-1"}]}, {}]})
        def get(self, u):
            if "/vulns/" not in u: return R(content=RSS)
            i = u.rsplit("/", 1)[1]
            return R({"summary": "Grave", "aliases": ["CVE-1"], "affected": [{"package": {"name": "pillow"}, "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "13.1"}]}]}]})
    envoye = []
    import httpx
    monkeypatch.setattr(httpx, "Client", C); monkeypatch.setattr(progres, "composants", lambda: [("pillow", "13.0"), ("numpy", "2")])
    r = progres.lancer_veille(); v = progres.veille()
    assert r["notify"] == 1 and len(v["failles"]) == 1 and v["failles"][0]["corrige"] == "13.1" and v["composants"] == 2 and len(v["articles"]) == 2
    assert set(envoye[0]["queries"][0]) == {"package", "version"}
    assert progres.lancer_veille()["notify"] == 0          # déjà signalée


def test_juge_qui_prefere_toujours_la_premiere():
    q = {"question": "q", "reference": "r"}

    async def premiere(m):
        return "A"
    assert asyncio.run(progres.comparer(q, "x", "y", premiere)) == "pareil"     # avis lié à l'ordre : ne compte pas
    assert asyncio.run(progres.comparer(q, "x", " x", None)) == "pareil"
    with pytest.raises(progres.ProgresError):
        progres.lire_verdict("Je ne sais pas")
    assert progres.lire_verdict("Égal") == "egal"


def test_modele_sature_un_instant():
    from seydam import progres_web
    vus = []

    async def appel(message, fois):
        vus.append(1)
        if len(vus) <= fois:
            raise progres.ProgresError(message)
        return "ok"
    sature, quota = "Ce modèle est saturé chez Essai en ce moment.", "Quota dépassé chez Essai pour ce modèle : choisis-en un autre ou réessaie plus tard."
    assert asyncio.run(progres_web.insister(lambda: appel(sature, 2), (0, 0))) == "ok" and len(vus) == 3
    vus.clear()
    with pytest.raises(progres.ProgresError):
        asyncio.run(progres_web.insister(lambda: appel(quota, 9), (0, 0)))
    assert len(vus) == 1        # quota : on n'insiste pas
