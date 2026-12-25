"""Dictée en bambara : structure livrée, préparation du son, assemblage des mots, routes. Sans le modèle (456 Mo)."""
import gzip
import io
import re
import wave
from functools import lru_cache

import pytest
from fastapi.testclient import TestClient

from seydam import config, server, voice_web
from seydam.kits import bambara as bm, onnx_proc, tts, voice
from test_cours import lieu  # noqa: F401

np = pytest.importorskip("numpy")
VOC = ["<unk>", "<pad>", "▁a", "▁ka", "▁ɲi", "n"]


def wav(s=1.0, force=0.3, rate=16000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((np.sin(np.arange(int(rate * s)) / 5) * force * 32767).astype("<i2").tobytes())
    return b.getvalue()


@pytest.fixture
def modele(lieu, monkeypatch):
    vus = []

    class S:
        def __init__(self, chemin, fils=1):
            assert chemin.name == "bambara.onnx" and chemin.exists()

        def run(self, _s, feed):
            vus.append(feed["mel"].shape)
            lp = np.full((1, 9, 513), -9.0)
            for t, i in enumerate([512, 2, 2, 512, 3, 512, 4, 5, 512]):
                lp[0, t, i] = 0
            return [lp]
    bm.dossier().mkdir(parents=True, exist_ok=True)
    (bm.dossier() / bm.FICHIER).write_bytes(b"x")
    monkeypatch.setattr(tts, "deps_ok", lambda: True)
    monkeypatch.setattr(onnx_proc, "Session", S)
    monkeypatch.setattr(bm, "_donnees", lru_cache(1)(lambda: (np.ones((80, 257), np.float32), np.ones(512, np.float32), VOC)))
    return vus


def test_structure_livree():
    """Elle ne contient pas les poids : seulement leurs positions, toutes dans le fichier d'origine."""
    b = gzip.decompress(bm.STRUCTURE.read_bytes())
    assert bm.STRUCTURE.stat().st_size < 60_000 and set(re.findall(rb"[\w.-]+\.(?:nemo|bin)", b)) == {bm.FICHIER.encode()}


def test_texte(modele):
    r = bm.transcrire(wav())
    assert r["text"] == "a ka ɲin" and r["lang"] == "bm" and r["seconds"] == 1.0
    assert modele == [(1, 160, 80)]   # 1 s + 0,3 s de silence de chaque côté, une trame toutes les 10 ms


def test_longue_dictee_en_tranches(modele):
    assert bm.transcrire(wav(65))["text"] == "a ka ɲin a ka ɲin a ka ɲin" and len(modele) == 3 and max(m[1] for m in modele) <= 3060


def test_silence_et_son_illisible(modele):
    assert bm.transcrire(wav(force=0))["dropped"] == "silence" and bm.transcrire(wav(0.05))["text"] == "" and not modele
    for mauvais in (b"rien", wav(rate=8000)):
        with pytest.raises(RuntimeError):
            bm.transcrire(mauvais)


def test_voix_et_routes(modele, monkeypatch):
    def interdit(*a, **k):
        raise AssertionError("whisper ne connaît pas le bambara")
    for n in ("_launch", "detect_language"):
        monkeypatch.setattr(voice, n, interdit)
    monkeypatch.setattr(voice_web.vad, "analyse", lambda w: {"ok": True, "speech": 1.0, "trimmed": w})
    c = TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555), headers={"Origin": "http://localhost"})
    assert c.put("/api/settings", json={"voiceLang": "bm"}).status_code == 200
    assert voice.transcribe(wav()) == "a ka ɲin"
    for q in ("chunk=1", "final=1", "final=1&auto=1&allowed=fr,en"):
        r = c.post(f"/api/voice/turn?lang=bm&{q}", content=wav())
        assert r.status_code == 200 and r.json()["text"] == "a ka ɲin" and r.json()["lang"] == "bm"
    assert voice_web.status_extra()["bambara"] is True
    assert c.delete("/api/voice/bambara").json() == {"pret": False} and config.load()["voice"]["lang"] == "fr"
    assert c.post("/api/voice/turn?lang=bm&final=1", content=wav()).status_code == 503


def test_fichier_altere_refuse(lieu, monkeypatch):
    monkeypatch.setattr(bm, "download", lambda url, dest, *a: (dest.parent.mkdir(parents=True, exist_ok=True), dest.write_bytes(b"autre")))
    monkeypatch.setattr(tts, "deps_ok", lambda: True)
    with pytest.raises(RuntimeError, match="attendu"):
        bm.installer()
    assert not bm.pret()


def test_precharge_a_l_ouverture_du_micro(modele, monkeypatch):
    faits = []
    monkeypatch.setattr(bm, "precharger", lambda: faits.append("bm"))
    monkeypatch.setattr(voice, "preload", lambda: faits.append("whisper"))
    st = config.load(); st["voice"].update(installed=True, lang="bm"); config.save(st)
    voice_web._warm_asr()
    st["voice"]["lang"] = "fr"; config.save(st)
    voice_web._warm_asr()
    assert faits == ["bm", "whisper"]


def test_memoire_rendue_une_fois(modele, monkeypatch):
    n = []
    monkeypatch.setattr(onnx_proc, "oublier", lambda: n.append(1))
    bm.transcrire(wav())
    bm.liberer(); bm.liberer()
    assert n == [1]
