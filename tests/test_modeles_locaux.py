"""Modèles déjà présents sur l'ordinateur : trouvés dans le dossier choisi, ajoutés sans être copiés, retirés sans être effacés.

Uniquement des dossiers jetables : ni le vrai dossier personnel ni le réseau ne sont touchés."""
import hashlib
import json
import os
import time
from pathlib import Path

import pytest
from test_hub import HW, gguf_bytes, home  # noqa: F401  (fixture réutilisée)

from seydam import hub, models, wsl
from seydam import modeles_locaux as L


@pytest.fixture()
def etat(home, monkeypatch):  # noqa: F811
    from seydam.config import P
    monkeypatch.setattr(P, "home", home / "seydam"); P.home.mkdir()     # les modèles d'essai sont à côté, pas dedans
    monkeypatch.setattr(hub, "arch_support", lambda st, arch: {"status": {"neuve": "update", "inconnue": "unsupported"}.get(arch, "ok")})
    monkeypatch.setattr(wsl, "remove_models", lambda *a: pytest.fail("aucune copie Linux à supprimer"))
    return {"hardware": HW, "goal": "balanced", "models": [], "plans": {}, "engine": {"backend": "cuda"}}


def poser(d, nom, **kw):
    d.mkdir(parents=True, exist_ok=True)
    (d / nom).write_bytes(gguf_bytes(**kw))
    return d / nom


def par_nom(r):
    return {m["name"]: m for m in r["modeles"]}


def test_dossier_choisi(etat, tmp_path):
    d = tmp_path / "mes modèles"
    poser(d / "a", "Qwen-Coder-7B-Q4_K_M.gguf", arch="qwen2", label="7B")
    poser(d / "a", "mmproj-F16.gguf", arch="clip"); poser(d / "a", "mmproj-Q8_0.gguf", arch="clip")
    for i in (1, 2):
        poser(d / "b", f"Grand-Q8_0-0000{i}-of-00002.gguf")
    poser(d / "c", "Trou-Q8_0-00001-of-00003.gguf"); poser(d / "c", "Bout-Q8_0-00002-of-00002.gguf")
    poser(d / "d", "phrases.gguf", arch="nomic-bert"); poser(d / "d", "Neuf-Q8_0.gguf", arch="neuve"); poser(d / "d", "Etrange-Q8_0.gguf", arch="inconnue")
    (d / "d" / "abime.gguf").write_bytes(b"GGUF\x03"); (d / "d" / "faux.gguf").write_bytes(b"bonjour" * 50)
    (d / "d" / "x.safetensors").write_bytes(b"x")
    r = L.chercher(str(d), etat); m = par_nom(r)
    assert r["autres"] and not r["ecourtee"]
    assert {k: v["raison"] for k, v in m.items()} == {"Qwen-Coder-7B": None, "Grand": None, "Trou": "incomplet", "Bout": "incomplet", "phrases": "annexe",
                                                      "Neuf": "moteur", "Etrange": "architecture", "abime": "illisible", "faux": "illisible"}
    q = m["Qwen-Coder-7B"]
    assert q["vision"] and q["quant"] == "Q4_K_M" and q["avis"]["tps"] > 0 and not q["installe"]
    assert m["Grand"]["fileBytes"] == sum(f.stat().st_size for f in (d / "b").iterdir())      # toutes les parties
    fiche = L._vus[q["cle"]]
    assert fiche["mmproj"].endswith("mmproj-Q8_0.gguf") and "code" in fiche["roles"] and "vision" in fiche["roles"]
    assert set(L._vus) == {v["cle"] for v in m.values() if not v["raison"]}      # rien d'autre ne peut être ajouté


def test_projecteur_du_bon_modele(etat, tmp_path):
    """Dossier qui mélange les modèles : un projecteur vision ne va qu'au modèle dont il porte le nom."""
    d = tmp_path / "vrac"
    for n in ("Alpha-4B-Q8_0.gguf", "Beta-4B-Q8_0.gguf"):
        poser(d, n)
    poser(d, "mmproj-Alpha-4B-F16.gguf", arch="clip")
    m = par_nom(L.chercher(str(d), etat))
    assert m["Alpha-4B"]["vision"] and not m["Beta-4B"]["vision"]


def test_magasin_a_manifestes(etat, tmp_path):
    d = tmp_path / "magasin"
    def blob(**kw):
        b = gguf_bytes(**kw); h = hashlib.sha256(b).hexdigest()
        (d / "blobs").mkdir(parents=True, exist_ok=True); (d / "blobs" / f"sha256-{h}").write_bytes(b)
        return "sha256:" + h
    def manifeste(chemin, *couches):
        f = d / "manifests/registre" / chemin; f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"layers": [{"mediaType": "application/vnd.x.image." + t, "digest": g} for t, g in couches]}))
    manifeste("library/qwen3/4b", ("model", blob(arch="qwen3", label="4B")), ("projector", blob(arch="clip")), ("license", "sha256:" + "0" * 64))
    manifeste("awa/conte/latest", ("model", blob(label="1.7B")))
    manifeste("library/piege/latest", ("model", "sha256:../../secret"))
    m = par_nom(L.chercher(str(d), etat))
    assert set(m) == {"qwen3:4b", "awa/conte:latest"} and m["qwen3:4b"]["vision"] and m["qwen3:4b"]["quant"] == "Q4_K_M"
    assert L._vus[m["qwen3:4b"]["cle"]]["id"] == "local-qwen3-4b"


def test_ajoute_sur_place_puis_retire(etat, tmp_path):
    a, b = poser(tmp_path / "x", "Meme-4B-Q8_0.gguf"), poser(tmp_path / "y", "Meme-4B-Q8_0.gguf", label="4B")
    e = L.ajouter(etat, L.decrire(a)); f = L.ajouter(etat, L.decrire(b))
    assert e["id"] != f["id"] == f["meta"]["id"] and len(etat["models"]) == 2
    L.ajouter(etat, L.decrire(a)); assert len(etat["models"]) == 2      # le même fichier n'est pas ajouté deux fois
    assert os.path.samefile(e["path"], a) and models.as_candidate(e)["quality"] > 0
    assert all(m["installe"] for m in L.chercher(str(tmp_path / "x"), etat)["modeles"])
    etat["active"] = e["id"]
    r = models.uninstall(etat, e["id"])
    assert a.exists() and r["removed"] == [] and r["kept"][0]["why"] == "external" and etat["active"] == f["id"]
    b.unlink()
    with pytest.raises(L.LocalError):
        L.ajouter(etat, {**f, "meta": f["meta"]})


def test_copie_du_moteur_linux_supprimee(etat, tmp_path, monkeypatch):
    f = poser(tmp_path / "x", "Copie-4B-Q8_0.gguf"); e = L.ajouter(etat, L.decrire(f))
    etat["engine"] = {"wsl": {"distro": "D"}}; vus = []
    monkeypatch.setattr(wsl, "on_windows_drive", lambda p: True)
    monkeypatch.setattr(wsl, "remove_models", lambda d, n: vus.append((d, n)) or n)
    models.uninstall(etat, e["id"])
    assert vus == [("D", ["Copie-4B-Q8_0.gguf"])] and f.exists()


def test_emplacements_connus(tmp_path, monkeypatch):
    for k in ("HF_HUB_CACHE", "HF_HOME", "OLLAMA_MODELS", "LOCALAPPDATA"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(L.Path, "home", lambda: tmp_path)
    assert not [x for x in L.emplacements() if str(tmp_path) in x["path"]]
    (tmp_path / ".lmstudio/models").mkdir(parents=True); (tmp_path / "ailleurs").mkdir()
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "ailleurs"))
    assert [x["nom"] for x in L.emplacements() if str(tmp_path) in x["path"]] == ["LM Studio", "Ollama"]


def test_dossiers_refuses(etat, home):  # noqa: F811
    for mal in ("", str(home / "absent"), str(home / "seydam")):
        with pytest.raises(L.LocalError):
            L.chercher(mal, etat)


def test_reserve_aux_administrateurs():
    from seydam.auth_web import RULES
    regle = next(r for r in RULES if "/api/models/locaux/ajouter".startswith(r[0]))
    assert regle[3] == ("modeles.admin",)


def test_fichier_disparu_dit_clairement(etat, tmp_path, monkeypatch):
    from seydam import config, errors, server
    f = poser(tmp_path / "x", "Parti-4B-Q8_0.gguf"); e = L.ajouter(etat, L.decrire(f)); f.unlink()
    monkeypatch.setattr(config, "load", lambda: etat)
    rt = server.Runtime() if hasattr(server, "Runtime") else type(server.RT)()
    assert rt.launch(e["id"]) is False
    assert errors.classify(rt.info["error"])[0] == "model.fichier_absent"


# ── envoi depuis un autre appareil ──
@pytest.fixture()
def client(etat, monkeypatch):
    from fastapi.testclient import TestClient

    from seydam import __main__, autopick, config, server
    monkeypatch.setattr(config.P, "state", config.P.home / "state.json")
    monkeypatch.setattr(config.P, "models", config.P.home / "models")
    monkeypatch.setattr(__main__, "tune_installed", lambda *a, **k: None)
    monkeypatch.setattr(autopick, "apply", lambda s: None)
    config.save(etat)
    return TestClient(server.app, client=("127.0.0.1", 5555), base_url="http://localhost", headers={"Origin": "http://localhost"})


def _envoyer(cl, nom, octets, coupe=None):
    u = "/api/models/locaux/envoi"
    r = cl.post(u, json={"fichiers": [{"nom": nom, "taille": len(octets), "date": 1}]})
    if r.status_code != 200:
        return r
    lot, recu = r.json()["lot"], r.json()["fichiers"][0]["recu"]
    while recu < len(octets):
        r = cl.put(f"{u}/{lot}", params={"nom": nom, "debut": recu}, content=octets[recu:recu + 9000])
        if r.status_code != 200:
            return r
        recu = r.json()["recu"]
        if coupe and recu >= coupe:
            return lot, recu
    return cl.post(f"{u}/{lot}/fin")


def test_envoi_par_morceaux_reprise_et_retrait(client, home):
    from seydam import config, models
    octets = gguf_bytes()
    lot, recu = _envoyer(client, "Perso-7B-Q4_K_M.gguf", octets, coupe=1)
    assert 0 < recu < len(octets)
    # réponse perdue : le même morceau renvoyé n'est pas écrit deux fois
    assert client.put(f"/api/models/locaux/envoi/{lot}", params={"nom": "Perso-7B-Q4_K_M.gguf", "debut": 0}, content=octets[:9000]).json()["recu"] == recu
    assert client.post(f"/api/models/locaux/envoi/{lot}/fin").status_code == 400                     # pas terminé
    r = _envoyer(client, "Perso-7B-Q4_K_M.gguf", octets)                                            # même fichier : reprise
    assert r.status_code == 200, r.text
    for _ in range(100):
        m = config.load()["models"]
        if m:
            break
        time.sleep(.05)
    f = Path(m[0]["path"])
    assert f.read_bytes() == octets and f.parent == config.P.models / "envois" / lot
    client.delete(f"/api/models/locaux/envoi/{lot}")
    assert f.is_file()                                                                               # un modèle ajouté ne s'annule pas
    s = config.load()
    models.uninstall(s, m[0]["id"])
    assert not f.exists()                                                                            # envoyé à Seydam : retiré avec le modèle


def test_envoi_refuse(client, home):
    from seydam import config
    d = config.P.models / "envois"
    assert _envoyer(client, "film.mp4", b"GGUF").status_code == 400
    assert _envoyer(client, "faux.gguf", b"MZ" + b"x" * 50).status_code == 400
    assert _envoyer(client, "abime.gguf", b"GGUF" + b"x" * 50).status_code == 400
    assert _envoyer(client, "sens.gguf", gguf_bytes(arch="nomic-bert")).status_code == 400
    u = "/api/models/locaux/envoi"
    assert client.post(u, json={"fichiers": [{"nom": "a.gguf", "taille": 2 ** 41, "date": 1}]}).status_code == 400      # disque trop petit
    r = client.post(u, json={"fichiers": [{"nom": "../../b.gguf", "taille": 9, "date": 1}]}).json()
    assert r["fichiers"][0]["nom"] == "b.gguf"
    assert client.put(f"{u}/{r['lot']}", params={"nom": "../b.gguf", "debut": 0}, content=b"GGUF").status_code == 400
    assert client.put(f"{u}/{r['lot']}", params={"nom": "b.gguf", "debut": 0}, content=b"GGUF" * 9).status_code == 400  # plus long qu'annoncé
    assert client.delete(f"{u}/{r['lot']}").json()["ok"] and not (d / r["lot"]).exists()
    assert client.delete(f"{u}/..").status_code in (400, 404, 405) and not [x for x in d.rglob("*.gguf*") if "faux" not in x.name]
