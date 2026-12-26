"""Mises à jour : rien d'installé sans vérification, et l'ancienne version revient toujours."""
import base64
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_auth import PW, PW2, app, client, home, login  # noqa: E402,F401  (fixtures réutilisées)

from seydam import maj, relais  # noqa: E402

M = {"version": "9.0.0", "format": 1, "python": "3.11", "archive": "s.zip", "octets": 10, "sha256": "0" * 64, "notes": "n"}


def test_signature_de_l_editeur(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parent.parent / "outils"))
    import publier
    brut = json.dumps(M).encode()
    monkeypatch.setattr(maj, "CLE_EDITEUR", "")
    assert maj.verifier(brut, None)["version"] == "9.0.0"       # tant qu'aucune clé n'est connue
    cle = publier.creer_cle(tmp_path / "a", "une phrase longue")
    autre = publier.creer_cle(tmp_path / "b", "une autre phrase")
    monkeypatch.setattr(maj, "CLE_EDITEUR", cle)
    bonne = publier.signer(brut, tmp_path / "a", "une phrase longue")
    assert cle != autre and maj.verifier(brut, bonne)["version"] == "9.0.0"
    for mal in (None, b"", b"pas du base64 !", base64.b64encode(b"x" * 64), publier.signer(brut, tmp_path / "b", "une autre phrase")):
        with pytest.raises(maj.MajError):
            maj.verifier(brut, mal)
    with pytest.raises(maj.MajError):
        maj.verifier(brut.replace(b"9.0.0", b"9.0.1"), bonne)
    with pytest.raises(SystemExit):     # une clé n'est jamais remplacée
        publier.creer_cle(tmp_path / "a", "une phrase longue")


@pytest.mark.parametrize("mal", [{"version": "9.0"}, {"archive": "../s.zip"}, {"sha256": "x"}, {"octets": 10 ** 12}, {"python": "4"}, {"format": "1"}])
def test_manifeste_refuse(mal, monkeypatch):
    monkeypatch.setattr(maj, "CLE_EDITEUR", "")     # sinon la signature absente suffirait à refuser
    with pytest.raises(maj.MajError, match="mal décrite"):
        maj.verifier(json.dumps({**M, **mal}).encode(), None)


@pytest.mark.parametrize("nom", ["../x", "seydam/../../x", "autre/x", "seydam/C:x", "/seydam/x", "seydam\\..\\x"])
def test_archive_reste_dans_son_dossier(tmp_path, nom):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        i = zipfile.ZipInfo("x"); i.filename = nom
        z.writestr(i, "x")
    (tmp_path / "a.zip").write_bytes(b.getvalue())
    if "\\" in nom and sys.platform == "win32":
        return      # zipfile change lui-même « \\ » en « / » sous Windows ; le cas « .. » est vérifié plus haut
    with pytest.raises(maj.MajError):
        maj.deplier(tmp_path / "a.zip", tmp_path / "neuf")
    assert not (tmp_path / "x").exists()


def test_adresse(monkeypatch):
    monkeypatch.setenv("SEYDAM_MAJ_URL", "http://exemple.org/")
    with pytest.raises(maj.MajError):
        maj._base()
    monkeypatch.setenv("SEYDAM_MAJ_URL", "https://exemple.org/seydam")
    assert maj._base() == "https://exemple.org/seydam/"


# ── Relais ───────────────────────────────────────────────────────────────────
class Faux:
    """Serveur relancé : répond (ou non), et peut abîmer une donnée en démarrant."""
    def __init__(self, maison, racine, repond=("neuf",)):
        self.maison, self.racine, self.repond, self.vues, self.fin = maison, racine, repond, [], None

    def __call__(self, jeton):
        v = (self.racine / "seydam" / "v").read_text()
        self.vues.append(v)
        self.fin = None if v in self.repond else 1
        if v == "neuf":
            (self.maison / "memory.json").write_text("changé")
        if v in self.repond:
            relais._ecrire(self.maison / "maj" / "temoin.json", {"jeton": jeton})
        return self

    def poll(self):
        return self.fin


def copie(tmp_path):
    maison, racine = tmp_path / "h", tmp_path / "app"
    for d, v in ((racine, "vieux"), (racine / ".maj" / "neuf", "neuf")):
        (d / "seydam").mkdir(parents=True)
        (d / "seydam" / "v").write_text(v)
        (d / "manifeste.json").write_text(json.dumps({"format": 1}))
    (racine / "a-moi.txt").write_text("à la personne")
    (maison / "conversations").mkdir(parents=True)
    (maison / "conversations" / "c.json").write_text("{}")
    (maison / "memory.json").write_text("avant")
    return maison, racine


ORDRE = {"version": "2.0.0", "avant": "1.0.0", "paquets": [], "paquetsAvant": []}


def test_installe_puis_revient(tmp_path):
    maison, racine = copie(tmp_path)
    f = Faux(maison, racine, ("neuf", "vieux"))
    relais.appliquer(ORDRE, maison, racine, f, 3)
    r = relais._lire(maison / "maj" / "resultat.json")
    assert r["ok"] and f.vues == ["neuf"] and (racine / ".maj" / "ancien" / "seydam" / "v").read_text() == "vieux" and (racine / "a-moi.txt").exists()
    relais.appliquer({**ORDRE, "version": "1.0.0", "avant": "2.0.0", "retour": True}, maison, racine, f, 3)
    assert f.vues == ["neuf", "vieux"] and relais._lire(maison / "maj" / "resultat.json")["retour"]
    assert (maison / "memory.json").read_text() == "changé"      # un retour choisi garde le travail fait depuis


def test_version_qui_ne_demarre_pas(tmp_path):
    maison, racine = copie(tmp_path)
    f = Faux(maison, racine, ("vieux",))
    relais.appliquer(ORDRE, maison, racine, f, 3)
    r = relais._lire(maison / "maj" / "resultat.json")
    assert not r["ok"] and f.vues == ["neuf", "vieux"] and (racine / "seydam" / "v").read_text() == "vieux"
    assert (maison / "memory.json").read_text() == "avant" and not (maison / "maj" / "donnees").exists()      # aucune copie de secrets ne reste


def test_composants_en_panne(tmp_path, monkeypatch):
    maison, racine = copie(tmp_path)
    poses = []

    def poser(noms, roues):
        poses.append(noms)
        if noms == ["x==2"]:
            raise OSError("pip")
    monkeypatch.setattr(relais, "poser_paquets", poser)
    f = Faux(maison, racine, ("vieux",))
    relais.appliquer({**ORDRE, "paquets": ["x==2"], "paquetsAvant": ["x==1"]}, maison, racine, f, 3)
    assert poses == [["x==2"], ["x==1"]] and f.vues == ["vieux"] and (racine / "seydam" / "v").read_text() == "vieux"


def test_fichier_verrouille_remet_tout(tmp_path, monkeypatch):
    _, racine = copie(tmp_path)
    vrai = relais.os.rename

    def rename(a, b):
        if Path(a).name == "manifeste.json" and "neuf" in str(a):
            raise PermissionError("ouvert ailleurs")
        vrai(a, b)
    monkeypatch.setattr(relais.os, "rename", rename)
    monkeypatch.setattr(relais, "_insister", lambda g, s=0: g())
    with pytest.raises(OSError):
        relais.echanger(racine, racine / ".maj" / "neuf", racine / ".maj" / "ancien")
    assert (racine / "seydam" / "v").read_text() == "vieux" and (racine / "manifeste.json").exists() and (racine / ".maj" / "neuf" / "seydam" / "v").read_text() == "neuf"


def test_relais_seul():
    """Le relais tourne pendant que les autres fichiers sont remplacés : il ne doit rien importer d'autre de Seydam au départ."""
    s = Path(relais.__file__).read_text(encoding="utf-8")
    assert [x for x in s.splitlines() if x.startswith("from .") or x.startswith("import httpx")] == []


# ── Routes ───────────────────────────────────────────────────────────────────
def test_droits_et_refus(app, monkeypatch, tmp_path):  # noqa: F811
    from seydam import auth
    auth.create_user("alice", PW, "admin"); auth.create_user("bob", PW2, "membre")
    a = client(app, "10.1.2.3"); login(a, "alice", PW)
    b = client(app, "10.1.2.4"); login(b, "bob", PW2)
    assert b.get("/api/maj").status_code == 403 and b.post("/api/maj/installer", json={"version": "9.0.0"}).status_code == 403
    e = a.get("/api/maj").json()
    assert e["disponible"] is None and e["resultat"] is None        # pas de faux échec avant la première mise à jour
    assert a.post("/api/maj/installer", json={"version": "9.0.0"}).status_code == 409        # jamais cherchée
    maj._noter(disponible=M, vu=1)
    assert a.get("/api/maj").json()["disponible"]["version"] == "9.0.0"
    assert any(x["genre"] == "maj" for x in a.get("/api/notifications").json()["avis"]) and not any(x["genre"] == "maj" for x in b.get("/api/notifications").json()["avis"])
    monkeypatch.setitem(maj._SERVEUR, "relais", False)
    assert a.post("/api/maj/installer", json={"version": "9.0.0"}).status_code == 409        # sans relais, rien ne pourrait relancer Seydam
    monkeypatch.setattr(maj, "empeche", lambda: None)
    monkeypatch.setattr(maj.taches.TACHES, "actives", lambda uid=None: [1])
    r = a.post("/api/maj/installer", json={"version": "9.0.0"})
    assert r.status_code == 409 and "réponses sont en cours" in r.text
    assert a.post("/api/maj/revenir", json={"version": "1.0.0"}).status_code == 409
    monkeypatch.setattr(maj, "__version__", "9.0.0")
    assert a.get("/api/maj").json()["disponible"] is None        # déjà installée : plus proposée


def test_paquet_garde_les_fins_de_ligne_du_depot(tmp_path, monkeypatch):
    """Préparé sous Windows (core.autocrlf=true), install.sh doit rester lisible par sh sur Mac et Linux."""
    import subprocess
    sys.path.insert(0, str(Path(__file__).parent.parent / "outils"))
    import publier
    d = tmp_path / "depot"
    (d / "seydam").mkdir(parents=True)
    (d / "install.sh").write_bytes(b"#!/bin/sh\necho oui\n")
    (d / "seydam/__init__.py").write_bytes(b'__version__ = "9.0.0"\n')
    (d / "seydam/maj.py").write_bytes(b"FORMAT = 1\n")
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(d), *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q"); git("add", "-A"); git("commit", "-qm", "x"); git("config", "core.autocrlf", "true")
    monkeypatch.setattr(publier, "RACINE", d)
    publier.paquet(tmp_path / "dist")
    with zipfile.ZipFile(tmp_path / "dist/seydam-ai-9.0.0.zip") as z:
        assert z.read("install.sh") == b"#!/bin/sh\necho oui\n"


def test_cle_de_l_editeur_livree():
    """La vraie clé publique est là et bien formée : rien de non signé ne passe, ni version ni catalogue de plugins."""
    import base64
    from seydam import plugins
    assert len(base64.b64decode(maj.CLE_EDITEUR, validate=True)) == 32
    for signature in (None, b"", base64.b64encode(bytes(64))):
        with pytest.raises(maj.MajError, match="signature"):
            maj.verifier(b"{}", signature)
        with pytest.raises(plugins.PluginError):
            plugins.lire_catalogue(b"{}", signature or b"")
