"""Montage vidéo (seydam/video.py) : règles du montage, puis vrais fichiers fabriqués et relus par ffmpeg quand il est installé."""
import asyncio
import json
import subprocess
import time

import pytest

from seydam import errors, video

sans_ffmpeg = pytest.mark.skipif(not video.installe(), reason="ffmpeg absent")
A, B, S, F = "a" * 12, "b" * 12, "c" * 12, "f" * 12
MEDIAS = {A: {"nom": "a.mp4", "type": "video", "duree": 10.0, "son": True, "w": 1920, "h": 1080, "fichier": "a.mp4",
              "paroles": [{"d": 1, "f": 3, "t": "Bonjour à tous"}, {"d": 5, "f": 7, "t": "La recette {du} pain"}]},
          F: {"nom": "f.png", "type": "image", "duree": 0, "son": False, "w": 800, "h": 600, "fichier": "f.png"},
          S: {"nom": "s.mp3", "type": "son", "duree": 30.0, "son": True, "w": 0, "h": 0, "fichier": "s.mp3"}}


def test_valider_borne_tout():
    m = video.valider({"format": "xx", "plans": [{"media": A, "debut": -5, "fin": 99, "vitesse": 50, "volume": "fort", "transition": "fondu"}, {"media": "inconnu"}, {"media": S}, "n'importe quoi",
                       {"media": F, "transition": "fondu"}, {"media": A, "debut": 9.99, "fin": 2, "transition": "noir"}],
                       "titres": [{"texte": "  "}, {"texte": "Hé", "debut": 2, "fin": 1, "taille": "énorme"}], "musique": {"media": F}, "soustitres": None}, MEDIAS)
    a, f, c = m["plans"]
    assert m["format"] == "paysage" and (a["debut"], a["fin"], a["vitesse"], a["volume"], a["transition"]) == (0, 10, 4, 1, "aucune")
    assert (f["fin"], f["transition"]) == (4, "fondu") and c["fin"] - c["debut"] == pytest.approx(0.1) and c["transition"] == "aucune"   # trop court pour un enchaînement
    assert [(t["texte"], t["fin"], t["taille"]) for t in m["titres"]] == [("Hé", 2.3, "moyen")] and m["musique"] is None
    assert m["duree"] == pytest.approx(2.5 + 4 - 0.5 + 0.1) and video.valider(m, MEDIAS) == m      # stable
    for x in (None, [], {"plans": "x"}, {"plans": [{"media": [A]}], "titres": 3, "musique": {"media": {}}}):
        assert video.valider(x, MEDIAS)["plans"] == []
    assert video.valider({"plans": [{"media": A, "debut": float("nan"), "fin": True}]}, MEDIAS)["plans"][0]["fin"] == 10


def test_sous_titres_suivent_les_coupes():
    m = video.valider({"plans": [{"media": A, "debut": 4, "fin": 8, "vitesse": 2}, {"media": F, "fin": 2}, {"media": A, "debut": 0, "fin": 4}, {"media": A, "debut": 0, "fin": 1.2}, {"media": A, "volume": 0}],
                       "soustitres": {"actif": True}}, MEDIAS)
    assert [(s["d"], s["f"], s["t"]) for s in video.paroles_montees(m, MEDIAS)] == [(0.5, 1.5, "La recette {du} pain"), (5, 7, "Bonjour à tous")]
    ass = video.textes_ass({**m, "titres": [{"texte": "Un\n{\\b1}titre", "debut": 0, "fin": 2, "position": "haut", "taille": "grand"}]}, MEDIAS)
    assert "La recette (du) pain" in ass and "Un\\N(/b1)titre" in ass and "0:00:00.50,0:00:01.50" in ass
    assert video.textes_ass({**m, "soustitres": {"actif": False, "position": "bas"}}, MEDIAS) is None


def test_longue_phrase_decoupee():
    t = "Voici une phrase assez longue pour remplir plusieurs sous-titres, avec beaucoup de mots qui se suivent sans jamais vraiment s'arrêter."
    r = video._decouper(t, 10, 20)
    assert " ".join(x["t"] for x in r) == t and len(r) == 2 and r[0]["d"] == 10 and r[-1]["f"] == 20 and r[0]["f"] == r[1]["d"]
    assert "".join(x["t"] for x in video._decouper("字" * 100, 0, 9)) == "字" * 100


def test_reponse_du_modele():
    ok = {"montage": {"plans": [{"media": A, "debut": 2, "fin": 4}, {"media": "../../x"}], "format": "portrait"}, "reponse": "Fait."}
    m, r = video.comprendre("Voici :\n```json\n" + json.dumps(ok) + "\n```", MEDIAS)
    assert r == "Fait." and m["format"] == "portrait" and [p["media"] for p in m["plans"]] == [A]
    for mauvais in ("", "désolé", "{}", '{"montage": []}', '{"montage": {"plans": 3}}'):
        with pytest.raises(video.VideoError):
            video.comprendre(mauvais, MEDIAS)
    p = {"medias": MEDIAS, "montage": video.valider({}, MEDIAS)}
    assert "La recette" in video.message(p, "coupe") and "a.mp4" in video.message(p, "coupe")


def test_messages_connus():
    import re
    from pathlib import Path
    for f in ("video.py", "video_web.py"):
        for m in re.findall(r'(?:VideoError|LookupError)\("([^"]+)"\)|HTTPException\(\d+, "([^"]+)"\)', (Path(video.__file__).parent / f).read_text(encoding="utf-8")):
            assert errors.classify(m[0] or m[1])[0], m


# ── avec ffmpeg ──
def _ff(*a):
    subprocess.run([video._outil("ffmpeg"), "-v", "error", "-y", *map(str, a)], check=True, stdin=subprocess.DEVNULL)


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    d = tmp_path_factory.mktemp("src")
    enc = video.capacites()["video"][0]
    # 6 s : bip (0-2), silence (2-4), bip (4-6)
    _ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=6", "-f", "lavfi", "-i", "aevalsrc='0.4*sin(2*PI*440*t)*(lt(t,2)+gt(t,4))':d=6", "-c:v", enc, "-pix_fmt", "yuv420p", "-shortest", d / "bips.mp4")
    _ff("-f", "lavfi", "-i", "color=red:s=180x320:r=30:d=3", "-c:v", "mpeg4", d / "muet.avi")
    _ff("-f", "lavfi", "-i", "sine=f=220:d=3", d / "musique.wav")
    return d


@pytest.fixture()
def chez(monkeypatch, tmp_path):
    monkeypatch.setattr(video, "racine", lambda: tmp_path / "videos")
    video.TRAVAUX.clear()
    return tmp_path


def _importer(p, f, tmp):
    import shutil
    c = tmp / f.name
    shutil.copy(f, c)
    t = video.lancer("import", p, lambda t: video.ajouter(p, c, f.name, t))
    return _fini(t)


def _fini(t, s=90):
    t0 = time.time()
    while t["etat"] == "encours" and time.time() - t0 < s:
        time.sleep(0.05)
    return t


def _couleur(f, a, x=0.5, y=0.5):
    r = subprocess.run([video._outil("ffmpeg"), "-v", "error", "-ss", str(a), "-i", str(f), "-frames:v", "1", "-vf", f"crop=2:2:iw*{x}:ih*{y},scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True)
    return tuple(r.stdout[:3])


@sans_ffmpeg
def test_montage_complet(chez, sources):
    import io

    from PIL import Image
    p = video.creer("Essai", "ana")
    with pytest.raises(LookupError):
        video.trouver(p["id"], "bob")
    for f in ("bips.mp4", "muet.avi", "musique.wav"):
        t = _importer(p, sources / f, chez)
        assert t["etat"] == "fini", t["erreur"]
    b = io.BytesIO(); Image.new("RGB", (300, 300), (0, 0, 255)).save(b, "PNG")
    video.ajouter_image(p, b.getvalue(), "bleu.png")
    p = video.trouver(p["id"], "ana")
    md = {m["nom"]: (k, m) for k, m in p["medias"].items()}
    assert md["bips.mp4"][1]["duree"] == pytest.approx(6, abs=0.1) and "apercu" not in md["bips.mp4"][1] and md["muet.avi"][1]["apercu"]   # avi : illisible par un navigateur
    assert p["montage"]["musique"]["media"] == md["musique.wav"][0] and [x["media"] for x in p["montage"]["plans"]] == [md[n][0] for n in ("bips.mp4", "muet.avi", "bleu.png")]
    assert (video.racine() / p["id"] / "medias" / f"{md['bips.mp4'][0]}.bande.jpg").exists()
    # silences retirés
    m = video.sans_silences(p, p["montage"]["plans"][0]["id"])
    assert [(round(x["debut"], 1), round(x["fin"], 1)) for x in m["plans"][:2]] == [(0.0, 2.1), (3.9, 6.0)]
    # export : enchaînement, vitesse, photo entière sur fond noir, titre et musique
    m["plans"] = [m["plans"][0], {**m["plans"][2], "transition": "fondu", "vitesse": 1.5}, {**m["plans"][3], "fin": 2, "cadrage": "entier"}]
    if video.capacites()["texte"]:
        m["titres"] = [{"texte": "Été à 日本", "debut": 0, "fin": 2, "position": "centre", "taille": "grand"}]
    video.changer(p["id"], "ana", lambda q: q.update(montage=video.valider(m, q["medias"])))
    p = video.trouver(p["id"], "ana")
    t = _fini(video.lancer("export", p, lambda t: video.exporter(p, t, 720)))
    assert t["etat"] == "fini", t["erreur"]
    f = video.racine() / p["id"] / t["resultat"]
    s = video.sonder(f)
    assert (s["w"], s["h"], s["son"]) == (1280, 720, True) and s["duree"] == pytest.approx(p["montage"]["duree"], abs=0.12) and p["montage"]["duree"] == pytest.approx(2.12 + 2 - 0.5 + 2, abs=0.05)
    r, g, bl = _couleur(f, 2.8)
    assert r > 180 and g < 70 and bl < 70                    # le plan rouge
    assert _couleur(f, 4.8)[2] > 180 and max(_couleur(f, 4.8, x=0.05)) < 40   # la photo bleue, entière, bords noirs
    assert not list((video.racine() / p["id"]).glob("rendu-*"))


@sans_ffmpeg
def test_beaucoup_de_plans_et_arret(chez, sources, monkeypatch):
    monkeypatch.setattr(video, "LOT", 4)
    p = video.creer("Lots", None)
    assert _importer(p, sources / "bips.mp4", chez)["etat"] == "fini"
    mid = next(iter(video.trouver(p["id"], None)["medias"]))
    p = video.changer(p["id"], None, lambda q: q.update(montage=video.valider({"plans": [{"media": mid, "debut": i % 4, "fin": i % 4 + 1.2, "transition": "fondu" if i in (4, 6) else "aucune"} for i in range(10)]}, q["medias"])))
    t = _fini(video.lancer("export", p, lambda t: video.exporter(p, t, 720)))
    assert t["etat"] == "fini" and t["fait"] >= 60, t["erreur"]
    assert video.sonder(video.racine() / p["id"] / t["resultat"])["duree"] == pytest.approx(11, abs=0.2) == p["montage"]["duree"]
    t = video.lancer("export", p, lambda t: video.exporter(p, t)); time.sleep(0.4); t["arret"] = True; t0 = time.time()
    assert _fini(t)["etat"] == "annule" and time.time() - t0 < 5
    assert next((video.racine() / p["id"]).glob("export.*")).exists()     # l'export précédent reste


@sans_ffmpeg
def test_fichiers_refuses(chez):
    """Une liste de lecture déguisée ne fait lire aucun autre fichier de la machine."""
    p = video.creer("x", None)
    secret = chez / "secret.wav"
    _ff("-f", "lavfi", "-i", "sine=d=1", secret)
    for nom, contenu in {"faux.mp4": "bonjour", "liste.mp4": f"#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\n{secret}\n#EXT-X-ENDLIST\n", "concat.mp4": f"ffconcat version 1.0\nfile '{secret}'\n"}.items():
        f = chez / nom
        f.write_text(contenu, encoding="utf-8")
        t = _fini(video.lancer("import", p, lambda t, f=f: video.ajouter(p, f, f.name, t)))
        assert t["etat"] == "erreur" and errors.classify(t["erreur"])[0] == "video.unreadable"
    assert video.trouver(p["id"], None)["medias"] == {}


@sans_ffmpeg
def test_transcription_par_passages(chez, sources, monkeypatch):
    from seydam.kits import voice
    recu = []
    monkeypatch.setattr(voice, "transcribe_turn", lambda wav, langue, **k: recu.append(len(wav)) or {"text": f"phrase {len(recu)}"})
    p = video.creer("Paroles", None)
    _importer(p, sources / "bips.mp4", chez)
    p = video.trouver(p["id"], None)
    r = video.transcrire(p, next(iter(p["medias"])), "fr", {"arret": False})
    assert [x["t"] for x in r] == ["phrase 1", "phrase 2"] and r[0]["f"] == pytest.approx(2.1, abs=0.1) and r[1]["d"] == pytest.approx(3.9, abs=0.1)
    assert 60000 < recu[0] < 75000    # 2 s à 16 kHz


@sans_ffmpeg
def test_routes(chez, sources, monkeypatch):
    from fastapi.testclient import TestClient

    from seydam import config, images_web, providers, server
    home = chez / "home"; home.mkdir()
    monkeypatch.setattr(config.P, "home", home)
    if hasattr(config, "CONFIG"):
        monkeypatch.setattr(config, "CONFIG", home / "config.json")
    c = TestClient(server.app, client=("127.0.0.1", 5000), base_url="http://localhost")
    assert c.get("/api/video/etat").json()["installe"]
    pid = c.post("/api/video", json={"nom": "Vacances"}).json()["id"]
    t = c.post(f"/api/video/{pid}/medias", files={"file": ("bips.mp4", (sources / "bips.mp4").read_bytes())}).json()["travail"]
    _fini(video.TRAVAUX[t["id"]])
    p = c.get(f"/api/video/{pid}").json()
    mid = next(iter(p["medias"])); plan = p["montage"]["plans"][0]
    r = c.get(f"/api/video/{pid}/medias/{mid}/lire", headers={"Range": "bytes=0-9"})
    assert r.status_code == 206 and len(r.content) == 10 and c.get(f"/api/video/{pid}/medias/{mid}/bande.jpg").status_code == 200
    assert c.get(f"/api/video/{pid}/medias/{mid}/projet.json").status_code == 404 and c.get("/api/video/..%2f..").status_code in (400, 404)
    assert len(c.post(f"/api/video/{pid}/silences/{plan['id']}").json()["montage"]["plans"]) == 2
    # demande au modèle
    monkeypatch.setattr(images_web, "_modele", lambda mid=None: None)
    assert c.post(f"/api/video/{pid}/demander", json={"demande": "coupe"}).status_code == 400

    async def faux(rt, p, demande):
        return video.comprendre(json.dumps({"montage": {"plans": [{"media": mid, "debut": 1, "fin": 2}]}, "reponse": "Raccourci."}), p["medias"])
    monkeypatch.setattr(images_web, "_modele", lambda mid=None: {"id": "m", "remote": True}); monkeypatch.setattr(video, "demander", faux)
    r = c.post(f"/api/video/{pid}/demander", json={"demande": "une seconde"}).json()
    assert r["reponse"] == "Raccourci." and r["projet"]["montage"]["duree"] == 1
    # création d'une vidéo : posée à la fin du montage
    from seydam import images
    monkeypatch.setattr(images, "installee", lambda *_: False)
    assert c.post(f"/api/video/{pid}/creer", json={"prompt": "une mer"}).status_code == 400
    monkeypatch.setattr(images, "installee", lambda *_: True)
    vu = {}
    webm = video._fichier(video.trouver(pid, None), mid).read_bytes()
    monkeypatch.setattr(images, "generer_video", lambda *a, **k: (vu.update(a=a), a[5]("sampling", 3, 3), a[5]("tiling", 1, 2), webm)[-1])

    async def precise(rt, d, r, consigne=None):
        return "a calm sea"
    monkeypatch.setattr(images, "preciser", precise)
    assert c.post(f"/api/video/{pid}/creer", json={"prompt": " "}).status_code == 400
    assert c.post(f"/api/video/{pid}/creer", json={"prompt": "une mer", "image": "0" * 12}).status_code == 404
    t = c.post(f"/api/video/{pid}/creer", json={"prompt": "une mer", "secondes": 2}).json(); _fini(video.TRAVAUX[t["id"]])
    p2 = c.get(f"/api/video/{pid}").json()
    assert vu["a"][0] == "a calm sea" and vu["a"][2] == 2 and len(p2["montage"]["plans"]) == 2 and p2["medias"][p2["montage"]["plans"][-1]["media"]]["nom"] == "une mer"
    c.delete(f"/api/video/{pid}/medias/{p2['montage']['plans'][-1]['media']}")
    t = c.post(f"/api/video/{pid}/exporter", json={"hauteur": 720}).json(); _fini(video.TRAVAUX[t["id"]])
    r = c.get(f"/api/video/{pid}/export")
    assert r.status_code == 200 and "Vacances" in r.headers["content-disposition"]
    assert c.get(f"/api/video/{pid}/soustitres.srt").status_code == 200
    assert c.get("/api/video").json()["montages"][0]["duree"] == 1
    assert c.delete(f"/api/video/{pid}").json()["ok"] and c.get(f"/api/video/{pid}").status_code == 404
    assert providers and asyncio
