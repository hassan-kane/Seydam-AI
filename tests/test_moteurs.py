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


@pytest.mark.parametrize("cas", ["limite", "repete", "chute", "pense", "vide", "boucle"])
def test_reponse_coupee_reprise_seule(srv, cas):
    """Limite de longueur, suite qui répète la fin, connexion perdue, réflexion qui prend toute la place, réponse vide,
    appel d'outil qui s'emballe : texte entier."""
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


def test_appel_qui_s_emballe():
    from seydam import agent
    assert agent.emballe('{"code": "' + "ab" * 700) and agent.emballe("x" + " ?" * 900)
    assert not agent.emballe('{"code": "' + "".join(f"ligne {i}\\n" for i in range(400))) and not agent.emballe("-" * 300)
    tc = {"function": {"arguments": '{"code": "abab'}}
    agent.appel_lisible(tc, None)
    assert tc["function"]["arguments"] == "{}"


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


def test_dossier_vide_visible(tmp_path):
    """Un sous-dossier qui vient d'être créé apparaît dans la liste complète : sinon le modèle le recrée sans fin."""
    from seydam import paillasses, workspace
    (tmp_path / "images").mkdir()
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    vu = workspace.Workspace(str(tmp_path), "c").t_list_files(recursive=True)[0]
    assert "images/  (vide)" in vu and "a.txt" in vu
    assert not paillasses.choisir("Range ces fichiers dans des sous-dossiers.") and paillasses.choisir("Simule un lancer de dés")[0][0] == "hasard"


def test_raisonnement_rendu_avec_l_appel():
    """GPT-OSS a besoin de relire son raisonnement entre deux outils (20 échecs sur 20 sans lui, 0 sur 20 avec)."""
    from seydam import agent, contexte
    tc, oss = [{"function": {"name": "move_path", "arguments": "{}"}}], {"chat_template_kwargs": {"reasoning_effort": "low"}}
    assert agent.raisonnement_garde(" Je range a.txt. ", tc, {}) == "Je range a.txt."
    assert "move_path" in agent.raisonnement_garde("", tc, oss) and agent.raisonnement_garde("", tc, {}) == ""
    assert len(agent.raisonnement_garde("a" * 9000, tc, oss)) < 1700
    assert contexte.taille([{"role": "assistant", "content": None, "reasoning_content": "abc", "tool_calls": tc}]) == 5


def test_modification_avec_numeros_de_ligne(tmp_path):
    from seydam import workspace
    ws = workspace.Workspace(str(tmp_path), "c")
    for fin in ("\n", "\r\n"):
        (tmp_path / "p.html").write_bytes(f"<ul>{fin}</ul>{fin}</body>{fin}".encode())
        ws.t_edit_file("p.html", "</ul>\n    3│</body>", "</ul>\n<p>ici</p>\n    3│</body>")
        assert (tmp_path / "p.html").read_bytes().decode() == f"<ul>{fin}</ul>{fin}<p>ici</p>{fin}</body>{fin}"


def test_mots_courants_enonce_et_analyse():
    from seydam import cours, equipe, paillasses
    for t in ("Définition et utilisation courante des pourcentages", "Trouve une solution à cette erreur", "Écris une fonction de base", "Traduis cette image du système"):
        assert paillasses.choisir(t) == [], t
    assert paillasses.choisir("Le courant électrique et la loi d'Ohm")[0][0] == "circuit" and paillasses.choisir("Étude de fonction")[0][0] == "fonction"
    e = cours._sans_reponse("3 pommes sur 5.\n\n**Réponse attendue** : 60 % (sans unité, arrondi à l'entier le plus proche).")
    assert "60" not in e and "arrondi" in e and cours._sans_reponse("Trouve la solution : x + 2 = 5") == "Trouve la solution : x + 2 = 5" and "5 g" in cours._sans_reponse("Solution : 5 g de sel dans 1 L.\nConcentration ?")
    assert equipe.lecture_seule("Analyse ce dossier en trois parties") and not equipe.lecture_seule("Analyse ce dossier et corrige les fautes") and not equipe.lecture_seule("Crée un site")


def test_competence_reconnue_a_son_nom():
    from seydam import skills
    s = {"name": "Compte rendu en trois parties", "description": "", "examples": []}
    assert skills.score("Fais le compte rendu d'une réunion fictive sur le lancement d'un site web.", s) >= 0.6
    assert skills.score("Rends-moi compte des trois parties du match", s) < 0.9
