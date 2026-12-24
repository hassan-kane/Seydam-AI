"""Studio : conversation libre sans choisir de dossier ; onglet Design seulement si le projet a des designs."""
import pytest

from seydam import design_web, studio


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Dossier Seydam jetable : jamais celui de la personne qui lance les tests."""
    from seydam import config
    for k, v_ in (("home", tmp_path / "h"), ("state", tmp_path / "h" / "state.json"), ("logs", tmp_path / "h" / "logs"), ("library", tmp_path / "h" / "library")):
        monkeypatch.setattr(config.P, k, v_)
    (tmp_path / "h").mkdir()


def test_dossier_cree_d_apres_la_demande(tmp_path, monkeypatch):
    monkeypatch.setenv("SEYDAM_PROJETS", str(tmp_path / "Seydam"))
    d, nom = studio.dossier_neuf("Un minuteur de cuisine : trois alarmes. Simple et joli.\nMerci")
    assert d == tmp_path / "Seydam" / "un-minuteur-de-cuisine" and d.is_dir() and nom == "Un minuteur de cuisine"
    assert studio.dossier_neuf("Un minuteur de cuisine")[0].name == "un-minuteur-de-cuisine-2"
    assert studio.dossier_neuf("../../<script> C:\\Windows")[0].parent == tmp_path / "Seydam"
    assert studio.dossier_neuf("CON")[0].name == "projet-con" and studio.dossier_neuf("!!!")[0].name == "projet"
    assert studio.dossier_neuf("لعبة صغيرة")[0].is_dir() and len(studio.dossier_neuf("mot " * 80)[1]) <= 60


def test_creation_libre_par_l_api(tmp_path, monkeypatch, home):
    from fastapi.testclient import TestClient

    from seydam import profile, server
    monkeypatch.setenv("SEYDAM_PROJETS", str(tmp_path / "Seydam"))
    monkeypatch.setattr(server, "_prewarm_role", lambda meta: None)
    monkeypatch.setattr(design_web, "_solos", lambda: [])
    monkeypatch.setattr(profile, "project_time", lambda *a: None)
    with TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5000)) as c:
        r = c.post("/api/studio/create", json={"idea": "Un jeu de mémoire", "mode": "libre"})
        assert r.status_code == 200, r.text
        s = r.json()
        assert s["meta"]["mode"] == "libre" and s["meta"]["name"] == "Un jeu de mémoire" and s["path"].endswith("un-jeu-de-mémoire") and s["designs"] is False
        assert c.post("/api/studio/create", json={"idea": "x", "mode": "projet"}).status_code == 400      # projet guidé : le dossier se choisit


def test_onglet_design_si_designs(tmp_path, monkeypatch):
    monkeypatch.setattr(design_web, "_solos", lambda: [(tmp_path, {"project": str(tmp_path / "lié")})])
    for n in ("seul", "lié", "avec"):
        (tmp_path / n).mkdir()
    (tmp_path / "avec" / design_web.DIR).mkdir()
    (tmp_path / "avec" / design_web.DIR / f"a{design_web.EXT}").write_text("{}")
    assert [design_web.a_des_designs(tmp_path / n) for n in ("seul", "lié", "avec")] == [False, True, True]
