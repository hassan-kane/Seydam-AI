"""Mode vocal : découpage en phrases, choix de la voix par langue, synthèse (synthétiseur factice), règle « pas de changement
de modèle en conversation vocale », consignes du mode apprentissage et récapitulatif enregistré."""
import io
import time
import wave

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seydam import config, router
from seydam.kits import langlearn, tts, vad, voicechat


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(config.P, "home", tmp_path)
    monkeypatch.setattr(config.P, "models", tmp_path / "models")
    monkeypatch.setattr(config.P, "engine", tmp_path / "engine")
    return tmp_path


@pytest.fixture
def fake_tts(monkeypatch, home):
    monkeypatch.setenv("SEYDAM_TTS_FAKE", "1")
    tts.unload()
    yield
    tts.unload()


# ── Découpage et langues ─────────────────────────────────────────────────────
def test_decoupage_en_phrases_au_fil_du_flux():
    s, rest = tts.split_sentences("Bonjour ! Il fait 3.5 degrés. M. Dupont arrive")
    assert s == ["Bonjour !", "Il fait 3.5 degrés."] and rest.strip() == "M. Dupont arrive"
    s, rest = tts.split_sentences("Ligne une\nLigne deux… et la suite")
    assert s == ["Ligne une", "Ligne deux…"] and rest.strip() == "et la suite"
    assert tts.split_sentences("Pas encore fini")[0] == []
    assert tts.split_sentences("Ok. ")[0] == ["Ok."]


def test_langue_de_chaque_phrase():
    assert tts.detect_lang("Bonjour, comment vas-tu aujourd'hui ?") == "fr"
    assert tts.detect_lang("Hello, how are you doing today?") == "en"
    assert tts.detect_lang("Hola, ¿qué tal estás hoy?") == "es"
    assert tts.detect_lang("Ich bin sehr müde, und du?") == "de"
    assert tts.detect_lang("Ciao, come stai? Sono molto contento.") == "it"
    assert tts.detect_lang("Olá, você está bem? Eu também.") == "pt"
    assert tts.detect_lang("Ok") is None


def test_choix_de_la_voix_par_langue():
    inst = ["fr", "en", "de"]
    assert tts.voice_for("fr-FR", inst) == "fr"
    assert tts.voice_for("en_GB", inst) == "en"
    assert tts.voice_for("German", inst) == "de"
    assert tts.voice_for("es", inst) is None          # pas installée → repli voix du système
    assert tts.voice_for(None, inst) is None
    assert all(v["license"] for v in tts.VOICES.values()) and {"fr", "en", "es", "de", "it", "pt"} <= set(tts.VOICES)


def test_nettoyage_avant_lecture():
    t = tts.clean_for_speech("**Bonjour** [1] ! Voir [le site](http://x.y).\n- un point 😀\n<note>\nERREUR: a => b\n</note>")
    assert t == "Bonjour ! Voir le site. un point"


# ── Synthèse ─────────────────────────────────────────────────────────────────
def _client():
    from seydam import voice_web
    app = FastAPI()
    app.include_router(voice_web.router)
    return TestClient(app)


def test_endpoint_synthese_voix_de_la_langue(fake_tts):
    c = _client()
    r = c.post("/api/voice/speak", json={"text": "Hello, how are you today?"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert r.headers["x-lang"] == "en" and r.headers["x-voice"] == "fake-en"
    with wave.open(io.BytesIO(r.content)) as w:
        assert w.getnchannels() == 1 and w.getnframes() > 1000
    r = c.post("/api/voice/speak", json={"text": "Guten Tag", "lang": "de-DE", "speed": 1.2})
    assert r.headers["x-lang"] == "de"
    assert c.post("/api/voice/speak", json={"text": "  **  "}).status_code == 400
    assert c.post("/api/voice/speak", json={"text": "مرحبا بك صديقي العزيز", "lang": "ar"}).status_code == 404  # repli navigateur
    st = c.get("/api/voice/tts").json()
    assert st["ready"] and {"fr", "en"} <= set(st["installed"])


def test_synthese_sans_voix_installee(home, monkeypatch):
    monkeypatch.delenv("SEYDAM_TTS_FAKE", raising=False)
    r = _client().post("/api/voice/speak", json={"text": "Bonjour à toi."})
    assert r.status_code == 503
    assert vad.analyse(b"RIFF....")["ok"]  # sans Silero : tout passe à whisper, comme avant


def test_session_vocale(fake_tts, monkeypatch):
    from seydam import voice_web
    monkeypatch.setitem(voice_web.SESSION, "open", True)
    monkeypatch.setitem(voice_web.SESSION, "beat", time.time())
    assert voice_web.session_open()
    monkeypatch.setitem(voice_web.SESSION, "beat", time.time() - voice_web.TTL - 1)
    assert not voice_web.session_open()  # plus de signe de vie : session close


# ── Pas de changement de modèle en mode vocal ────────────────────────────────
MODELS = [{"id": "qwen3-8b", "catalog": True}, {"id": "qwen2.5-coder-7b", "catalog": True}, {"id": "gemma-3-12b", "catalog": True, "mmproj": "x"}]


def test_routeur_garde_le_modele_en_mode_vocal(monkeypatch):
    monkeypatch.setattr(router, "by_id", lambda i: {"qwen3-8b": {"roles": ["general", "reasoning"]}, "qwen2.5-coder-7b": {"roles": ["code"]},
                                                    "gemma-3-12b": {"roles": ["general", "vision"]}}.get(i))
    fast = {m["id"]: 1.0 for m in MODELS}
    # sans mode vocal, une question de code ou une image fait changer de modèle…
    assert router.choose("écris une fonction python", False, MODELS, "qwen3-8b", load_s=fast)[0] == "qwen2.5-coder-7b"
    assert router.choose("décris", True, MODELS, "qwen3-8b", load_s=fast)[0] == "gemma-3-12b"
    # …en conversation vocale, jamais : le modèle chargé répond
    assert router.choose("écris une fonction python", False, MODELS, "qwen3-8b", load_s=fast, voice=True) == (None, "")
    assert router.choose("décris", True, MODELS, "qwen3-8b", load_s=fast, voice=True) == (None, "")
    assert router.choose("prouve ce théorème", False, MODELS, "qwen3-8b", want="reasoning", voice=True) == (None, "")
    # pour la voix : le plus rapide parmi les modèles déjà chargés
    assert router.voice_pick(["qwen3-8b", "gemma-3-12b"], {"qwen3-8b": 60, "gemma-3-12b": 25}) == "qwen3-8b"
    assert router.voice_pick([]) is None


# ── Consignes et apprentissage ───────────────────────────────────────────────
def test_consignes_orales_suivent_la_langue():
    custom, st = voicechat.adapt("", {"voice": True, "voiceLang": "es", "thinking": True})
    assert "espagnol" in custom and "Aucun markdown" in custom and st["thinking"] is False
    custom, _ = voicechat.adapt("", {"voice": True, "voiceLang": "de", "voiceLangFixed": True})
    assert "Réponds toujours en allemand" in custom
    assert voicechat.adapt("x", {"voice": False}) == ("x", {"voice": False})


def test_prompt_du_mode_apprentissage():
    custom, st = voicechat.adapt("", {"voice": True, "learn": {"lang": "es", "level": "B1", "native": "fr",
                                                                  "review": {"words": ["la playa"], "errors": ["yo soy cansado → yo estoy cansado"]}}})
    assert "espagnol" in custom and "B1" in custom and "<note>" in custom and "ERREUR:" in custom and "MOT:" in custom
    assert "traduction" in custom.lower() and "la playa" in custom and "estoy cansado" in custom
    assert "Aucun markdown" in custom and st["thinking"] is False
    assert "A2" in voicechat.learn_prompt({"lang": "en", "level": "Z9"})  # niveau inconnu → A2


def test_notes_et_recapitulatif_enregistre(home):
    conv = [{"role": "user", "content": "Ayer yo voy a la playa."},
            {"role": "assistant", "content": "¡Ah, fuiste a la playa! ¿Con quién?\n<note>\nERREUR: yo voy a la playa => yo fui a la playa | passé : fui\n"
                                             "MOT: la playa = la plage\n</note>"},
            {"role": "user", "content": "Con mi hermano."},
            {"role": "assistant", "content": "¡Qué bien!\n<note>\nMOT: el hermano = le frère\nMOT: la playa = la plage\n</note>"}]
    assert voicechat.strip_notes(conv[1]["content"]) == "¡Ah, fuiste a la playa! ¿Con quién?"
    r = langlearn.recap(conv, "es", "A2", "c1", owner=None, started=time.time() - 120)
    assert r["turns"] == 2 and r["minutes"] >= 2
    assert r["errors"] == [{"said": "yo voy a la playa", "fix": "yo fui a la playa", "why": "passé : fui"}]
    assert [w["word"] for w in r["words"]] == ["la playa", "el hermano"]
    assert (home / "langlearn.json").exists()
    assert langlearn.sessions(None, "es")[0]["id"] == r["id"] and not langlearn.sessions("autre", "es")
    rv = langlearn.review(None, "es")
    assert rv["prompt"]["words"] == ["la playa", "el hermano"] and "yo fui a la playa" in rv["prompt"]["errors"][0]
    langlearn.delete(r["id"])
    assert not langlearn.sessions(None)


def test_endpoints_apprentissage(home):
    c = _client()
    assert c.post("/api/voice/learn/recap", json={"lang": "en", "level": "B2"}).json()["turns"] == 0  # séance vide : rien d'enregistré
    assert c.get("/api/voice/learn/sessions").json() == []
    assert c.get("/api/voice/learn/review?lang=en").json()["words"] == []
