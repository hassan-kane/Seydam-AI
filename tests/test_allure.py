"""Demandes dosées selon la vitesse réelle de la machine (seydam/allure.py)."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from seydam import agent, allure, config  # noqa: E402


@pytest.fixture(autouse=True)
def propre(monkeypatch, tmp_path):
    monkeypatch.setattr(config.P, "home", tmp_path)
    monkeypatch.setattr(allure, "_vues", None); allure._lus.clear()


def _etat(pp, tg, mesure=False):
    return {"plans": {"m": {"measured": {"pp": pp, "tg": tg}} if mesure else {"estimates": {"pp": pp, "tps": tg}}}}


def test_dosage_selon_la_vitesse():
    vive, lente = allure.de(_etat(1500, 80), {"model": "m"}, True), allure.de(_etat(40, 4), {"model": "m"}, True)
    assert vive["niveau"] == "vive" and vive["morceau"] == 60000 and vive["outil"] == 12000 and not vive["consigne"]
    assert lente["niveau"] == "lente" and allure.PLANCHER <= lente["morceau"] < 8000 and lente["outil"] == 4000 and "étapes" in lente["consigne"]
    moyenne = allure.de(_etat(300, 15), {"model": "m"})
    assert moyenne["niveau"] == "moyenne" and lente["morceau"] < moyenne["morceau"] < 60000 and not moyenne["consigne"]
    # fournisseur distant, ou vitesse inconnue : rien n'est réduit
    assert allure.de(_etat(40, 4), {"model": "m", "remote": "x"})["morceau"] == 60000
    assert allure.de({}, {"model": "m"})["niveau"] == "vive"


def test_vitesse_apprise():
    allure.noter("m", {"prompt_n": 20, "prompt_per_second": 5, "predicted_n": 3, "predicted_per_second": 1})
    assert not allure.vitesses({}, "m")["vu"]                      # trop court : ignoré
    allure.noter("m", {"prompt_n": 2000, "prompt_per_second": 100, "predicted_n": 200, "predicted_per_second": 5})
    allure.noter("m", {"prompt_n": 10, "prompt_per_second": 9, "predicted_n": 200, "predicted_per_second": 15})
    v = allure.vitesses(_etat(9000, 90, True), "m")                 # le vécu passe avant la mesure de l'optimiseur
    assert v == {"pp": 100, "tg": 8, "vu": True}
    assert json.loads((config.P.home / "vitesses.json").read_text()) == {"m": {"pp": 100, "tg": 8.0}}


def test_delais_et_attente():
    lente, vive = allure.de(_etat(20, 3), {"model": "m"}), allure.de(_etat(1500, 80), {"model": "m"})
    assert allure.patience(vive, 60000) == 600 and allure.patience(lente, 60000) > 1000 * 2   # 20 000 jetons à 20/s = 1 000 s de lecture
    assert allure.patience({}, 10 ** 9) == 600 and allure.facteur(vive) == 1 and allure.facteur(lente) == 6
    assert allure.attente(lente, "c", "m", 6000) == 100               # 2 000 jetons à 20/s
    assert allure.attente(lente, "c", "m", 6300) == 0                 # le début est déjà lu : quelques secondes seulement
    assert allure.attente(lente, "c", "autre", 6300) > 0 and allure.attente(vive, "d", "m", 6000) == 0


def test_dans_une_reponse(monkeypatch):
    """Machine lente : l'attente est annoncée, la consigne jointe, et la vitesse vue est retenue."""
    import httpx
    vus = {}
    ligne = {"choices": [{"delta": {"content": "Bonjour."}, "finish_reason": "stop"}],
             "timings": {"prompt_n": 900, "prompt_per_second": 30.0, "predicted_n": 40, "predicted_per_second": 4.0}}

    def repond(req):
        vus["corps"] = json.loads(req.content)
        return httpx.Response(200, text=f"data: {json.dumps(ligne)}\n\ndata: [DONE]\n\n")
    vrai = httpx.AsyncClient

    def client(*a, **k):
        vus.setdefault("delai", k.get("timeout"))
        return vrai(*a, **{**k, "transport": httpx.MockTransport(repond)})
    monkeypatch.setattr(agent.httpx, "AsyncClient", client)
    conv = {"id": "a" * 16, "messages": [{"role": "user", "content": "Explique " + "la photosynthèse " * 200}]}

    async def tout():
        return [e async for e in agent.run(conv, {**_etat(20, 3), "kits": {}}, {"port": 1, "ctx": 32768, "model": "m", "vision": False}, {})]
    ev = asyncio.run(tout())
    assert next(e for e in ev if e["type"] == "lecture")["s"] >= 12 and ev[-1]["type"] == "done"
    assert "ordinateur est lent" in vus["corps"]["messages"][0]["content"] and vus["delai"].read > 1000
    assert allure.vitesses({}, "m") == {"pp": 30.0, "tg": 4.0, "vu": True}
