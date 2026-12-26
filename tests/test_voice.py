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
    assert c.post("/api/voice/speak", json={"text": "こんにちは", "lang": "ja"}).status_code == 404  # repli navigateur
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


# ── Conversation fluide (voix2) ──────────────────────────────────────────────
from seydam.kits import voice as whisper  # noqa: E402


def test_modele_de_conversation_rapide_distinct_de_la_dictee():
    assert whisper.conv_model({"cpu": {"physicalCores": 24}}) == "ggml-small-q8_0.bin"
    assert whisper.conv_model({"cpu": {"physicalCores": 6}}) == "ggml-base-q8_0.bin"
    assert whisper.pick_model({"cpu": {"physicalCores": 24}}) == "ggml-large-v3-turbo-q5_0.bin"  # la dictée garde le modèle précis
    assert whisper.CONV_PORT != whisper.PORT
    # contexte audio réduit à la durée du morceau (1500 = 30 s) : c'est ce qui rend un morceau d'1 s quasi instantané
    assert whisper.audio_ctx(b"\0" * (44 + 32000)) == 114
    assert whisper.audio_ctx(b"\0" * (44 + 32000 * 60)) == 1500


class _Srv:
    def __init__(self):
        self.JOBS, self.started = {}, []
        self.RT = type("RT", (), {"info": {"status": "ready", "model": {"name": "M"}}})()

    def job(self, kind, label, fn):
        j = {"id": kind + "1", "kind": kind, "label": label, "status": "running", "started": time.time()}
        self.JOBS[j["id"]] = j; self.started.append(kind)
        return j


def test_premiere_ouverture_installe_reconnaissance_rapide_et_voix(home, monkeypatch):
    from seydam import voice_web
    monkeypatch.delenv("SEYDAM_TTS_FAKE", raising=False)
    monkeypatch.setattr(config.P, "state", home / "state.json")
    st = config.load(); st["voice"].update(installed=True, model="x.bin", server="w.exe"); st["hardware"] = {"cpu": {"physicalCores": 24}}
    config.save(st)
    srv = _Srv()
    monkeypatch.setattr(voice_web, "_srv", lambda: srv)
    monkeypatch.setattr(voice_web, "_warm", lambda langs: None)
    monkeypatch.setattr(voice_web, "_watch", lambda: None)
    monkeypatch.setitem(voice_web.SESSION, "open", False)
    r = _client().post("/api/voice/session", json={"open": True, "uiLang": "de"}).json()
    assert sorted(r["installing"]) == ["tts", "voiceconv"] and sorted(srv.started) == ["tts", "voiceconv"]
    assert "Deutsch" not in r["jobs"][0]["label"] and any("allemand" in j["label"] for j in r["jobs"])  # voix de la langue de l'interface
    # session déjà ouverte : pas de nouveau téléchargement
    _client().post("/api/voice/session", json={"open": True, "uiLang": "de"})
    assert len(srv.started) == 2
    monkeypatch.setattr(whisper, "stop_conv", lambda: srv.started.append("stop"))
    _client().post("/api/voice/session", json={"open": False})
    assert srv.started[-1] == "stop" and not voice_web.session_open()  # le whisper de conversation s'arrête avec la session


def test_morceaux_sans_rejet_et_reponse_anticipee_retiree(home, monkeypatch):
    from seydam import store, voice_web
    monkeypatch.setattr(config.P, "conversations", home / "conversations")
    calls = []
    monkeypatch.setattr(vad, "analyse", lambda wav: calls.append("vad") or {"ok": False, "speech": 0, "trimmed": wav})
    monkeypatch.setattr(whisper, "transcribe_turn", lambda wav, lang, prompt=None, conv=True, final=False, speech=None: {"text": "bonjour", "lang": "fr", "ms": 80})
    c = _client()
    assert c.post("/api/voice/turn?lang=auto&chunk=1", content=b"RIFF").json()["text"] == "bonjour" and not calls
    assert c.post("/api/voice/turn?lang=auto", content=b"RIFF").json()["skipped"] and calls == ["vad"]
    conv = store.new("t")
    conv["messages"] += [{"role": "user", "content": "Avant"}, {"role": "assistant", "content": "ok"},
                         {"role": "user", "content": "Quel temps fait"}, {"role": "assistant", "content": "Il fait"}]
    store.save(conv)
    r = c.post("/api/voice/retract", json={"conversationId": conv["id"], "text": "Quel temps fait"}).json()
    assert r["messages"] == 2 and [m["content"] for m in store.get(conv["id"])["messages"]] == ["Avant", "ok"]


# ── Fiabilité de la reconnaissance (voix3) ───────────────────────────────────
def test_filtre_anti_hallucination_et_repetitions():
    c = whisper.clean_transcript
    assert c({"segments": [{"text": " Sous-titres réalisés par la communauté d'Amara.org"}]})["text"] == ""
    assert c({"segments": [{"text": "Merci d'avoir regardé !"}]})["dropped"] == "hallucination"
    assert c({"segments": [{"text": " Thanks for watching!"}]})["text"] == ""
    assert c({"segments": [{"text": " ...", "avg_logprob": -0.3}]})["text"] == ""
    assert c({"segments": [{"text": " Bonjour", "no_speech_prob": 0.9, "avg_logprob": -1.2}]})["dropped"] == "silence"
    assert c({"segments": [{"text": " Oui d'accord. Oui d'accord."}]})["text"] == "Oui d'accord."
    assert c({"segments": [{"text": " Vas-y vas-y vas-y vas-y continue."}]})["text"] == "Vas-y continue."
    # une répétition naturelle reste
    assert c({"segments": [{"text": " Non non, ça va."}]})["text"] == "Non non, ça va."
    # un texte qui recopie l'invite (silence) est écarté
    assert c({"segments": [{"text": " On parle de Kubernetes."}]}, "fr", "Seydam, Kubernetes. On parle de Kubernetes.")["text"] == ""


def test_invite_avec_noms_propres_et_contexte():
    p = whisper.build_prompt("fr", ["On prépare la réunion avec Madame Nguyen.", "Quentin gère le cluster Kubernetes."])
    assert p.startswith("Seydam, Madame, Nguyen, Quentin, Kubernetes.") and "cluster Kubernetes" in p and len(p) <= 220
    assert "On," not in p  # les mots courants en début de phrase ne sont pas des noms


def test_contexte_audio_final_plus_large_que_les_morceaux():
    w = b"\0" * (44 + 32000 * 3)
    assert whisper.audio_ctx(w) == 214 and whisper.final_ctx(w) == 514
    assert whisper.final_ctx(b"\0" * (44 + 32000 * 8)) == 864 and whisper.final_ctx(b"\0" * (44 + 32000 * 40)) == 1500


def test_langue_verrouillee_et_changement_seulement_si_sur(home, monkeypatch):
    seen = {}
    monkeypatch.setattr(vad, "analyse", lambda wav: {"ok": True, "speech": 2.5, "trimmed": wav})
    def fake(wav, lang, prompt=None, conv=True, final=False, speech=None):
        seen.update(lang=lang, prompt=prompt, final=final); return {"text": "salut", "lang": lang, "ms": 50}
    monkeypatch.setattr(whisper, "transcribe_turn", fake)
    c = _client()
    c.post("/api/voice/turn?lang=fr&final=1&ctx=" + "Quentin gère Kubernetes.", content=b"RIFF")
    assert seen["lang"] == "fr" and seen["final"] and "Quentin" in seen["prompt"]
    long = b"\0" * (44 + 32000 * 3)
    monkeypatch.setattr(whisper, "detect_language", lambda wav, allowed: {"lang": "en", "p": 0.97, "ms": 300})
    assert c.post("/api/voice/detect?allowed=fr,en&lang=fr", content=long).json()["switch"] == "en"
    monkeypatch.setattr(whisper, "detect_language", lambda wav, allowed: {"lang": "en", "p": 0.7, "ms": 300})
    assert c.post("/api/voice/detect?allowed=fr,en&lang=fr", content=long).json()["switch"] is None   # pas assez sûr
    assert c.post("/api/voice/detect?allowed=fr,en&lang=fr", content=b"\0" * (44 + 32000)).json()["switch"] is None  # < 2 s
    assert c.post("/api/voice/detect?allowed=fr&lang=fr", content=long).json()["switch"] is None   # une seule langue déclarée


# ── Dictée en direct, fin de tour adaptative, latences (voix4) ──────────────
def test_dictee_garde_le_whisper_rapide_sans_installer_ni_verrouiller(home, monkeypatch):
    from seydam import voice_web
    srv, warmed = _Srv(), []
    monkeypatch.setattr(voice_web, "_srv", lambda: srv)
    monkeypatch.setattr(voice_web, "_warm_asr", lambda: warmed.append(1))
    monkeypatch.setattr(voice_web, "_watch", lambda: None)
    monkeypatch.setitem(voice_web.SESSION, "open", False)
    monkeypatch.setitem(voice_web.SESSION, "dictBeat", 0.0)
    monkeypatch.setitem(voice_web.SESSION, "watch", False)
    r = _client().post("/api/voice/session", json={"open": True, "dictation": True}).json()
    assert r["dictation"] and not srv.started            # aucune voix ni modèle téléchargé pour une dictée
    assert voice_web.asr_wanted() and not voice_web.session_open()   # whisper gardé, mais le routeur reste libre
    _client().post("/api/voice/session", json={"open": True, "dictation": True})
    assert len(warmed) == 1                               # préchauffé une seule fois
    stops = []
    monkeypatch.setattr(whisper, "stop_conv", lambda: stops.append(1))
    _client().post("/api/voice/session", json={"open": False})
    assert not stops                                      # fin de conversation : la dictée récente garde whisper


def test_journal_des_latences(home, monkeypatch):
    from seydam import voice_web
    monkeypatch.setattr(config.P, "logs", home / "logs")
    c = _client()
    for i in range(3):
        c.post("/api/voice/latency", json={"kind": "conv", "tr": 500 + i * 100, "reply": 700, "sound": 900 + i * 100, "endSil": 500,
                                           "text": "secret", "extra": {"x": 1}})
    c.post("/api/voice/latency", json={"kind": "dict", "text": 420, "asr": 300, "final": True, "reason": "silence"})
    c.post("/api/voice/latency", json={"kind": "???", "tr": -5, "sound": "abc"})
    s = c.get("/api/voice/latency").json()
    assert s["median"]["conv"]["n"] == 4 and s["median"]["conv"]["tr"] == 600 and s["median"]["conv"]["sound"] == 1000
    assert s["median"]["dict"] == {"n": 1, "text": 420, "asr": 300}
    first = s["last"][0]
    assert "extra" not in first and "text" not in first     # texte libre écarté : jamais ce que l'utilisateur a dit
    assert "tr" not in s["last"][-1] and "sound" not in s["last"][-1]   # valeurs invalides écartées
    monkeypatch.setattr(voice_web, "LAT_KEEP", 5)
    for i in range(8):
        voice_web.lat_add({"kind": "conv", "tr": i})
    assert len((home / "logs" / "voice-latency.jsonl").read_text(encoding="utf-8").splitlines()) == 5


def test_contexte_whisper_enrichi_des_derniers_echanges(home, monkeypatch):
    seen = {}
    monkeypatch.setattr(vad, "analyse", lambda wav: {"ok": True, "speech": 2.0, "trimmed": wav})
    monkeypatch.setattr(whisper, "transcribe_turn", lambda wav, lang, prompt=None, conv=True, final=False, speech=None:
                        seen.update(prompt=prompt, speech=speech) or {"text": "ok", "lang": lang, "ms": 10})
    ctx = "Bonjour Quentin. " + "x " * 250 + "On parle du cluster Kubernetes."
    _client().post("/api/voice/turn", params={"lang": "fr", "final": "1", "ctx": ctx}, content=b"RIFF")
    assert "Quentin" in seen["prompt"] and "Kubernetes" in seen["prompt"] and len(seen["prompt"]) <= 220
    assert seen["speech"] == 2.0   # la durée de voix (Silero) accompagne la transcription finale
    # morceau en direct : noms propres et début de la phrase, mais pas la fin des échanges (whisper la recopiait)
    _client().post("/api/voice/turn", params={"lang": "fr", "chunk": "1", "ctx": "Quentin a dit : on reprend demain.", "prev": "Alors je"},
                   content=b"RIFF")
    assert "Quentin" in seen["prompt"] and "Alors je" in seen["prompt"] and "reprend demain" not in seen["prompt"]


def test_phrase_redite_gardee_si_vraie_voix():
    c, prompt = whisper.clean_transcript, "Seydam. D'accord, et ensuite ? Il fait beau à Paris."
    seg = {"segments": [{"text": " D'accord, et ensuite ?"}]}
    assert c(seg, "fr", prompt)["dropped"] == "invite"          # sans mesure de voix : recopie de l'invite écartée
    assert c(seg, "fr", prompt, speech=0.2)["text"] == ""       # trop peu de voix : écartée aussi
    assert c(seg, "fr", prompt, speech=1.4)["text"] == "D'accord, et ensuite ?"   # vraie voix : l'utilisateur l'a redite


def test_whisper_lance_par_une_autre_requete_est_attendu(monkeypatch):
    class P:
        def poll(self):
            return None
    p, waits = P(), []
    monkeypatch.setattr(whisper, "_conv", p)
    monkeypatch.setattr(whisper, "_wait_ready", lambda proc, port: waits.append(port) or True)
    assert whisper._launch(True) and waits == [whisper.CONV_PORT]   # pas encore prêt : on attend au lieu d'échouer
    p.seydam_ready = True
    assert whisper._launch(True) and len(waits) == 1                # prêt : réponse immédiate


def test_consigne_vocale_premiere_phrase_courte():
    custom, _ = voicechat.adapt("", {"voice": True, "voiceLang": "fr"})
    assert "première phrase courte" in custom and "cinquantaine de mots" in custom


NODE_TESTS = r"""
const V = require(process.argv[2]);
const eq = (a, b, m) => { if (JSON.stringify(a) !== JSON.stringify(b)) { console.error('ÉCHEC', m, JSON.stringify(a), '!=', JSON.stringify(b)); process.exit(1); } };
// phrases inachevées : conjonction, hésitation, virgule ; phrases conclues
for (const t of ["D'accord, et", 'Je voudrais euh', 'I was thinking that', 'Ich glaube, dass', 'Alors,', 'Attends...', 'euh'])
  eq(V.seemsUnfinished(t), true, t);
for (const t of ['Merci beaucoup.', 'Quelle heure est-il', "C'est quoi ?", 'Bonjour', 'Oui merci', 'What time is it?', ''])
  eq(V.seemsUnfinished(t), false, t);
// fin de tour adaptative : 0,5 s après une phrase brève, 0,8 s après une longue, 1,3 s si inachevée
eq(V.endSilence(0.8, 'Bonjour.'), 0.9, 'court');
eq(V.endSilence(6, 'Une longue phrase bien finie.'), 1.8, 'long');
eq(Math.round(V.endSilence(3.6, 'Moyenne.') * 100) / 100, 1.35, 'moyen');
eq(V.endSilence(0.8, 'Je pense que'), 4, 'inachevé');
eq(V.endSilence(0.8, 'Je pense que', null, 'fr', 'long'), 8, 'patience longue');
eq(V.endSilence(6, 'Une phrase finie.', null, 'fr', 'court') < 1.2, true, 'patience courte');
eq(V.dictEndSilence(1.2, 'Bonjour.'), 1.2, 'dictée');
eq(Math.round(V.dictEndSilence(1.2, 'et donc euh') * 10) / 10, 1.8, 'dictée inachevée');
eq(V.dictEndSilence(99, ''), 20, 'borne haute');
eq(V.dictEndSilence(undefined, 'Bonjour.'), 6, 'dictée : le temps de réfléchir');
eq(V.dictEndSilence(0, ''), 6, 'défaut');
// zone de saisie pendant la dictée
eq(V.joinDictation('Salut', 'ça va', 'et toi'), 'Salut ça va et toi', 'join');
eq(V.joinDictation('Salut ', 'ça va', ''), 'Salut ça va', 'join espace');
eq(V.joinDictation('', '', ''), '', 'vide');
eq(V.joinDictation('Texte', '', ''), 'Texte', 'rien dit');
// contexte whisper
eq(V.asrContext([{ text: 'a b' }, 'c'], 600), 'a b c', 'ctx');
eq(V.asrContext(['mot '.repeat(200)], 50).length <= 50, true, 'ctx borné');
// langues parlées par défaut
eq(V.defaultSpoken('en', ['en-US', 'fr-FR'], { en: 1, fr: 1 }), ['en', 'fr'], 'langues');
eq(V.defaultSpoken('fr', ['de-DE', 'zz'], { fr: 1, en: 1, de: 1 }), ['fr', 'en', 'de'], 'langues connues');
eq(V.seemsUnfinished("Qu'est-ce qu'il y a", 'fr'), false, 'a en français');
eq(V.seemsUnfinished('Io e', 'it'), true, 'e en italien');
eq(V.seemsUnfinished('Je voudrais savoir euh', 'fr'), true, 'euh');
eq(V.endSilence(0.8, 'Il y a', null, 'fr'), 0.9, 'langue connue');
eq(V.median([3, 1, 2]), 2, 'médiane'); eq(V.median([]), null, 'médiane vide');
console.log('ok');
"""


def test_logique_voix_js_sous_node(tmp_path):
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js absent")
    lib = Path(__file__).resolve().parents[1] / "seydam" / "ui" / "voicelogic.js"
    script = tmp_path / "t.js"
    script.write_text(NODE_TESTS, encoding="utf-8")
    r = subprocess.run([node, str(script), str(lib)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr + r.stdout


# ── Changement automatique de langue (hystérésis) ────────────────────────────
def test_decision_de_changement_de_langue():
    from seydam.voice_web import decide_switch as d
    assert d("fr", "en", 0.9, 2.5) == "en"        # phrase longue, nettement anglaise
    assert d("fr", "en", 0.8, 2.5) is None        # pas assez sûr
    assert d("fr", "en", 0.97, 1.3) == "en"       # phrase courte : il faut être presque certain
    assert d("fr", "en", 0.9, 1.3) is None
    assert d("fr", "en", 0.99, 0.5) is None       # « thanks », « OK » : un mot isolé ne fait jamais basculer
    assert d("fr", "en", 0.99, 0.8) == "en" and d("fr", "en", 0.96, 0.8) is None   # « Can you help me? » (0,8 s, p 0,99)
    assert d("fr", "en", 0.75, 0.8, first=True) == "en"   # premier tour : la détection l'emporte sur la langue de l'interface
    assert d("fr", "en", 0.75, 0.8) is None
    assert d("fr", "fr", 0.99, 3) is None and d("fr", None, 0, 3) is None


def test_finale_change_de_langue_seulement_si_sure(home, monkeypatch):
    seen = []
    speech = {"v": 2.4}
    monkeypatch.setattr(vad, "analyse", lambda wav: {"ok": True, "speech": speech["v"], "trimmed": wav})
    monkeypatch.setattr(whisper, "transcribe_turn", lambda wav, lang, prompt=None, conv=True, final=False, speech=None:
                        seen.append((lang, prompt)) or {"text": "hello", "lang": lang, "ms": 10})
    det = {"lang": "en", "p": 0.96, "ms": 40}
    monkeypatch.setattr(whisper, "detect_language", lambda wav, allowed: dict(det))
    c = _client()
    r = c.post("/api/voice/turn", params={"lang": "fr", "final": "1", "allowed": "fr,en", "ctx": "Quentin parle du projet."},
               content=b"RIFF").json()
    assert r["switch"] == "en" and seen[-1][0] == "en" and "parle du projet" not in seen[-1][1]  # contexte français écarté
    det.update(lang="fr", p=0.99)   # phrase française avec un mot anglais : whisper reconnaît le français
    r = c.post("/api/voice/turn", params={"lang": "fr", "final": "1", "allowed": "fr,en"}, content=b"RIFF").json()
    assert r["switch"] is None and seen[-1][0] == "fr"
    det.update(lang="en", p=0.99); speech["v"] = 0.5   # mot isolé : pas de détection du tout
    calls = []
    monkeypatch.setattr(whisper, "detect_language", lambda wav, allowed: calls.append(1) or dict(det))
    r = c.post("/api/voice/turn", params={"lang": "fr", "final": "1", "allowed": "fr,en"}, content=b"RIFF").json()
    assert r["switch"] is None and not calls and seen[-1][0] == "fr"
    speech["v"] = 2.4   # morceaux en direct et langue unique : jamais de détection
    c.post("/api/voice/turn", params={"lang": "fr", "chunk": "1", "allowed": "fr,en"}, content=b"RIFF")
    c.post("/api/voice/turn", params={"lang": "fr", "final": "1", "allowed": "fr"}, content=b"RIFF")
    assert not calls
    def boom(wav, allowed):
        raise RuntimeError("whisper indisponible")
    monkeypatch.setattr(whisper, "detect_language", boom)   # détection en panne : la transcription continue
    r = c.post("/api/voice/turn", params={"lang": "fr", "final": "1", "allowed": "fr,en"}, content=b"RIFF").json()
    assert r["text"] == "hello" and r["switch"] is None and seen[-1][0] == "fr"


# ── Langue automatique (voix5) : jamais de traduction involontaire ───────────
def test_langue_de_transcription_automatique():
    from seydam.voice_web import asr_lang, reply_lang
    assert asr_lang("fr", {"fr": 0.02, "en": 0.98}, 2.5) == "en"    # on parle anglais dans une conversation française
    assert asr_lang("fr", {"fr": 0.22, "en": 0.78}, 3.2) == "en"    # accent français : jamais forcé en français
    assert asr_lang("en", {"fr": 0.86, "en": 0.14}, 2.8) == "fr"    # retour au français, même peu sûr
    assert asr_lang("fr", {"fr": 0.004, "en": 0.996}, 0.48) == "en"  # « Yes. » net dans une conversation française
    assert asr_lang("fr", {"fr": 0.25, "en": 0.75}, 0.35) == "fr"   # « Oui. » mal reconnu : la conversation l'emporte
    assert asr_lang("en", {"fr": 0.51, "en": 0.49}, 0.93) == "fr"   # « Et à Marseille demain ? » bruité : pas d'avantage
    assert asr_lang("fr", {"fr": 0.15, "en": 0.85}, 0.42) == "fr"
    assert asr_lang("fr", {}, 2.0) == "fr"                           # détection en panne
    assert reply_lang("fr", "en", 2.0) == "en" and reply_lang("fr", "en", 0.45) == "fr"   # « Thanks. » seul : on reste
    assert reply_lang("en", "en", 0.3) == "en"


def test_finale_automatique_transcrit_dans_la_langue_parlee(home, monkeypatch):
    seen, calls = [], []
    speech = {"v": 2.4}
    monkeypatch.setattr(vad, "analyse", lambda wav: {"ok": True, "speech": speech["v"], "trimmed": wav})
    monkeypatch.setattr(whisper, "transcribe_turn", lambda wav, lang, prompt=None, conv=True, final=False, speech=None:
                        seen.append((lang, prompt)) or {"text": "hello there", "lang": lang, "ms": 10})
    det = {"lang": "en", "p": 0.6, "probs": {"fr": 0.2, "en": 0.8}, "ms": 40}
    monkeypatch.setattr(whisper, "detect_language", lambda wav, allowed: calls.append(1) or dict(det))
    monkeypatch.setattr(whisper, "tour_precis", lambda *a: (_ for _ in ()).throw(RuntimeError("pas de grand modèle")))
    c = _client()
    q = {"lang": "fr", "final": "1", "allowed": "fr,en", "auto": "1", "ctx": "Quentin parle du projet."}
    r = c.post("/api/voice/turn", params=q, content=b"RIFF").json()
    # détection peu sûre (0,6) : l'ancienne hystérésis gardait le français et whisper traduisait ; ici, anglais
    assert r["lang"] == "en" and r["replyLang"] == "en" and r["switch"] == "en" and seen[-1][0] == "en"
    assert "parle du projet" not in seen[-1][1] and "Quentin" in seen[-1][1]   # contexte français écarté, noms gardés
    r = c.post("/api/voice/turn", params={**q, "hint": "fr:0.97,en:0.03"}, content=b"RIFF").json()
    assert r["lang"] == "fr" and r["switch"] is None and len(calls) == 1   # détection anticipée nette : pas refaite
    assert "parle du projet" in seen[-1][1]
    r = c.post("/api/voice/turn", params={**q, "hint": "fr:0.6,en:0.4"}, content=b"RIFF").json()
    assert r["lang"] == "en" and len(calls) == 2   # anticipée peu nette : détection sur la phrase entière
    speech["v"] = 0.45   # « Thanks. » : transcrit en anglais (pas « Merci. »), mais la réponse reste en français
    det.update(probs={"fr": 0.01, "en": 0.99})
    r = c.post("/api/voice/turn", params=q, content=b"RIFF").json()
    assert r["lang"] == "en" and r["replyLang"] == "fr" and r["switch"] is None and seen[-1][0] == "en"
    def boom(wav, allowed):
        raise RuntimeError("whisper indisponible")
    monkeypatch.setattr(whisper, "detect_language", boom)   # détection en panne : la langue de la conversation
    speech["v"] = 2.4
    r = c.post("/api/voice/turn", params=q, content=b"RIFF").json()
    assert r["text"] == "hello there" and r["lang"] == "fr" and r["switch"] is None


def test_accent_le_grand_modele_tranche(home, monkeypatch):
    """« Hello Seydam, how are you? » avec un accent français : le petit modèle croyait entendre du français."""
    tours, avis = [], []
    petit = {"lang": "fr", "p": 0.2, "probs": {"fr": 0.97, "en": 0.03}, "ms": 40}
    grand = {"text": "Hello Seydam, how are you?", "ecrit": "en", "lu": "en", "probs": {"fr": 0.8, "en": 0.2}, "ms": 2400}
    monkeypatch.setattr(vad, "analyse", lambda wav: {"ok": True, "speech": 1.5, "trimmed": wav})
    monkeypatch.setattr(whisper, "transcribe_turn", lambda wav, lang, prompt=None, conv=True, final=False, speech=None:
                        tours.append((lang, conv)) or {"text": "hello", "lang": lang, "ms": 10, "logprob": -0.73})
    monkeypatch.setattr(whisper, "detect_language", lambda wav, allowed: avis.append(False) or dict(petit))
    monkeypatch.setattr(whisper, "tour_precis", lambda wav, allowed, prompt, speech: avis.append(True) or dict(grand))
    c = _client()
    q = {"lang": "fr", "final": "1", "allowed": "fr,en", "auto": "1"}
    r = c.post("/api/voice/turn", params=q, content=b"RIFF").json()
    assert r["switch"] == "en" and r["text"] == grand["text"] and avis == [False, True] and tours == [("fr", True)]
    # conversation déjà en anglais : gardée sans refaire l'avis, tant que l'autre langue n'est pas nette
    r = c.post("/api/voice/turn", params={**q, "lang": "en", "sur": "1", "hint": "fr:0.6,en:0.4"}, content=b"RIFF").json()
    assert r["lang"] == "en" and avis == [False, True, False, True]
    petit.update(p=0.5, probs={"fr": 0.6, "en": 0.4})
    r = c.post("/api/voice/turn", params={**q, "lang": "en", "sur": "1"}, content=b"RIFF").json()
    assert r["lang"] == "en" and avis[4:] == [False] and tours[-1] == ("en", False)
    # retour net au français : ni grand modèle ni attente
    petit.update(p=0.98, probs={"fr": 0.99, "en": 0.01})
    r = c.post("/api/voice/turn", params={**q, "lang": "en", "sur": "1"}, content=b"RIFF").json()
    assert r["lang"] == "fr" and avis[5:] == [False] and tours[-1] == ("fr", True)


def test_prononciation_britannique():
    from seydam.kits import g2p
    for a, b in (("hiː lˈɪvz nˈɪɹ ðə θˈiːəɾɚ", "hiː lˈɪvz nˈiə ðə θˈiːətə"), ("stˈɑːɹts", "stˈɑːts"), ("fˈɔːɹ", "fˈɔː"), ("təmˈɑːɹˌoʊ", "təmˈɒɹˌəʊ"),
                 ("dɹˈɑːpt", "dɹˈɒpt"), ("stɹˈɔːŋ", "stɹˈɒŋ"), ("vˈɛɹi", "vˈɛɹi"), ("hæv", "hav")):
        assert g2p.britannique(a) == b, a


def test_prononciation_par_langue(monkeypatch):
    from seydam.kits import g2p
    vus = []
    monkeypatch.setattr(g2p, "_moteur", lambda lang: lambda t, la: vus.append(la) or "ʧˈæt…")
    assert g2p.phonemes("chat", "en", "en") == "tʃˈat."
    assert g2p.phonemes("chat", "en", "en-us") == "tʃˈæt."
    assert g2p.phonemes("ciao", "it", "it") == "tʃˈæt." and vus == ["en", "en", "it"]
    monkeypatch.setattr(g2p, "_moteur", lambda lang: lambda t, la: t)
    assert g2p.phonemes("1 250 euros, 12 000 000, le 12 345 et 06 12 34 56 78", "fr") == "1250 euros, 12000000, le 12345 et 06 12 34 56 78"
    assert (g2p.DONNEES / "en.lex").stat().st_size == 2759326 and (g2p.DONNEES / "en.g2p").stat().st_size == 1780155


def test_ancienne_installation_completee(monkeypatch, tmp_path):
    """Installation d'avant (onnxruntime + ancien moteur GPL) : seul ce qui manque est installé, l'ancien est retiré."""
    import types
    from seydam.config import P
    monkeypatch.delenv("SEYDAM_TTS_FAKE", raising=False)
    monkeypatch.setattr(P, "home", tmp_path); monkeypatch.setattr(P, "state", tmp_path / "state.json")
    d = tmp_path / "py"
    monkeypatch.setattr(tts, "deps_dir", lambda: d); monkeypatch.setattr(tts, "download", lambda *a, **k: None)
    for x in ("onnxruntime", "espeakng_loader", "espeakng_loader-0.2.4.dist-info"):
        (d / x).mkdir(parents=True)
    assert not tts.deps_ok()
    cmds = []

    def pip(cmd, **k):
        cmds.append(cmd)
        for x in ("polyg2p", f"polyg2p-{tts.g2p.VERSION}.dist-info"):
            (d / x).mkdir()
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(tts.subprocess, "run", pip)
    tts.install(["fr"])
    assert tts.deps_ok() and [a for a in cmds[0] if "==" in a or ">=" in a] == [f"polyg2p=={tts.g2p.VERSION}"]
    assert not list(d.glob("espeakng*")) and (d / "onnxruntime").is_dir()
    tts.install(["fr"])
    assert len(cmds) == 1  # rien à réinstaller


def test_transcription_en_boucle():
    """Vu en dictée : le texte provisoire répétait la même suite de mots des dizaines de fois."""
    f = whisper._sans_boucle
    assert f("Au petit matin, " + "avec une vitrine chaude, au petit matin, " * 20 + "avec une") == "Au petit matin, avec une vitrine chaude"
    assert f("il faut le dire " * 3 + "à Awa") == "il faut le dire à Awa"
    for t in ("non, non, non, non", "un deux trois un deux trois", "Je veux du pain, je veux du lait, je veux du sel.", ""):
        assert f(t) == t
