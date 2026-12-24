"""Réponses jamais coupées en silence, et moteur jamais rechargé pendant une réponse."""
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_auth import app, client, home  # noqa: E402,F401 - fixtures
from test_taches import LONG, _open, _wait_done, srv  # noqa: E402,F401

ENTIER = " ".join(f"mot{i:03d}" for i in range(120))


def _reponse(b, texte):
    _e, cid, tid = _open(b, texte)
    fin = _wait_done(b, tid)
    return fin, [m for m in httpx.get(f"{b}/api/conversations/{cid}").json()["messages"] if m["role"] == "assistant"], cid


@pytest.mark.parametrize("cas", ["limite", "repete", "chute", "pense"])
def test_reponse_coupee_reprise_seule(srv, cas):
    """Limite de longueur, suite qui répète la fin, connexion perdue, réflexion qui prend toute la place : texte entier."""
    fin, msgs, _ = _reponse(srv["base"], f"Écris tout [coupe {cas}]")
    assert fin["status"] == "done" and len(msgs) == 1
    assert msgs[0]["content"].strip() == ENTIER and not msgs[0].get("coupee")


def test_reponse_toujours_coupee_est_signalee(srv):
    fin, msgs, _ = _reponse(srv["base"], "Écris tout [coupe toujours]")
    assert msgs[0]["coupee"] is True and ENTIER.startswith(msgs[0]["content"].strip()) and len(msgs[0]["content"]) >= 100  # cinq morceaux


def test_reponse_arretee_est_signalee(srv):
    b = srv["base"]
    _e, cid, tid = _open(b, LONG)
    httpx.post(f"{b}/api/tasks/{tid}/stop")
    assert _wait_done(b, tid)["status"] == "stopped"
    m = httpx.get(f"{b}/api/conversations/{cid}").json()["messages"][-1]
    assert m["role"] == "assistant" and m["coupee"] is True and "interrupted" not in m


def test_raccord():
    from seydam.agent import raccorder
    assert raccorder("Le chat dort sur le canapé", "sur le canapé et ronronne") == " et ronronne"
    assert raccorder("Le chat", " dort") == " dort"
    assert raccorder("a", "a b") == "a b"  # trop court pour être une répétition
    assert raccorder("```python\nx = 1\n", "```python\ny = 2\n") == "y = 2\n"
    assert raccorder("```python\nx = 1\n```\n", "```js\nz\n") == "```js\nz\n"  # bloc fermé : le nouveau est gardé


def test_moteur_reserve_sans_couper():
    from seydam import taches
    mot = taches.Moteur(lambda: 1)
    with mot.compter():
        assert not mot.reserver()  # une réponse est en cours : rien n'est rechargé
        fait = []
        f = threading.Thread(target=lambda: fait.append(mot.reserver_ou_attendre(5)))
        f.start(); time.sleep(0.3)
        assert not fait
    f.join(3)
    assert fait == [True] and mot.excl
    assert not mot.reserver()  # déjà réservé
    mot.rendre(True)
    assert not mot.occupe()


def test_prechargement_n_arrete_pas_une_reponse(app, monkeypatch):
    """La réponse commence entre la vérification et le chargement : le chargement renonce."""
    from seydam import server as S
    lances = []
    monkeypatch.setattr(S.RT, "launch", lambda mid, remember=True: lances.append(mid) or True)
    monkeypatch.setattr(S.RT, "loaded_local", lambda: "a")
    with S.taches.TACHES.moteur.compter():
        assert S._charger("b", True, False) is None and lances == []
        assert S._charger("a", True, False) is True  # déjà chargé : rien à recharger
    assert S._charger("b", True, False) is True and lances == ["a", "b"]
    assert not S.taches.TACHES.moteur.occupe()


def test_repli_local_le_plus_vite_pret():
    from seydam import providers
    st = {"models": [{"id": "gros"}, {"id": "vif"}], "plans": {"gros": {"loadS": 19.8}, "vif": {"loadS": 5.2}}, "choice": {"default": {"id": "gros"}}}
    assert providers.fallback_order(st, "@x/y") == ["vif", "gros"]
    assert providers.fallback_order(st, "@x/y", "gros") == ["gros", "vif"]  # déjà chargé : immédiat


def test_consignes_stables_d_une_minute_a_l_autre(home, monkeypatch):
    """Le moteur local garde en mémoire ce qui n'a pas changé : l'heure ne doit pas être au début."""
    import datetime as dt

    from seydam import agent
    vus = []
    for minute in (10, 11):
        class Horloge(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, 24, 21, minute)
        monkeypatch.setattr(agent.dt, "datetime", Horloge)
        msgs, _ = agent.build_messages({"messages": [{"role": "user", "content": "Quelle heure est-il ?"}]}, {}, False, 8192, 512, "")
        vus.append(msgs)
    assert vus[0][0] == vus[1][0]
    assert vus[0][-1]["content"].endswith("[2026-12-24 21:10]") and vus[1][-1]["content"].endswith("[2026-12-24 21:11]")
