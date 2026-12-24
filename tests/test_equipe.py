"""Plusieurs agents en parallèle (seydam/equipe.py) : copies isolées, rassemblement sans rien écraser, accord, arrêt."""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_taches import _wait_done, srv  # noqa: E402,F401 - serveur réel, faux moteur

from seydam import equipe  # noqa: E402


# ── Rassemblement (sans serveur) ──────────────────────────────────────────────
def test_fusion_de_deux_versions():
    base = b"a\nb\nc\nd\ne\n"
    assert equipe.fusion3(base, b"A\nb\nc\nd\ne\n", b"a\nb\nc\nd\nE\n") == b"A\nb\nc\nd\nE\n"           # endroits différents
    assert equipe.fusion3(base, b"a\nb\nX\nd\ne\n", b"a\nb\nY\nd\ne\n") is None                          # même ligne
    assert equipe.fusion3(base, b"a\nb\nX\nd\ne\n", b"a\nb\nX\nd\nE\n") == b"a\nb\nX\nd\nE\n"           # même changement : une fois
    assert equipe.fusion3(base, base + b"f\n", base + b"g\n") is None                                    # deux ajouts au même endroit
    assert equipe.fusion3(base, b"a\nc\nd\ne\n", b"a\nb\nc\nd\ne\nf\n") == b"a\nc\nd\ne\nf\n"           # suppression et ajout
    assert equipe.fusion3(b"\0a", b"\0b", b"\0c") is None                                                # binaire
    assert equipe.fusion3(b"a\r\nb\r\nc\r\n", b"A\r\nb\r\nc\r\n", b"a\r\nb\r\nC\r\n") == b"A\r\nb\r\nC\r\n"


def _poser(d: Path, fichiers: dict):
    for rel, t in fichiers.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(t.encode())


def test_copies_et_rassemblement(tmp_path):
    root = tmp_path / "projet"
    _poser(root, {"a.txt": "1\n2\n3\n4\n5\n", "b.txt": "b\n", "c.txt": "c\n", "src/m.py": "x = 1\n", "node_modules/lib/i.js": "lourd", ".git/config": "g"})
    tmp, base, (un, deux) = equipe.copier(root, 2)
    try:
        assert sorted(equipe.fichiers_de(un)) == ["a.txt", "b.txt", "c.txt", "src/m.py"] and not (un / "node_modules").exists()
        _poser(un, {"a.txt": "UN\n2\n3\n4\n5\n", "neuf.txt": "1", "b.txt": "b un\n", "node_modules/x.js": "ignoré"})
        _poser(deux, {"a.txt": "1\n2\n3\n4\nCINQ\n", "b.txt": "b deux\n", "src/m.py": "x = 2\n"})
        (deux / "c.txt").unlink()
        (root / "src/m.py").write_bytes(b"x = 9\n")  # la personne a modifié ce fichier entre-temps
        faits = [(0, equipe.changements(base, un)), (1, equipe.changements(base, deux))]
        plan, conflits = equipe.rassembler(root, base, faits)
        assert plan["a.txt"]["apres"] == b"UN\n2\n3\n4\nCINQ\n" and plan["a.txt"]["agents"] == [0, 1]
        assert plan["neuf.txt"]["apres"] == b"1" and plan["c.txt"]["apres"] is None
        assert plan["b.txt"]["apres"] == b"b un\n"  # le premier passe, le second est rendu à l'agent principal
        assert [(c["agent"], c["path"]) for c in conflits] == [(1, "b.txt"), (1, "src/m.py")] and "src/m.py" not in plan
        assert (root / "a.txt").read_bytes() == b"1\n2\n3\n4\n5\n"  # rien n'est écrit à ce stade
    finally:
        equipe._effacer(tmp, "equipe-test", 0)
    assert not tmp.exists() and (root / "node_modules/lib/i.js").exists()


def test_liens_jamais_suivis(tmp_path):
    dehors = tmp_path / "dehors"; _poser(dehors, {"secret.txt": "s"})
    root = tmp_path / "p"; _poser(root, {"a.txt": "a"})
    try:
        (root / "lien").symlink_to(dehors, target_is_directory=True)
    except OSError:
        import subprocess
        if sys.platform != "win32" or subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "lien"), str(dehors)], capture_output=True).returncode:
            pytest.skip("liens impossibles sur ce système")
    assert list(equipe.fichiers_de(root)) == ["a.txt"]


def test_parties_et_demande(monkeypatch, tmp_path):
    p = {"titre": "A", "consigne": "fais"}
    assert len(equipe.lire_parties({"agents": [p, {"consigne": "autre"}]})) == 2
    for mauvais in ({}, {"agents": [p]}, {"agents": "x"}, {"agents": [p] * 5}, {"agents": [p, {"titre": "vide"}]}):
        with pytest.raises(equipe.EquipeError):
            equipe.lire_parties(mauvais)
    assert equipe.demandee("Fais-le avec trois agents en parallèle") and equipe.demandee("use several agents please")
    assert not equipe.demandee("crée un agent de réservation") and not equipe.demandee("la page de l'équipe")
    monkeypatch.setattr(equipe, "MAX_FICHIERS", 1); _poser(tmp_path / "g", {"a": "", "b": ""})
    with pytest.raises(equipe.EquipeError):
        equipe.copier(tmp_path / "g", 2)


def test_reprise_apres_limite_du_fournisseur(monkeypatch, tmp_path):
    """Limite d'appels atteinte : l'équipier attend, reprend dans sa copie, et son premier travail est gardé."""
    import asyncio

    from seydam import agent, workspace
    root = tmp_path / "p"; _poser(root, {"a.txt": "a"}); vus = {}
    monkeypatch.setattr(equipe, "ATTENTES", (0, 0)); monkeypatch.setattr(equipe.P, "home", tmp_path / "home")

    async def faux(conv, state, rt, reg):
        d, t = Path(reg["workspace"]["path"]), conv["title"]
        n = vus[t] = vus.get(t, 0) + 1
        if t == "Limite" and n == 1:
            (d / "debut.txt").write_text("1")
            yield {"type": "error", "error": "Quota dépassé chez X pour ce modèle : choisis-en un autre ou réessaie plus tard."}
        elif t == "Toujours":
            yield {"type": "error", "error": "Ce modèle est saturé chez X en ce moment."}
        else:
            assert t != "Limite" or ((d / "debut.txt").exists() and "tentative" in conv["messages"][0]["content"])
            (d / f"{t}.txt").write_text(t); yield {"type": "delta", "text": "fait"}
    monkeypatch.setattr(agent, "run", faux)

    async def tout():
        args = {"agents": [{"titre": t, "consigne": "x"} for t in ("Limite", "Toujours", "Bon")]}
        return [e async for e in equipe.lancer(args, workspace.Workspace(str(root), "c"), {}, {}, {"remote": "x"}, {}, "all", {})]
    evs = asyncio.run(tout())
    assert vus == {"Limite": 2, "Toujours": 3, "Bon": 1}
    assert sorted(x.name for x in root.iterdir()) == ["Bon.txt", "Limite.txt", "a.txt", "debut.txt"]
    assert [a["etat"] for a in evs[-1][1]["equipe"]] == ["fini", "erreur", "fini"]
    assert any(a["etat"] == "pause" for e in evs if isinstance(e, dict) for a in e["agents"])


# ── Serveur réel ──────────────────────────────────────────────────────────────
def _outils(*suite):
    return "[outils] " + json.dumps(suite, ensure_ascii=False)


def _demande(*agents, contexte=""):
    return _outils(["equipe", {"contexte": contexte, "agents": [{"titre": t, "consigne": c} for t, c in agents]}])


def _lancer(b, dossier, texte, policy, sur=None, equipe_=True):
    evs = []
    corps = {"content": texte, "settings": {"workspace": {"path": str(dossier), "policy": policy, "mode": "libre"}, "equipe": equipe_, "autoModel": False}}
    with httpx.stream("POST", f"{b}/api/chat", json=corps, timeout=90) as r:
        for line in r.iter_lines():
            if line.startswith("data: "):
                evs.append(json.loads(line[6:]))
                if sur:
                    sur(evs[-1])
    return evs


def _restes():
    return list(Path(tempfile.gettempdir()).glob(equipe.PREFIXE + "*"))


def test_deux_agents_rassembles(srv, tmp_path):
    b, avant = srv["base"], _restes()
    _poser(tmp_path, {"page.html": "<h1>titre</h1>\n<p>a</p>\n<p>b</p>\n<footer>pied</footer>\n"})
    evs = _lancer(b, tmp_path, _demande(
        ("Titre", _outils(["edit_file", {"path": "page.html", "old_text": "titre", "new_text": "Boutique"}], ["write_file", {"path": "css/a.css", "content": "h1{}"}])),
        ("Pied", _outils(["edit_file", {"path": "page.html", "old_text": "pied", "new_text": "Contact"}], ["list_files", {}])),
        contexte="Site d'une boutique"), "edits")
    assert (tmp_path / "page.html").read_text() == "<h1>Boutique</h1>\n<p>a</p>\n<p>b</p>\n<footer>Contact</footer>\n"
    assert (tmp_path / "css" / "a.css").read_text() == "h1{}"
    suivi = [e["agents"] for e in evs if e["type"] == "equipe"]
    assert suivi[0][0]["etat"] in ("attente", "travail") and [a["etat"] for a in suivi[-1]] == ["fini", "fini"]
    assert suivi[-1][0]["fichiers"] == ["css/a.css", "page.html"] and suivi[-1][1]["fichiers"] == ["page.html"]
    assert not [e for e in evs if e["type"] == "approval"]
    texte = "".join(e["text"] for e in evs if e["type"] == "delta")
    assert "Fichiers repris : css/a.css, page.html" in texte and "Partie faite." in texte  # l'agent principal a tout reçu
    # enregistré avec la conversation, et annulable
    c = httpx.get(f"{b}/api/conversations/{next(e['id'] for e in evs if e['type'] == 'conversation')}").json()
    m = c["messages"][-1]
    assert [a["titre"] for a in m["tools"][0]["equipe"]] == ["Titre", "Pied"] and sorted(x["path"] for x in m["changes"]) == ["css/a.css", "page.html"]
    assert httpx.post(f"{b}/api/atelier/undo-last", json={"conversationId": c["id"]}).status_code == 200
    assert _restes() == avant and not list((srv["home"] / "agent-backups").glob("equipe-*"))


def test_accord_unique_et_refus(srv, tmp_path):
    """« Demander avant chaque modification » : les copies sont libres, le rassemblement demande une fois."""
    b, vus = srv["base"], []

    def refuser(ev):
        if ev["type"] == "approval":
            vus.append(ev)
            assert not (tmp_path / "a.txt").exists()
            httpx.post(f"{b}/api/approve", json={"id": ev["id"], "ok": False})
    evs = _lancer(b, tmp_path, _demande(("A", _outils(["write_file", {"path": "a.txt", "content": "a"}])),
                                        ("B", _outils(["write_file", {"path": "b.txt", "content": "b"}]))), "ask", refuser)
    assert len(vus) == 1 and "a.txt" in vus[0]["preview"]["target"] and "+b" in vus[0]["preview"]["diff"]
    assert list(tmp_path.iterdir()) == [] and "REFUSÉ" in "".join(e["text"] for e in evs if e["type"] == "delta")


def test_arret_n_abime_rien(srv, tmp_path):
    b, avant, vu, etat = srv["base"], _restes(), threading.Event(), {}

    def suivre(ev):
        if ev["type"] == "task":
            etat["id"] = ev["id"]
        if ev["type"] == "equipe" and any(a["etapes"] for a in ev["agents"]):
            vu.set()
    lente = _outils(["write_file", {"path": "x.txt", "content": "x"}], ["attendre", 6], ["list_files", {}])
    f = threading.Thread(target=_lancer, args=(b, tmp_path, _demande(("A", lente), ("B", lente)), "all", suivre)); f.start()
    assert vu.wait(30)
    httpx.post(f"{b}/api/tasks/{etat['id']}/stop")
    assert _wait_done(b, etat["id"])["status"] == "stopped"
    f.join(20)
    for _ in range(40):
        if _restes() == avant:
            break
        time.sleep(0.25)
    assert list(tmp_path.iterdir()) == [] and _restes() == avant


def test_seulement_a_la_demande(srv, tmp_path):
    """Sans le bouton ni la demande écrite, l'outil n'existe pas : l'appel est refusé et rien n'est copié."""
    evs = _lancer(srv["base"], tmp_path, _demande(("A", "x"), ("B", "y")), "all", equipe_=False)
    fin = next(e for e in evs if e["type"] == "tool_end" and e["name"] == "equipe")
    assert fin["refused"] and not [e for e in evs if e["type"] == "equipe"]
