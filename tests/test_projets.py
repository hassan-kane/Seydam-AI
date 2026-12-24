"""Espace Projets : liste par compte, accès vérifié, documentation, entretien."""
import json
import os
import time

import pytest

from seydam import auth, config, projets as pj, studio


@pytest.fixture()
def lieu(monkeypatch, tmp_path):
    h = tmp_path / "h"; h.mkdir()
    monkeypatch.setattr(config.P, "home", h)
    monkeypatch.setenv("SEYDAM_PROJETS", str(tmp_path / "projets"))
    monkeypatch.setattr(auth, "legacy_owner", lambda: "local")
    (tmp_path / "projets").mkdir()
    return tmp_path


def projet(lieu, nom="site"):
    r = lieu / "projets" / nom; r.mkdir()
    studio.create(str(r), nom, "web", "debutant")
    return r


def test_liste_et_avancement(lieu):
    u = dict(auth.LOCAL)
    a, b = projet(lieu, "a"), projet(lieu, "b")
    (a / "PLAN.md").write_text("## Indispensable\n- [x] T1 Accueil\n- [ ] T2 Panier\n## Plus tard\n- [ ] T3 Rêve\n", encoding="utf-8")
    pj.noter(None, a, ouvert=time.time() + 50)
    l = pj.liste(None, u)
    assert [x["nom"] for x in l] == ["a", "b"] and l[0]["taches"] == [1, 2] and l[0]["suivante"] == "Panier"
    pj.noter(None, b, epingle=True); assert pj.liste(None, u)[0]["nom"] == "b"
    pj.noter(None, b, archive=True); assert pj.liste(None, u)[-1]["nom"] == "b"
    import shutil
    shutil.rmtree(b); assert pj.liste(None, u)[-1]["absent"]
    pj.oublier(None, str(b)); assert [x["nom"] for x in pj.liste(None, u)] == ["a"]
    pj.oublier(None, str(a)); assert pj.liste(None, u) == [] and a.is_dir()   # retiré de la liste, le dossier reste
    pj.noter(None, a, ouvert=1); assert [x["nom"] for x in pj.liste(None, u)] == ["a"]


def test_chacun_ses_projets(lieu, monkeypatch):
    a = projet(lieu, "prive")
    fiches = {os.path.normcase(str(a)): {"path": str(a), "owner": "awa", "shares": {"bob": "read"}}}
    monkeypatch.setattr(auth, "load", lambda: {"projects": fiches})
    monkeypatch.setattr(auth, "can", lambda u, p: p == "studio.use")
    noms = lambda uid: [x["nom"] for x in pj.liste(uid, {"id": uid, "role": "membre"})]
    assert noms("awa") == ["prive"] and noms("bob") == ["prive"] and noms("chloe") == []
    pj.noter("chloe", a, ouvert=1)                      # même dans sa liste, sans accès : rien
    assert noms("chloe") == []


def test_documentation(lieu):
    a = projet(lieu)
    (a / "docs").mkdir(); (a / "node_modules").mkdir()
    (a / "README.md").write_text("```\n# pas un titre\n```\n# Mon **site**\n", encoding="utf-8")
    (a / "docs" / "api.md").write_text("sans titre", encoding="utf-8")
    (a / "node_modules" / "x.md").write_text("# non", encoding="utf-8")
    assert [(d["fichier"], d["titre"]) for d in pj.docs(a)] == [("README.md", "Mon site"), ("docs/api.md", "api")]


def test_entretien(lieu):
    a = projet(lieu)
    assert pj.entretien(a)["points"] == [] or [p["id"] for p in pj.entretien(a)["points"]] == []   # rien de codé : rien à dire
    (a / "app.py").write_text("# TODO finir\nx = 1  # FIXME\n", encoding="utf-8")
    ids = {p["id"]: p for p in pj.entretien(a)["points"]}
    assert {"readme", "tests", "notes"} <= set(ids) and ids["notes"]["n"] == 2
    (a / "README.md").write_text("# Site\n" + "Explications utiles. " * 10, encoding="utf-8")
    (a / "test_app.py").write_text("def test_x(): pass\n", encoding="utf-8")
    assert not {"readme", "tests"} & {p["id"] for p in pj.entretien(a)["points"]}
    vieux = time.time() - 90 * 86400; os.utime(a / "README.md", (vieux, vieux))
    assert {p["id"]: p.get("n") for p in pj.entretien(a)["points"]}["docs_agees"] in (89, 90)


def test_dependances(lieu, monkeypatch):
    from seydam import progres
    a = projet(lieu)
    (a / "requirements.txt").write_text("flask==2.0.0\nrequests[socks]==2.1 ; python_version>'3'\nlibre>=1\n# x==1\n", encoding="utf-8")
    (a / "package-lock.json").write_text(json.dumps({"packages": {"": {"version": "1"}, "node_modules/a/node_modules/@s/b": {"version": "3.0.0"}, "node_modules/lien": {"link": True}}}), encoding="utf-8")
    assert pj.paquets(a) == {"PyPI": [("flask", "2.0.0"), ("requests", "2.1")], "npm": [("@s/b", "3.0.0")]}
    vus = []
    monkeypatch.setattr(progres, "failles", lambda c, l, eco, b=None: vus.append((eco, l)) or [{"id": "X", "paquet": eco, "version": "1"}, {"id": "Y", "paquet": eco, "version": "1"}])
    r = pj.entretien(a, client=object())
    assert r["points"][0] == {"id": "failles", "niveau": "haut", "n": 2} and [v[0] for v in vus] == ["PyPI", "npm"] and r["paquets"] == 3
    monkeypatch.setattr(progres, "failles", lambda *a: 1 / 0)
    assert pj.entretien(a, client=object())["injoignable"]


def test_failles_au_dela_du_plafond(monkeypatch):
    from types import SimpleNamespace as R

    from seydam import progres
    monkeypatch.setattr(progres, "MAX_FAILLES", 3)
    c = R(post=lambda u, json: R(raise_for_status=lambda: None, json=lambda: {"results": [{"vulns": [{"id": f"F{i}"} for i in range(5)]}]}),
          get=lambda u: R(json=lambda: {"summary": u[-2:]}))
    bilan = {}
    assert [f["id"] for f in progres.failles(c, [("flask", "2.0")], "PyPI", bilan)] == ["F0", "F1", "F2"] and bilan == {"omises": 2}
