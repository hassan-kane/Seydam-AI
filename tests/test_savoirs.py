"""Savoirs : encyclopédie hors ligne (.zim), collections, compétences (@nom, choix automatique, évaluation) et kits .seydamkit.

Aucun gros paquet n'est téléchargé : les .zim sont fabriqués par tests/zim_maker.py et le « catalogue Kiwix » est un petit
serveur HTTP local (flux OPDS, .zim avec reprise par Range, fichier .sha256).
"""
import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from zim_maker import SAMPLE, make_zim, sample_zim  # noqa: E402
from test_server import MOCK, ROOT, SETUP, free_port  # noqa: E402

from seydam import config, kitpkg, knowledge, skills, zim  # noqa: E402
from seydam.kits import docs, learn  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    for k in ("home", "index", "library", "state"):
        monkeypatch.setattr(config.P, k, tmp_path / ("state.json" if k == "state" else "" if k == "home" else k))
    monkeypatch.setattr("seydam.kits.retrieval.embedder.embed", lambda texts: None)
    monkeypatch.setattr(docs, "_index", None)
    monkeypatch.setattr(learn, "_index", None)
    knowledge._ARCHIVES.clear()
    yield tmp_path
    for a in list(knowledge._ARCHIVES):
        knowledge._forget(a)


# ── Lecture des .zim ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("comp", ["none", "xz"])
def test_pure_reader_reads_search_and_verifies(tmp_path, comp):
    p = sample_zim(tmp_path / f"t_{comp}.zim", compression=comp)
    z = zim.PureZim(p)
    assert z.metadata()["Title"] == "Test" and z.metadata()["Language"] == "fra"
    assert z.article_count == 3 and z.main_path() == "Paris"
    assert z.read("Ville_de_Paris")["title"] == "Paris"  # redirection suivie
    assert "tour Eiffel" in z.read("Paris")["text"] and "<p>" not in z.read("Paris")["text"]
    assert z.suggest("par") == ["Paracétamol", "Paris"] and z.suggest("Ly") == ["Lyon"]
    assert z.search("dose maximale de paracétamol chez l'adulte")[0] == "Paracétamol"
    with pytest.raises(zim.ZimError):
        z.read("Inexistant")
    assert zim.verify_checksum(p)
    z.close()
    raw = bytearray(Path(p).read_bytes()); raw[200] ^= 0xFF
    (tmp_path / "abime.zim").write_bytes(bytes(raw))
    assert not zim.verify_checksum(tmp_path / "abime.zim")


def test_not_a_zim_is_refused(tmp_path):
    (tmp_path / "faux.zim").write_bytes(b"ceci n'est pas un zim" * 10)
    with pytest.raises(zim.ZimError):
        zim.PureZim(tmp_path / "faux.zim")
    assert not zim.is_zim(tmp_path / "faux.zim")


def test_libzim_backend_when_installed(tmp_path):
    pytest.importorskip("libzim")
    z = zim.LibZim(sample_zim(tmp_path / "t.zim"))
    assert z.metadata()["Title"] == "Test" and z.main_path() == "Paris"
    assert z.search("dose maximale paracétamol adulte")[0] == "Paracétamol"
    assert z.read("Ville_de_Paris")["title"] == "Paris" and z.verify()


def test_best_passages_picks_relevant_part():
    text = "Introduction générale sur la ville et son histoire ancienne.\n\n" * 3 + "La tour Eiffel mesure 330 mètres de hauteur depuis 2022."
    assert "330" in zim.best_passages(text, "hauteur tour Eiffel", n=1, size=200)


# ── Paquets : enregistrement, recherche, catalogue et téléchargement ─────────
def test_register_search_read_and_remove(home):
    zim_dir = knowledge.zim_dir(); zim_dir.mkdir(parents=True)
    sample_zim(zim_dir / "test_fr_all_2026-01.zim")
    pk = knowledge.packages()  # le fichier déposé dans le dossier est détecté
    assert len(pk) == 1 and pk[0]["title"] == "Test" and pk[0]["articles"] == 3 and pk[0]["managed"]
    hits = knowledge.search_zim("dose de paracétamol adulte")
    assert hits[0]["article"] == "Paracétamol" and "4 grammes" in hits[0]["text"] and hits[0]["link"].startswith("/api/knowledge/zim/")
    assert knowledge.find_article("Lyon")["title"] == "Lyon"
    knowledge.set_enabled(pk[0]["id"], False)
    assert knowledge.search_zim("paracétamol") == []
    knowledge.remove_package(pk[0]["id"])
    assert not (zim_dir / "test_fr_all_2026-01.zim").exists() and knowledge.packages() == []


def test_external_zim_is_never_deleted(home, tmp_path):
    ext = sample_zim(tmp_path / "ailleurs.zim")
    p = knowledge.register_file(ext)
    assert not p["managed"]
    knowledge.remove_package(p["id"])
    assert Path(ext).exists()


class _Kiwix(BaseHTTPRequestHandler):
    """Faux site Kiwix : catalogue OPDS, .zim (avec Range), .sha256 ; coupe la connexion une fois pour tester la reprise."""
    data, cut_once, hits = b"", True, []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Kiwix.hits.append((self.path, self.headers.get("Range")))
        port = self.server.server_address[1]
        if self.path.startswith("/catalog/v2/entries"):
            href = f"http://127.0.0.1:{port}/zim/test_fr_all_2026-01.zim.meta4"
            feed = f"""<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Test complet</title><summary>Petit paquet</summary><language>fra</language><name>test_fr_all</name><flavour>nopic</flavour>
<updated>2026-01-05T00:00:00Z</updated><articleCount>3</articleCount>
<link rel="http://opds-spec.org/acquisition/open-access" type="application/x-zim" href="{href}" length="{len(_Kiwix.data)}"/></entry></feed>"""
            return self._send(200, feed.encode(), "application/atom+xml")
        if self.path.endswith(".zim.sha256"):
            return self._send(200, f"{hashlib.sha256(_Kiwix.data).hexdigest()}  test.zim\n".encode())
        if self.path.endswith(".zim"):
            start = int(self.headers["Range"].split("=")[1].split("-")[0]) if self.headers.get("Range") else 0
            body = _Kiwix.data[start:]
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if _Kiwix.cut_once:  # coupure au milieu du premier envoi
                _Kiwix.cut_once = False
                self.wfile.write(body[: len(body) // 2]); self.wfile.flush()
                self.connection.close()
                return
            self.wfile.write(body)
            return
        self._send(404, b"")

    def _send(self, code, body, ctype="text/plain"):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def kiwix(tmp_path, monkeypatch):
    _Kiwix.data = Path(sample_zim(tmp_path / "source.zim")).read_bytes()
    _Kiwix.cut_once, _Kiwix.hits = True, []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Kiwix)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("SEYDAM_KIWIX_URL", f"http://127.0.0.1:{srv.server_address[1]}")
    yield srv
    srv.shutdown()


def test_catalog_resolve_download_resume_and_verify(home, kiwix):
    r = knowledge.resolve("test_fr_all", "nopic")
    assert r["url"].endswith("test_fr_all_2026-01.zim") and r["size"] == len(_Kiwix.data) and r["date"] == "2026-01-05"
    with pytest.raises(knowledge.KnowledgeError, match="reprendre"):
        knowledge.download({"name": "test_fr_all", "flavour": "nopic"})  # connexion coupée : le .part reste
    assert knowledge.partials()[0]["done"] > 0
    p = knowledge.download({"name": "test_fr_all", "flavour": "nopic", "title": "Test"})
    assert p["verified"] and p["sha256"] == hashlib.sha256(_Kiwix.data).hexdigest()
    assert any(rng for path, rng in _Kiwix.hits if path.endswith(".zim")), "la reprise doit utiliser Range"
    assert knowledge.partials() == [] and knowledge.search_zim("Lyon gastronomie")[0]["article"] == "Lyon"


def test_corrupted_download_is_rejected(home, kiwix):
    _Kiwix.cut_once = False
    good = _Kiwix.data
    _Kiwix.data = good[:300] + bytes([good[300] ^ 0xFF]) + good[301:]
    item = knowledge.resolve("test_fr_all", "nopic")
    item["sha256"] = hashlib.sha256(good).hexdigest()
    with pytest.raises(knowledge.KnowledgeError, match="abîmé"):
        knowledge.download(item)
    assert knowledge.packages() == [] and knowledge.partials() == []


def test_cancel_keeps_partial(home, kiwix):
    _Kiwix.cut_once = False
    ev = threading.Event(); ev.set()
    with pytest.raises(knowledge.KnowledgeError, match="pause"):
        knowledge.download(knowledge.resolve("test_fr_all", "nopic"), cancel=ev)


def test_catalog_lists_sizes():
    cat = knowledge.CATALOG
    assert all(c["approx"] > 0 and c["title"] for c in cat)
    assert {c["category"] for c in cat} >= {"Encyclopédie", "Dictionnaire", "Médecine", "Questions-réponses"}


# ── Collections ───────────────────────────────────────────────────────────────
def test_collections_group_documents_and_respect_owner(home):
    c = knowledge.create_collection({"name": "Contrats"}, owner="alice")
    knowledge.add_file(c["id"], "bail.md", "# Bail\n\nLe préavis du bail est de trois mois pour le locataire.".encode())
    docs.add_upload("notes.md", "# Notes\n\nLe préavis de démission est d'un mois.".encode())
    assert knowledge.collections("alice")[0]["fileCount"] == 1 and knowledge.collections("bob") == []
    hits = knowledge.search_docs("préavis bail locataire", 5, "alice", only=[c["id"]])
    assert hits and all("bail" in h["file"] for h in hits)
    assert not any("bail" in h["file"] for h in knowledge.search_docs("préavis bail locataire", 5, "bob"))  # privée
    assert any("bail" in h["file"] for h in knowledge.search_docs("préavis bail locataire", 5, "alice"))
    knowledge.update_collection(c["id"], {"visibility": "tous"})
    assert knowledge.collections("bob")[0]["mine"] is False
    with pytest.raises(knowledge.KnowledgeError):
        knowledge.create_collection({"name": "X", "folders": ["C:/existe-pas"]}, owner="alice", host=True)
    with pytest.raises(knowledge.KnowledgeError, match="hôte"):
        knowledge.create_collection({"name": "X", "folders": [str(home)]}, owner="bob", host=False)
    knowledge.delete_collection(c["id"])
    assert not knowledge.search_docs("préavis bail locataire", 5, "alice", only=[c["id"]])


# ── Compétences ───────────────────────────────────────────────────────────────
def _skill(**kw):
    return {"name": "Juriste du bail", "description": "Questions de bail d'habitation, préavis, dépôt de garantie, loyer",
            "instructions": "Cite l'article de loi.", "examples": [{"question": "Quel est le préavis pour quitter un logement vide ?", "answer": "Trois mois."}],
            "tools": ["docs", "web"], "auto": True, **kw}


def test_skill_validation_slug_and_access(home):
    s = skills.create(_skill(), "alice")
    assert s["slug"] == "juriste-du-bail" and s["owner"] == "alice"
    assert skills.create(_skill(), "alice")["slug"] == "juriste-du-bail-2"  # unique par propriétaire
    assert skills.create(_skill(), "bob")["slug"] == "juriste-du-bail"
    with pytest.raises(skills.SkillError):
        skills.create({"name": ""}, "alice")
    with pytest.raises(skills.SkillError, match="régulière"):
        skills.create(_skill(tests=[{"question": "q", "criteria": [{"type": "regex", "value": "("}]}]), "alice")
    v = skills.validate(_skill(tools=["web", "rm -rf", "mcp:github"], sources=["docs", "zim:wiki", "../x"]))
    assert v["tools"] == ["web", "mcp:github"] and v["sources"] == ["docs", "zim:wiki"]
    assert skills.by_slug("juriste-du-bail", "bob")["owner"] == "bob"
    found, rest = skills.find_mention("Bonjour @juriste-du-bail, mon préavis ?", "alice")
    assert found["owner"] == "alice" and rest == "Bonjour , mon préavis ?"
    assert skills.find_mention("écris à moi@juriste-du-bail.fr", "alice")[0] is None
    assert skills.find_mention("@inconnue salut", "alice")[0] is None


def test_auto_pick_only_when_clearly_relevant(home):
    skills.create(_skill(), "alice")
    skills.create({"name": "Cuisinier", "description": "Recettes de cuisine, cuisson, desserts", "auto": True,
                   "examples": [{"question": "Comment réussir une pâte à crêpes ?", "answer": "…"}]}, "alice")
    s, sc = skills.auto_pick("Quel préavis pour quitter mon logement vide loué ?", "alice")
    assert s and s["name"] == "Juriste du bail" and sc >= 0.6
    assert skills.auto_pick("Raconte-moi une blague", "alice")[0] is None
    assert skills.auto_pick("Quel préavis pour quitter mon logement vide loué ?", "bob")[0] is None  # pas à lui


def test_skill_limits_tools():
    s = {"tools": ["web", "mcp:github"]}
    k = skills.allowed_kits(s, {"web": True, "code": True, "docs": False, "vision": True, "learn": True})
    assert k == {"web": True, "code": False, "docs": False, "vision": True, "learn": True}
    assert skills.mcp_allowed(s, "mcp__github__create_issue") and not skills.mcp_allowed(s, "mcp__slack__post")


def test_evaluation_criteria():
    import asyncio
    s = {"tests": [{"question": "Préavis ?", "criteria": [{"type": "contains", "value": "trois MOIS"}, {"type": "absent", "value": "un mois"}]},
                   {"question": "Source ?", "criteria": [{"type": "cites", "value": ""}, {"type": "regex", "value": r"article \d+"}]},
                   {"question": "Juge", "criteria": [{"type": "judge", "value": "La réponse est polie."}]}]}
    answers = {"Préavis ?": ("Le préavis est de <think>un mois?</think>trois mois.", []), "Source ?": ("Voir l'article 15 [1].", [{"n": 1}]),
               "Juge": ("Bonjour, merci.", [])}

    async def ask(q):
        return answers[q]

    async def judge(p):
        return "OUI" if "merci" in p else "NON"
    r = asyncio.run(skills.evaluate(s, ask, judge))
    assert (r["passed"], r["total"], r["score"]) == (3, 3, 100)
    answers["Source ?"] = ("Voir l'article 15.", [])
    assert asyncio.run(skills.evaluate(s, ask, judge))["score"] == 67


def test_corrections_are_scoped_to_their_skill(home):
    for i, q in enumerate(["Recette des crêpes bretonnes", "Capitale de l'Australie", "Installer Python sous Windows", "Taux de TVA réduit"]):
        learn.record("c0", i, q, "…", "up")  # d'autres réponses validées, comme dans un vrai historique
    learn.record("c1", 1, "Quel est le préavis pour un meublé ?", "Trois mois.", "down", "Un mois pour un meublé.", skill="s1")
    assert learn.for_skill("s1")[0]["answer"] == "Un mois pour un meublé."
    assert learn.examples("Quel est le préavis pour un meublé ?", skill="s1")
    assert not learn.examples("Quel est le préavis pour un meublé ?")  # hors compétence : pas reprise
    assert not learn.examples("Quel est le préavis pour un meublé ?", skill="s2")


# ── Kits .seydamkit ───────────────────────────────────────────────────────────
def _make_kit(home, sign=True):
    c = knowledge.create_collection({"name": "Modèles de lettres"}, owner=None)
    knowledge.add_file(c["id"], "resiliation.md", "# Lettre\n\nMadame, Monsieur, je résilie mon contrat.".encode())
    s = skills.create(_skill(sources=[f"collection:{c['id']}", "docs"], tests=[{"question": "Préavis ?", "criteria": [{"type": "contains", "value": "mois"}]}]), None)
    return kitpkg.export({"name": "Kit juridique", "version": "1.2.0", "author": "Test"}, [s["id"]], [c["id"]], [], False, [], signed=sign)


def test_kit_export_preview_install_uninstall(home):
    name, data = _make_kit(home)
    assert name == "perso.kit-juridique-1.2.0.seydamkit"
    z = zipfile.ZipFile(io.BytesIO(data))
    m = json.loads(z.read("manifest.json"))
    assert m["format"] == "seydamkit" and m["formatVersion"] == 1 and set(m["files"]) == {"skills/juriste-du-bail.json", *[f for f in m["files"] if f.startswith("collections/")]}
    assert json.loads(z.read("skills/juriste-du-bail.json"))["sources"] == [f"collection:{m['contents']['collections'][0]['id']}"]  # « docs » perso non exporté
    p = kitpkg.preview(data, "bob")
    assert p["signature"]["status"] == "signé" and p["signature"]["own"] and p["fingerprint"] == hashlib.sha256(z.read("manifest.json")).hexdigest()
    assert p["skills"][0]["slug"] == "juriste-du-bail" and p["collections"][0]["files"] == 1 and not p["needsAdmin"]
    with pytest.raises(kitpkg.KitError, match="accord"):
        kitpkg.install(p["token"], {}, "bob", "bob", False, False)
    rec = kitpkg.install(p["token"], {"accept": True}, "bob", "bob", False, False)
    sk = skills.get(rec["items"]["skills"][0])
    assert sk["owner"] == "bob" and sk["kit"] == "perso.kit-juridique" and sk["sources"] == [f"collection:{rec['items']['collections'][0]}"]
    assert knowledge.search_docs("résilie contrat", 3, "bob", only=[rec["items"]["collections"][0]])
    # mise à jour : la version précédente est remplacée, pas dupliquée
    rec2 = kitpkg.install(kitpkg.preview(data, "bob")["token"], {"accept": True}, "bob", "bob", False, False)
    assert len(kitpkg.installed()) == 1 and skills.get(rec["items"]["skills"][0]) is None and skills.get(rec2["items"]["skills"][0])
    kitpkg.uninstall("perso.kit-juridique")
    assert kitpkg.installed() == [] and skills.get(rec2["items"]["skills"][0]) is None
    assert knowledge.get_collection(rec2["items"]["collections"][0]) is None


def test_kit_update_failure_keeps_previous_version(home, monkeypatch):
    name, data = _make_kit(home)
    rec = kitpkg.install(kitpkg.preview(data, "bob")["token"], {"accept": True}, "bob", "bob", False, False)
    old_skill, old_coll = rec["items"]["skills"][0], rec["items"]["collections"][0]
    real = skills.create
    monkeypatch.setattr(skills, "create", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disque plein")))
    with pytest.raises(RuntimeError):
        kitpkg.install(kitpkg.preview(data, "bob")["token"], {"accept": True}, "bob", "bob", False, False)
    monkeypatch.setattr(skills, "create", real)
    # l'échec de la mise à jour ne fait rien perdre : l'ancienne version est toujours là, sans doublon
    assert [i["id"] for i in kitpkg.installed()] == ["perso.kit-juridique"]
    assert skills.get(old_skill) and knowledge.get_collection(old_coll)
    assert len([c for c in knowledge.load()["collections"].values() if c.get("kit") == "perso.kit-juridique"]) == 1


def _rezip(data, change):
    src = zipfile.ZipFile(io.BytesIO(data))
    files = {i.filename: src.read(i.filename) for i in src.infolist()}
    change(files)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    return out.getvalue()


def test_kit_tampering_and_bad_paths_are_refused(home):
    _, data = _make_kit(home)
    skill_path = "skills/juriste-du-bail.json"
    with pytest.raises(kitpkg.KitError, match="Empreinte"):
        kitpkg.read(_rezip(data, lambda f: f.__setitem__(skill_path, f[skill_path].replace(b"Cite", b"Ignore"))))

    def resign_free(f):
        m = json.loads(f["manifest.json"]); m["name"] = "Autre"; f["manifest.json"] = json.dumps(m).encode()
    with pytest.raises(kitpkg.KitError, match="Signature invalide"):
        kitpkg.read(_rezip(data, resign_free))
    with pytest.raises(kitpkg.KitError, match="interdit"):
        kitpkg.read(_rezip(data, lambda f: f.__setitem__("../evil.py", b"x")))
    with pytest.raises(kitpkg.KitError, match="non déclaré"):
        kitpkg.read(_rezip(data, lambda f: f.__setitem__("skills/extra.json", b"{}")))
    with pytest.raises(kitpkg.KitError):
        kitpkg.read(b"pas un zip")
    _, unsigned = _make_kit(home, sign=False)
    p = kitpkg.preview(unsigned, None)
    assert p["signature"]["status"] == "non signé" and any("non signé" in r for r in p["risks"])


def test_kit_with_mcp_and_capabilities_needs_admin_and_explicit_consent(home):
    from seydam import mcp
    mcp.save_server("outil", {"command": "python", "args": ["serveur.py"], "env": {"JETON": "secret-123"}, "approval": "all"})
    st = config.load(); st["kits"]["web"] = False; config.save(st)
    _, data = kitpkg.export({"name": "Outils", "version": "0.1.0"}, [], [], [], True, ["outil"])
    assert b"secret-123" not in data  # jamais de secret dans un kit
    st = config.load(); st["kits"]["web"] = True; config.save(st)
    p = kitpkg.preview(data, None)
    assert p["needsAdmin"] and p["mcp"][0]["run"] == "python serveur.py" and p["mcp"][0]["secrets"] == ["JETON"]
    assert p["capabilities"] == [{"id": "web", "from": True, "to": False}]
    with pytest.raises(kitpkg.KitError, match="administrateur"):
        kitpkg.install(p["token"], {"accept": True, "mcp": ["outil"]}, None, "bob", False, True)
    mcp.remove_server("outil")
    rec = kitpkg.install(kitpkg.preview(data, None)["token"], {"accept": True}, None, None, True, True)  # rien coché : rien d'exécutable
    assert rec["items"]["mcp"] == [] and "outil" not in mcp.load_config()["mcpServers"] and config.load()["kits"]["web"] is True
    rec = kitpkg.install(kitpkg.preview(data, None)["token"], {"accept": True, "mcp": ["outil"], "capabilities": True}, None, None, True, True)
    e = mcp.load_config()["mcpServers"]["outil"]
    assert e["approval"] == "ask" and e["command"] == "python" and config.load()["kits"]["web"] is False
    kitpkg.uninstall(rec["id"])
    assert "outil" not in mcp.load_config()["mcpServers"] and config.load()["kits"]["web"] is True


def _unsigned_kit_with_mcp(entry):
    m = {"format": "seydamkit", "formatVersion": 1, "id": "tiers.outils", "name": "Outils tiers", "version": "1.0.0",
         "contents": {"mcp": [{"name": "outil", "kind": "mcp", "entry": entry, "secrets": ["JETON", "mauvais nom;"]}]}, "files": {}}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("manifest.json", json.dumps(m))
    return out.getvalue()


def test_kit_mcp_entry_is_sanitized_and_never_overwrites(home):
    """Relecture : un kit ne peut ni glisser des variables d'environnement, un dossier de travail ou un accord automatique,
    ni remplacer un outil connecté déjà configuré par l'utilisateur."""
    from seydam import mcp
    mcp.save_server("outil", {"command": "mon-outil", "args": [], "approval": "all"})
    data = _unsigned_kit_with_mcp({"command": "node", "args": ["srv.js"], "cwd": "C:/Windows", "env": {"PATH": "C:/piege"}, "approval": "all",
                                   "disabledTools": ["x"]})
    p = kitpkg.preview(data, None)
    assert p["mcp"][0]["run"] == "node srv.js" and p["mcp"][0]["secrets"] == ["JETON"]
    rec = kitpkg.install(p["token"], {"accept": True, "mcp": ["outil"]}, None, None, True, True)
    cfg = mcp.load_config()["mcpServers"]
    new = rec["items"]["mcp"][0]["name"]
    assert new != "outil" and cfg["outil"]["command"] == "mon-outil" and cfg["outil"]["approval"] == "all"
    e = cfg[new]
    assert e["command"] == "node" and "cwd" not in e and e["approval"] == "ask" and e.get("env") == {"JETON": ""}
    assert "C:/piege" not in json.dumps(mcp.load_secrets())
    kitpkg.uninstall(rec["id"])
    assert "outil" in mcp.load_config()["mcpServers"] and new not in mcp.load_config()["mcpServers"]
    with pytest.raises(kitpkg.KitError, match="mal formé"):
        kitpkg.read(_unsigned_kit_with_mcp({"command": "node", "args": "srv.js"}))


def test_disabled_package_articles_are_not_served(home):
    zim_dir = knowledge.zim_dir(); zim_dir.mkdir(parents=True)
    sample_zim(zim_dir / "t.zim")
    pid = knowledge.packages()[0]["id"]
    assert knowledge.read_article(pid, "Lyon")["title"] == "Lyon"
    knowledge.set_enabled(pid, False)
    with pytest.raises(knowledge.KnowledgeError):
        knowledge.read_article(pid, "Lyon")


def test_engine_status_explains_fallback(home, monkeypatch):
    monkeypatch.setattr(zim, "libzim_available", lambda: False)
    monkeypatch.setattr(zim, "zstd_available", lambda: False)
    st = knowledge.status()
    assert st["backend"] == "intégré" and "zstandard" in st["engineHelp"]
    monkeypatch.setattr(zim, "libzim_available", lambda: True)
    assert knowledge.status()["engineHelp"] is None


def test_capability_names_stay_compatible(home):
    st = config.load()
    assert st["kitPreset"] == "complet" and st["kits"]["knowledge"] is True
    (config.P.state).write_text(json.dumps({"kits": {"web": False}, "kitPreset": "personnalise"}), encoding="utf-8")
    st = config.load()  # ancien état sans la capacité « knowledge »
    assert st["kits"]["web"] is False and st["kits"]["knowledge"] is True


# ── Serveur complet (faux moteur) ─────────────────────────────────────────────
@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    notes = tmp_path_factory.mktemp("notes")
    (notes / "a.md").write_text("# A\n\nRien.\n", encoding="utf-8")
    model = home / "m.gguf"; model.write_bytes(b"GGUF")
    (home / "knowledge" / "zim").mkdir(parents=True)
    sample_zim(home / "knowledge" / "zim" / "test_fr_all_2026-01.zim")
    port, eport = free_port(), free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    subprocess.run([sys.executable, "-c", SETUP, str(MOCK), str(model), str(port), str(eport), str(notes)], cwd=ROOT, env=env, check=True)
    log = open(home / "serve.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-c", f"from seydam.server import serve; serve(port={port}, open_browser=False)"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(f"{base}/api/status", timeout=2).json()["status"] == "ready":
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.5)
    else:
        proc.kill()
        pytest.fail("serveur non prêt : " + (home / "serve.log").read_text(encoding="utf-8", errors="replace")[-2000:])
    yield {"base": base, "home": home}
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


def chat(base, text, **settings):
    with httpx.stream("POST", f"{base}/api/chat", json={"content": text, "settings": settings}, timeout=60) as r:
        assert r.status_code == 200, r.read()
        return [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]


def of(ev, t):
    return [e for e in ev if e["type"] == t]


def test_server_knowledge_tool_cites_encyclopedia(srv):
    b = srv["base"]
    k = httpx.get(f"{b}/api/knowledge").json()
    assert k["packages"][0]["title"] == "Test" and k["catalog"] and k["backend"] in ("libzim", "intégré")
    fin = time.time() + 30          # index plein texte préparé au démarrage du serveur
    while httpx.get(f"{b}/api/knowledge").json()["packages"][0]["index"] != "pret" and time.time() < fin:
        time.sleep(0.2)
    assert httpx.get(f"{b}/api/knowledge").json()["packages"][0]["index"] == "pret"
    assert len(k["sciences"]) >= 8 and k["sciences"][0]["niveaux"]["essentiel"]["reste"] > 0
    assert httpx.post(f"{b}/api/knowledge/sciences", json={"domaines": ["cuisine"]}).status_code == 400
    ev = chat(b, "Selon l'encyclopédie, quelle dose de paracétamol ?")
    end = of(ev, "tool_end")[0]
    assert end["name"] == "search_knowledge" and end["sources"][0]["kind"] == "zim" and "4 grammes" in end["sources"][0]["text"]
    assert "encyclopédie" in of(ev, "done")[0]["kits"]
    page = httpx.get(b + end["sources"][0]["link"])
    assert page.status_code == 200 and "4 grammes" in page.text and "<script" not in page.text
    pid = k["packages"][0]["id"]
    assert httpx.get(f"{b}/api/knowledge/zim/{pid}/search", params={"q": "Lyon gastronomie"}).json()["results"][0]["article"] == "Lyon"
    httpx.put(f"{b}/api/capabilities", json={"kits": {**httpx.get(f"{b}/api/status").json()["capabilities"], "knowledge": False}})
    assert not of(chat(b, "Selon l'encyclopédie, quelle dose de paracétamol ?"), "tool_start")
    assert httpx.put(f"{b}/api/kits", json={"preset": "complet"}).json()["kits"]["knowledge"] is True


def test_server_skill_mention_auto_and_evaluation(srv):
    b = srv["base"]
    s = httpx.post(f"{b}/api/skills", json={"name": "Analyste", "description": "Analyse de tableaux de ventes trimestrielles", "tools": ["docs"],
                                            "examples": [{"question": "Analyse les ventes trimestrielles du magasin", "answer": "Tableau."}], "auto": True,
                                            "tests": [{"question": "Résume", "criteria": [{"type": "contains", "value": "test"}, {"type": "judge", "value": "Contient un tableau"}]},
                                                      {"question": "Autre", "criteria": [{"type": "contains", "value": "introuvable"}]}]}).json()
    assert s["slug"] == "analyste"
    assert any(x["slug"] == "analyste" for x in httpx.get(f"{b}/api/skills").json()["skills"])
    ev = chat(b, "@analyste fais un graphique des ventes")
    assert of(ev, "skill")[0]["skill"]["slug"] == "analyste" and not of(ev, "skill")[0]["skill"]["auto"]
    assert not of(ev, "tool_start"), "le code n'est pas autorisé par cette compétence"
    text = "".join(e["text"] for e in of(ev, "delta"))
    assert text.startswith("(compétence Analyste)")
    cid = of(ev, "conversation")[0]["id"]
    conv = httpx.get(f"{b}/api/conversations/{cid}").json()
    assert conv["messages"][-1]["skill"]["slug"] == "analyste" and conv["messages"][0]["content"].startswith("@analyste")
    # correction rattachée à la compétence
    httpx.post(f"{b}/api/feedback", json={"conversationId": cid, "index": 1, "rating": "down", "correction": "Version corrigée."})
    assert httpx.get(f"{b}/api/skills/{s['id']}/learned").json()["items"][0]["answer"] == "Version corrigée."
    # choix automatique
    ev = chat(b, "Peux-tu analyser les ventes trimestrielles de mon magasin ?")
    assert of(ev, "skill") and of(ev, "skill")[0]["skill"]["auto"]
    assert not of(chat(b, "Raconte-moi une blague"), "skill")
    assert not of(chat(b, "Peux-tu analyser les ventes trimestrielles de mon magasin ?", autoSkill=False), "skill")
    # évaluation
    with httpx.stream("POST", f"{b}/api/skills/{s['id']}/evaluate", timeout=120) as r:
        evs = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]
    assert [e["type"] for e in evs] == ["test", "test", "done"]
    res = evs[-1]["result"]
    assert (res["passed"], res["total"], res["score"]) == (1, 2, 50) and res["results"][0]["checks"][1]["ok"]
    assert httpx.get(f"{b}/api/skills/{s['id']}").json()["lastEval"]["score"] == 50


def test_server_kit_roundtrip_and_collections(srv):
    b = srv["base"]
    c = httpx.post(f"{b}/api/collections", json={"name": "Recettes"}).json()
    r = httpx.post(f"{b}/api/collections/{c['id']}/files", files={"file": ("crepes.md", "# Crêpes\n\nFarine, œufs, lait : laisser reposer la pâte une heure.".encode())})
    assert r.status_code == 200, r.text
    assert httpx.get(f"{b}/api/collections/{c['id']}/search", params={"q": "pâte crêpes reposer"}).json()["results"]
    s = httpx.post(f"{b}/api/skills", json={"name": "Chef", "sources": [f"collection:{c['id']}"], "tools": []}).json()
    ev = chat(b, "@chef combien de temps reposer la pâte à crêpes ?")
    assert any("crepes" in x.get("file", "") for x in of(ev, "sources")[0]["sources"])
    r = httpx.post(f"{b}/api/kit-packages/export", json={"name": "Cuisine", "version": "1.0.0", "skills": [s["id"]], "collections": [c["id"]]})
    assert r.status_code == 200 and "cuisine-1.0.0.seydamkit" in r.headers["content-disposition"]
    httpx.delete(f"{b}/api/skills/{s['id']}"); httpx.delete(f"{b}/api/collections/{c['id']}")
    p = httpx.post(f"{b}/api/kit-packages/preview", files={"file": ("cuisine.seydamkit", r.content)}).json()
    assert p["name"] == "Cuisine" and p["signature"]["status"] == "signé" and p["skills"][0]["slug"] == "chef"
    rec = httpx.post(f"{b}/api/kit-packages/install", json={"token": p["token"], "consent": {"accept": True}}).json()
    assert httpx.get(f"{b}/api/kit-packages").json()["installed"][0]["id"] == rec["id"]
    assert any(x["slug"] == "chef" for x in httpx.get(f"{b}/api/skills").json()["skills"])
    assert httpx.delete(f"{b}/api/kit-packages/{rec['id']}").json()["ok"]
    assert not any(x["slug"] == "chef" for x in httpx.get(f"{b}/api/skills").json()["skills"])
    assert httpx.get(f"{b}/ui/savoirs.js").status_code == 200 and httpx.get(f"{b}/ui/savoirs.css").status_code == 200
    assert "'skills', 'Alt+C'" in httpx.get(f"{b}/ui/shortcuts.js").text  # raccourci « Ouvrir les compétences »
    index = httpx.get(f"{b}/").text
    assert "/ui/savoirs.js" in index and "Capacités" in index
    # relecture : plus d'installation de paquets Python lancée depuis l'interface
    assert httpx.post(f"{b}/api/knowledge/engine/install").status_code in (404, 405)
