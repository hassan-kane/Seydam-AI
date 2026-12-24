"""Création d'images (seydam/images.py) : faux moteur local, galerie par compte, outil des conversations, repli et erreurs."""
import base64
import http.server
import io
import json
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))

from seydam import config, errors, images  # noqa: E402


def png(w=64, h=48, c="red", fmt="PNG", **k):
    b = io.BytesIO(); Image.new("RGB", (w, h), c).save(b, fmt, **k); return b.getvalue()


class Moteur(http.server.BaseHTTPRequestHandler):
    """sd-server : une demande, deux étapes, puis l'image ; « panne » échoue, « lente » attend d'être annulée."""
    recu, travaux = [], {}

    def log_message(self, *a): pass

    def _dire(self, o, code=200):
        d = json.dumps(o).encode(); self.send_response(code); self.send_header("content-length", str(len(d))); self.end_headers(); self.wfile.write(d)

    def do_POST(self):
        b = self.rfile.read(int(self.headers.get("content-length") or 0))
        if self.path.endswith("/cancel"):
            self.travaux[self.path.split("/")[-2]]["annule"] = True; return self._dire({})
        r = json.loads(b); self.recu.append({**r, "cle": self.headers.get("authorization")})
        i = f"job{len(self.recu)}"; self.travaux[i] = {"r": r, "n": 0}; self._dire({"id": i}, 202)

    def do_GET(self):
        t = self.travaux[self.path.split("/")[-1]]; t["n"] += 1; p = t["r"]["prompt"]
        if t.get("annule"): return self._dire({"status": "cancelled"})
        if "panne" in p: return self._dire({"status": "failed", "error": {"message": "x"}})
        if "lente" in p or t["n"] < 2: return self._dire({"status": "generating", "progress": {"stage": "sampling", "completed": t["n"], "total": 4}})
        if "video_frames" in t["r"]: return self._dire({"status": "completed", "result": {"b64_json": base64.b64encode(b"video").decode()}})
        self._dire({"status": "completed", "result": {"images": [{"b64_json": base64.b64encode(png(t["r"]["width"] // 16, t["r"]["height"] // 16, "blue")).decode()}]}})


@pytest.fixture()
def moteur(monkeypatch, tmp_path):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Moteur); threading.Thread(target=s.serve_forever, daemon=True).start()
    Moteur.recu.clear(); Moteur.travaux.clear(); images.TRAVAUX.clear()
    monkeypatch.setattr(images, "PORT", s.server_port); monkeypatch.setattr(images, "demarrer", lambda *_: None)
    monkeypatch.setattr(images, "installee", lambda *_: True); monkeypatch.setattr(images, "_cle", "k")
    monkeypatch.setattr(images, "galerie", lambda: tmp_path / "galerie")
    yield Moteur
    s.shutdown()


def _attendre(t, s=15):
    t0 = time.time()
    while t["etat"] == "encours" and time.time() - t0 < s:
        time.sleep(0.05)
    return t


def test_creer_retoucher_et_galerie(moteur):
    t = _attendre(images.lancer("a red cat", "paysage", [], 2, "ana", 5, "un chat roux"))
    assert t["etat"] == "fini" and [m["seed"] for m in t["images"]] == [5, 6] and t["images"][0]["demande"] == "un chat roux"
    r = moteur.recu[0]
    assert (r["width"], r["height"], r["prompt"], r["cle"]) == (1280, 832, "a red cat", "Bearer k") and r["ref_images"] == [] and r["sample_params"]["sample_steps"] == 4
    d, m = images.trouver(t["images"][0]["id"], "ana")
    assert Image.open(d / "image.png").size == (80, 52) and (d / "vignette.jpg").exists()
    # chaque compte ne voit que ses images
    assert len(images.lister("ana")) == 2 and images.lister("bob") == []
    with pytest.raises(LookupError):
        images.trouver(m["id"], "bob")
    for mauvais in ("../x", "", None, "g" * 12):
        with pytest.raises(LookupError):
            images.trouver(mauvais, "ana")
    # retouche : proportions de l'image de départ
    t = _attendre(images.lancer("winter", None, [(m["id"], png(400, 200))], 1, "ana"))
    r = moteur.recu[-1]
    assert t["etat"] == "fini" and len(r["ref_images"]) == 1 and abs(r["width"] / r["height"] - 2) < 0.05 and r["width"] % 16 == r["height"] % 16 == 0
    images.supprimer(m["id"], "ana"); assert len(images.lister("ana")) == 2


def test_echec_annulation_et_limite(moteur):
    t = _attendre(images.lancer("panne", None, [], 1, "ana"))
    assert t["etat"] == "erreur" and errors.classify(t["erreur"])[0] == "images.failed"
    ts = [images.lancer("lente", None, [], 1, "ana") for _ in range(3)]
    with pytest.raises(images.ImageError):
        images.lancer("x", None, [], 1, "ana")
    for x in ts:
        x["arret"] = True
    assert [_attendre(x)["etat"] for x in ts] == ["annule"] * 3 and images.lister("ana") == []


def test_photo_sans_metadonnees():
    ex = Image.Exif(); ex[0x0112] = 6; ex[0x010F] = "Appareil"   # photo couchée, marque de l'appareil
    r = Image.open(io.BytesIO(images.preparer(png(4000, 1000, fmt="JPEG", exif=ex))))
    assert r.size[1] == 1536 and r.size[0] < r.size[1] and not r.getexif() and r.format == "PNG"
    with pytest.raises(images.ImageError):
        images.preparer(b"pas une image")


def test_chaque_systeme(monkeypatch):
    assert all(len(sha) == 64 and nom.endswith(".zip") for nom, sha in images.BINAIRES.values()) and all(len(f[4]) == 64 for d in images.MODELES.values() for f in d["fichiers"].values())
    st = {"hardware": {"ram": {"total": 32 * 1024 ** 3}, "gpus": [{"vram": 12 * 10 ** 9, "integrated": False}]}}
    monkeypatch.setattr(images, "binaire", lambda: ("x.zip", "y")); monkeypatch.setattr(images.platforms, "os_name", lambda: "linux")
    assert images.impossible(st) is None and not images.lente(st) and images.lente({"hardware": {"gpus": []}})
    assert images.impossible({"hardware": {"ram": {"total": 8 * 1024 ** 3}}})
    monkeypatch.setattr(images, "binaire", lambda: None); assert images.impossible(st)


def test_messages_traduits():
    import re
    src = (Path(images.__file__)).read_text(encoding="utf-8")
    for m in re.findall(r'ImageError\("([^"]+)"\)', src):
        assert errors.classify(m)[0], m


@pytest.fixture()
def client(moteur, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    home = tmp_path / "home"; home.mkdir()
    for k in ("home", "uploads", "conversations", "logs"):
        if hasattr(config.P, k):
            monkeypatch.setattr(config.P, k, home if k == "home" else home / k)
    if hasattr(config, "CONFIG"):
        monkeypatch.setattr(config, "CONFIG", home / "config.json")
    from seydam import images_web, server
    monkeypatch.setattr(images_web, "_modele", lambda mid=None: None)
    return TestClient(server.app, client=("127.0.0.1", 5000), base_url="http://localhost")


def test_routes(client, moteur):
    e = client.get("/api/images/etat").json()
    assert e["installee"] and e["travaux"] == [] and e["redacteur"] is None
    assert client.post("/api/images/creer", json={"prompt": " "}).status_code == 400
    m = client.post("/api/images/importer", files={"file": ("ma photo.jpg", png(300, 200, fmt="JPEG"))}).json()
    assert client.post("/api/images/importer", files={"file": ("x.png", b"non")}).status_code == 415
    t = client.post("/api/images/creer", json={"prompt": "en hiver", "sources": [m["id"]], "n": 1}).json()
    for _ in range(80):
        r = client.get(f"/api/images/travaux/{t['id']}").json()
        if r["etat"] != "encours":
            break
        time.sleep(0.1)
    assert r["etat"] == "fini" and r["images"][0]["sources"] == [m["id"]] and "owner" not in r["images"][0]
    assert client.get(f"/api/images/{r['images'][0]['id']}/image.png").headers["content-type"] == "image/png"
    assert client.get(f"/api/images/{r['images'][0]['id']}/meta.json").status_code == 404
    assert client.delete(f"/api/images/{m['id']}").json()["ok"] and len(client.get("/api/images").json()["images"]) == 1
    assert client.get("/api/images/travaux/inconnu").status_code == 404


def test_outil_dans_une_conversation(moteur, monkeypatch, tmp_path):
    """L'image est montrée, puis enregistrée dans le dossier avec l'accord ; refusée hors du dossier."""
    import asyncio

    from seydam import agent, workspace
    monkeypatch.setattr(agent, "UPLOADS", lambda: tmp_path / "envois"); monkeypatch.setattr(config.P, "home", tmp_path / "home")
    root = tmp_path / "p"; root.mkdir(); ws = workspace.Workspace(str(root), "c")

    async def jouer(args, politique, ok=True, conv=None):
        evs = []
        async for e in agent._creer_image(args, ws, politique, conv or {}, {}):
            evs.append(e)
            if isinstance(e, dict) and e["type"] == "approval":
                agent.PENDING[e["id"]].update(ok=ok); agent.PENDING[e["id"]]["event"].set()
        return evs
    evs = asyncio.run(jouer({"description": "logo", "format": "carre", "chemin": "img/logo.jpg"}, "ask"))
    assert [e["type"] for e in evs[:-1]] == ["approval", "approval_done"] and (root / "img" / "logo.png").exists()
    texte, fin = evs[-1]
    assert "img/logo.png" in texte and fin["change"]["path"] == "img/logo.png" and fin["outputs"][0]["kind"] == "image"
    evs = asyncio.run(jouer({"description": "autre", "chemin": "refus.png"}, "ask", ok=False))
    assert not (root / "refus.png").exists() and "refusé" in evs[-1][0] and evs[-1][1]["outputs"]
    assert "Erreur" in asyncio.run(jouer({"description": "x", "chemin": "../../dehors.png"}, "all"))[-1][0]
    # reprendre une image de la conversation
    o = fin["outputs"][0]; conv = {"messages": [{"role": "assistant", "outputs": [o]}]}
    assert images.outil(list(agent._images_de(conv)), True)["function"]["parameters"]["properties"]["a_partir_de"]["enum"] == [o["name"]]
    asyncio.run(jouer({"description": "plus bleu", "a_partir_de": o["name"]}, "all", conv=conv))
    assert len(moteur.recu[-1]["ref_images"]) == 1
    assert "introuvable" in asyncio.run(jouer({"description": "x", "a_partir_de": "rien.png"}, "all"))[-1][0]


def test_choix_du_modele(monkeypatch, tmp_path):
    """Plusieurs modèles : le lecteur commun n'existe qu'une fois et n'est pas effacé tant qu'un modèle s'en sert."""
    monkeypatch.setattr(config.P, "models", tmp_path / "models", raising=False)
    monkeypatch.setattr(images, "serveur", lambda: tmp_path / "sd")
    monkeypatch.setattr(images, "dossier_moteur", lambda: tmp_path / "moteur")
    f, z = images.chemins("flux2-klein-4b"), images.chemins("z-image-turbo")
    assert f["texte"] == z["texte"] and f["diffusion"] != z["diffusion"]
    assert images.modele(None) == images.DEFAUT and not images.installee()
    for p in z.values():
        p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b"x")
    assert images.installee() and images.installee("z-image-turbo") and not images.installee("flux2-klein-4b")
    assert images.modele(None) == "z-image-turbo" and images.modele(None, True) == images.DEFAUT  # lui seul sait retoucher
    assert images.taille("flux2-klein-4b") == sum(x[3] for r, x in images.MODELES["flux2-klein-4b"]["fichiers"].items() if r != "texte")
    for p in f.values():
        p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b"x")
    images.retirer("flux2-klein-4b")
    assert images.installee("z-image-turbo") and not images.installee("flux2-klein-4b")
    c = images._commande(tmp_path / "cle", "z-image-turbo")
    assert str(z["diffusion"]) in c and str(z["texte"]) in c
    images.retirer("z-image-turbo")
    assert not images.installee()


def test_modele_demande_et_retouche(moteur):
    t = _attendre(images.lancer("a red cat", "carre", [], 1, "ana", 5, "un chat", "z-image-turbo"))
    assert moteur.recu[-1]["sample_params"]["sample_steps"] == 8 and t["images"][0]["modele"] == "Z-Image Turbo"
    with pytest.raises(images.ImageError, match="retoucher"):
        images.generer("winter", (512, 512), [png()], mid="z-image-turbo")


def test_routes_choix(client, moteur, monkeypatch):
    from seydam import images_web, server
    e = client.get("/api/images/etat").json()
    assert [m["id"] for m in e["modeles"]] == images.IMAGES and isinstance(e["redacteurs"], list)
    assert client.post("/api/images/installer?modele=inconnu").status_code == 404
    iid = client.post("/api/images/importer", files={"file": ("a.png", png(), "image/png")}).json()["id"]
    r = client.post("/api/images/creer", json={"prompt": "hiver", "sources": [iid], "modele": "z-image-turbo", "preciser": False})
    assert r.status_code == 400 and "retoucher" in r.text
    # modèle qui aide : un modèle local occupé par une réponse n'est jamais coupé, la personne est prévenue
    monkeypatch.setattr(images_web, "_modele", lambda mid=None: {"id": "autre", "name": "Autre"})
    monkeypatch.setattr(server, "_charger", lambda *a: None)
    r = client.post("/api/images/creer", json={"prompt": "un chat", "redacteur": "autre"})
    assert r.status_code == 409 and "autre réponse" in r.text


def test_creer_une_video(moteur, monkeypatch):
    """Demande au moteur : trois passes, finition par petits morceaux (sinon la carte graphique décroche), image de départ recadrée."""
    data = images.generer_video("a sailboat", "portrait", 5, png(300, 200), 7)
    r = moteur.recu[-1]
    assert (r["width"], r["height"], r["video_frames"], r["fps"], r["output_format"]) == (480, 832, 81, 16, "webm") and data == b"video"
    assert r["sample_params"]["sample_method"] == "lcm" and len(r["sample_params"]["custom_sigmas"]) == 4
    assert r["vae_tiling_params"]["enabled"] and r["vae_tiling_params"]["temporal_tiling"]
    assert Image.open(io.BytesIO(base64.b64decode(r["init_image"]))).size == (480, 832)
    assert all((n - 1) % 4 == 0 for n in images.DUREES_VIDEO.values()) and all(v % 32 == 0 for t in images.FORMATS_VIDEO.values() for v in t)
    with pytest.raises(images.ImageError, match="vidéo"):
        images.generer_video("panne", None, 2)
    assert images.VIDEO not in [m["id"] for m in images.catalogue()] and images.modele(images.VIDEO) != images.VIDEO  # jamais proposé pour une image
    c = images._commande(Path("cle"), images.VIDEO)
    assert "--t5xxl" in c and "--llm" not in c and "auto,vae=on" in c


def test_carte_graphique_partagee(monkeypatch):
    """Le modèle de discussion rend la carte pendant la vidéo, puis revient, même si la création échoue ; un modèle distant reste actif."""
    from seydam import hardware, server
    fait = []
    monkeypatch.setattr(server.RT, "loaded_local", lambda: "local"); monkeypatch.setattr(server.RT, "shutdown", lambda: fait.append("rend"))
    monkeypatch.setattr(server.RT, "launch", lambda m, r=True: fait.append((m, r)) or True); monkeypatch.setattr(images, "arreter", lambda: fait.append("moteur"))
    monkeypatch.setitem(server.RT.info, "model", {"id": "local"}); monkeypatch.setitem(server.RT.info, "status", "ready")
    monkeypatch.setattr(hardware, "free_vram_mib", lambda: 11000)
    with server.carte_libre():
        fait.append("video")
    assert fait == ["video"]; fait.clear()   # assez de place : rien ne bouge
    monkeypatch.setattr(hardware, "free_vram_mib", lambda: 900)
    with pytest.raises(ValueError), server.carte_libre():
        assert server.taches.TACHES.moteur.excl  # personne d'autre ne prend le moteur pendant ce temps
        raise ValueError
    assert fait == ["rend", "moteur", ("local", False)] and not server.taches.TACHES.moteur.excl
