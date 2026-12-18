"""Fichiers de données : une coupure de courant ne doit ni perdre les comptes, ni ouvrir Seydam sans mot de passe."""
import json

import pytest

from seydam import auth, config, fichiers, store


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(config.P, "home", tmp_path)
    monkeypatch.setattr(config.P, "conversations", tmp_path / "conversations")
    return tmp_path


def _zeros(p):
    p.write_bytes(bytes(len(p.read_bytes())))


def test_reprise_de_la_version_precedente(tmp_path):
    p = tmp_path / "a.json"
    fichiers.ecrire(p, '{"v": 1}')
    fichiers.ecrire(p, '{"v": 2}')
    _zeros(p)
    assert fichiers.lire_json(p) == {"v": 1}
    assert json.loads(p.read_text(encoding="utf-8")) == {"v": 1}
    assert len(list(tmp_path.glob("a.json.abime-*"))) == 1
    assert not list(tmp_path.glob("*.tmp"))


def test_une_version_abimee_n_ecrase_pas_la_bonne(tmp_path):
    p = tmp_path / "a.json"
    fichiers.ecrire(p, '{"v": 1}')
    fichiers.ecrire(p, '{"v": 2}')
    _zeros(p)
    fichiers.ecrire(p, '{"v": 3}')
    assert json.loads(fichiers.precedent(p).read_text(encoding="utf-8")) == {"v": 1}


def test_sans_version_precedente(tmp_path):
    p = tmp_path / "a.json"
    with pytest.raises(FileNotFoundError):
        fichiers.lire_json(p)
    p.write_bytes(bytes(40))
    for _ in range(3):
        with pytest.raises(fichiers.FichierAbime):
            fichiers.lire_json(p)
    assert len(list(tmp_path.glob("a.json.abime-*"))) == 1


def test_comptes_abimes_jamais_ouverts(home):
    f = auth._FILE()
    assert f.parent == home and auth.needs_setup()
    f.write_bytes(bytes(3716))
    with pytest.raises(fichiers.FichierAbime):
        auth.needs_setup()


def test_comptes_repris_sessions_fermees(home):
    d = auth.load()
    d["users"]["u1"] = {"id": "u1", "name": "test", "role": "proprietaire"}
    d["sessions"]["s1"] = {"user": "u1"}
    auth.save(d)
    auth.save(d)
    _zeros(auth._FILE())
    d = auth.load()
    assert "u1" in d["users"] and d["sessions"] == {}


def test_secrets_et_conversations_sans_copie(home):
    from seydam import mcp
    for v in ("a", "b"):
        mcp._write_json(home / "s.json", {"k": v}, private=True)
    c = store.new("x")
    store.save(c)
    store.delete(c["id"])
    assert not list(home.rglob("*.precedent"))
