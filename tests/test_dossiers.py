"""Plusieurs dossiers ouverts dans l'Atelier : chemins « @nom/… », recherche, commandes, annulation, sensibilité."""
import sys

import pytest

from seydam import config, gouvernance, modes, workspace
from seydam.workspace import Workspace, WorkspaceError


@pytest.fixture
def d(tmp_path, monkeypatch):
    monkeypatch.setattr(config.P, "home", tmp_path / "home")
    for n, f, t in (("site", "index.html", "bonjour"), ("api", "main.py", "print('bonjour api')"), ("x/api", "autre.py", "z = 1"), ("dehors", "secret.txt", "non")):
        (tmp_path / n).mkdir(parents=True)
        (tmp_path / n / f).write_text(t, encoding="utf-8")
    return tmp_path


def ouvrir(d):
    return Workspace(str(d / "site"), "c1", [str(d / "api"), str(d / "x/api")])


def test_chemins_dans_les_autres_dossiers(d):
    ws = ouvrir(d)
    assert list(ws.autres) == ["api", "api 2"]                              # même nom : distingués
    assert "bonjour api" in ws.t_read_file("@api/main.py")[0] and "z = 1" in ws.t_read_file("@api 2/autre.py")[0]
    assert ws.t_read_file("api/main.py")[1]["path"] == "@api/main.py"       # sans @ : accepté si le dossier principal n'a pas ce nom
    assert ws.t_read_file(str(d / "api" / "main.py"))[1]["path"] == "@api/main.py"
    (d / "site" / "api").mkdir(); (d / "site" / "api" / "main.py").write_text("principal", encoding="utf-8")
    assert "principal" in ws.t_read_file("api/main.py")[0]
    for mauvais in ("@api/../dehors/secret.txt", "../dehors/secret.txt", str(d / "dehors" / "secret.txt"), "@api/../../dehors/secret.txt"):
        with pytest.raises(WorkspaceError):
            ws.resolve(mauvais)
    with pytest.raises(WorkspaceError):
        ws.t_delete_path("@api")
    assert "@api/" in ws.t_list_files()[0] and "main.py" in ws.t_list_files("@api")[0]


def test_recherche_partout_et_commande_ailleurs(d):
    ws = ouvrir(d)
    r = ws.t_search_files("bonjour")[0]
    assert "index.html:1" in r and "@api/main.py:1" in r
    _, ev = ws.t_run_command("Get-Location | % Path" if sys.platform == "win32" else "pwd", "@api")
    assert ev["exitCode"] == 0 and ev["stdout"].strip().endswith("api")
    assert ws.preview("run_command", {"command": "ls", "path": "@api"})["cwd"] == str(ws.autres["api"])
    p = next(t for t in ws.tools() if t["function"]["name"] == "run_command")["function"]["parameters"]["properties"]
    assert "path" in p and "@api" in ws.consigne()
    seul = Workspace(str(d / "site"))
    assert seul.tools() is workspace.TOOLS and seul.consigne() == ""


def test_annuler_meme_si_le_dossier_a_ete_referme(d):
    ws = ouvrir(d)
    _, ev = ws.t_edit_file("@api/main.py", "bonjour api", "salut")
    assert ev["change"]["path"] == "@api/main.py"
    ch = workspace.find_change("c1", ev["change"]["id"])
    workspace.undo_change([d / "site"], ch)
    assert "bonjour api" in (d / "api" / "main.py").read_text(encoding="utf-8")
    with pytest.raises(WorkspaceError):
        workspace.undo_change([d / "site"], {**ch, "abs": str(d / "dehors" / "secret.txt")})


def test_mentions_et_completion(d):
    autres = [str(d / "api")]
    t = modes.expand("Compare @index.html et @api/main.py", d / "site", autres)
    assert "bonjour api" in t and "« @api/main.py »" in t
    f = modes.list_files(d / "site", "main", autres=workspace.autres_dossiers(d / "site", autres))
    assert f == ["api/main.py"]


def test_dossier_deja_couvert_ignore_et_sensibilite(d, monkeypatch):
    assert workspace.autres_dossiers(d / "x", [str(d / "x/api")]) == {}
    assert workspace.racines({"path": str(d / "site"), "autres": [str(d / "api")]}) == [(d / "site").resolve(), (d / "api").resolve()]
    with pytest.raises(WorkspaceError):
        workspace.racines({"path": str(d / "site"), "autres": [str(d / "disparu")]})
    labs = sorted(gouvernance.RANK, key=gouvernance.RANK.get)
    cfg = {"espaces": {gouvernance._norm_path(str(d / "api")): labs[-1]}, "defaut": labs[0]}
    monkeypatch.setattr(gouvernance, "defaut_utilisateur", lambda *a: labs[0])
    assert gouvernance.etiquette_conversation({"workspace": {"path": str(d / "site")}}, cfg) == labs[0]
    assert gouvernance.etiquette_conversation({"workspace": {"path": str(d / "site"), "autres": [str(d / "api")]}}, cfg) == labs[-1]


def _assembler(*morceaux):
    from seydam.agent import ajouter_appel
    calls = {}
    for m in morceaux:
        ajouter_appel(calls, m)
    return [(c["id"], c["function"]["name"], c["function"]["arguments"]) for c in calls.values()], list(calls.values())


def test_appels_d_outils_simultanes():
    f = lambda n, a: {"name": n, "arguments": a}  # noqa: E731
    attendu = [("a", "lire", '{"p":1}'), ("b", "voir", '{"p":2}')]
    # numérotés, en morceaux entrelacés
    assert _assembler({"index": 0, "id": "a", "function": f("lire", "")}, {"index": 1, "id": "b", "function": f("voir", "")},
                      {"index": 0, "function": {"arguments": '{"p":1}'}}, {"index": 1, "function": {"arguments": '{"p":2}'}})[0] == attendu
    # sans numéro, avec la signature du premier appel à rendre au serveur
    r, c = _assembler({"id": "a", "function": f("lire", '{"p":1}'), "extra_content": {"x": {"signature": "s"}}}, {"id": "b", "function": f("voir", '{"p":2}')})
    assert r == attendu and c[0]["extra_content"] == {"x": {"signature": "s"}} and "extra_content" not in c[1]
    # sans numéro, suite sans identifiant
    assert _assembler({"id": "a", "function": f("lire", '{"p"')}, {"function": {"arguments": ":1}"}}, {"id": "b", "function": f("voir", '{"p":2}')})[0] == attendu
    # tous numérotés 0
    assert _assembler({"index": 0, "id": "a", "function": f("lire", '{"p":1}')}, {"index": 0, "id": "b", "function": f("voir", '{"p"')},
                      {"index": 0, "function": {"arguments": ":2}"}})[0] == attendu
    # identifiant répété à chaque morceau
    assert _assembler({"index": 0, "id": "a", "function": f("lire", '{"p"')}, {"index": 0, "id": "a", "function": {"arguments": ":1}"}})[0] == attendu[:1]
