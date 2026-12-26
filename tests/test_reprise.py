"""Reprise d'une réponse après un arrêt, et place du modèle sur la carte graphique."""
import time

from seydam import reprise
from seydam.optimizer import selon_libre
from seydam.util import GiB

MIO = 1024 * 1024
MOE = {"layers": 24, "vocab": 201088, "kvHeads": 8, "headDim": 64, "moe": True, "denseFraction": 0.1, "params": 20.9, "activeParams": 3.6}
DENSE = {"layers": 32, "vocab": 32000, "kvHeads": 8, "headDim": 128}


def test_ce_qui_peut_reprendre():
    q = {"role": "user", "content": "q"}
    r = lambda **k: {"role": "assistant", "content": "", "interrupted": True, **k}  # noqa: E731
    assert reprise.possible({"messages": [q, r()]}) and reprise.possible({"messages": [q]})
    assert not reprise.possible({"messages": [q, r(tools=[{"name": "create_document"}])]})   # une action n'est jamais refaite
    assert not reprise.possible({"messages": [q, r(content="x" * 700)]})
    assert not reprise.possible({"messages": [q, r()], "workspace": {"path": "C:/x"}})
    assert not reprise.possible({"messages": [q, {"role": "assistant", "content": "fini"}]}) and not reprise.possible(None)


def test_une_seule_reprise_et_pas_trop_tard(monkeypatch, tmp_path):
    monkeypatch.setattr(reprise, "P", type("P", (), {"home": tmp_path}))
    reprise.noter("a", "u", {"learn": None}); reprise.noter("b", "u", {}); reprise.noter("c", "u", {})
    reprise.oublier("b")
    d = reprise._lire(); d["c"]["ts"] = time.time() - 7200; reprise._ecrire(d)
    assert list(reprise.prendre()) == ["a"] and reprise.prendre() == {}


def test_modele_place_selon_la_memoire_libre():
    p = {"mode": "moe-hybrid", "ngl": 999, "nCpuMoe": 1, "ctx": 32768, "ubatch": 512, "kvType": "q8_0", "fileBytes": 12_109_566_624}
    serre, large = selon_libre(MOE, p, 11000 * MIO), selon_libre(MOE, p, 24 * GiB)
    assert large is p and 3 <= serre["nCpuMoe"] <= 10 and p["nCpuMoe"] == 1   # le plan enregistré n'est pas modifié
    assert selon_libre(MOE, p, 8000 * MIO)["nCpuMoe"] > serre["nCpuMoe"]
    g = {"mode": "gpu", "ngl": 999, "nCpuMoe": 0, "ctx": 8192, "ubatch": 512, "kvType": "q8_0", "fileBytes": int(6 * GiB)}
    assert selon_libre(DENSE, g, 9 * GiB) is g and selon_libre(DENSE, g, None) is g
    q = selon_libre(DENSE, g, 5 * GiB)
    assert q["mode"] == "hybrid" and 0 < q["ngl"] < 32
