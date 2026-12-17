"""Routes du mode vocal : voix neuronales (installation, synthèse), tours de parole, session vocale et apprentissage des langues.

Session vocale : tant que le mode conversation est ouvert (le navigateur envoie un signe de vie toutes les 20 s),
whisper et les voix restent chargés, et le choix automatique du modèle ne recharge AUCUN autre modèle (router.choose(voice=True)).
"""
from __future__ import annotations

import asyncio
import threading
import time

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from . import auth_web, config, store
from .kits import langlearn, tts, vad, voice

router = APIRouter()
SESSION = {"open": False, "beat": 0.0, "since": 0.0, "langs": [], "warm": {}}
TTL = 60  # sans signe de vie pendant 60 s, la session est considérée fermée (onglet fermé, veille)
_warm_lock = threading.Lock()


def _srv():
    from . import server
    return server


def session_open() -> bool:
    """Une conversation vocale est-elle en cours ? (le routeur garde alors le modèle chargé)"""
    return SESSION["open"] and time.time() - SESSION["beat"] < TTL


def status_extra() -> dict:
    """Ajouté à /api/status → voice."""
    langs = tts.installed_langs() if tts.deps_ok() else []
    return {"tts": langs, "ttsEngine": "piper" if langs else None, "session": session_open()}


def _warm(langs: list[str]) -> None:
    """Précharge whisper et les voix (en tâche de fond) ; chronomètre chaque étape."""
    with _warm_lock:
        t0 = time.perf_counter()
        try:
            if config.load()["voice"].get("installed"):
                SESSION["warm"]["whisper"] = bool(voice.preload())
                SESSION["warm"]["whisperMs"] = round((time.perf_counter() - t0) * 1000)
        except Exception as e:  # noqa: BLE001
            SESSION["warm"]["whisperError"] = str(e)
        t1 = time.perf_counter()
        try:
            if tts.deps_ok():
                SESSION["warm"]["voices"] = tts.preload(langs or None)
                if vad.available():
                    vad.probs(__import__("numpy").zeros(1024, dtype="float32"))
                SESSION["warm"]["ttsMs"] = round((time.perf_counter() - t1) * 1000)
        except Exception as e:  # noqa: BLE001
            SESSION["warm"]["ttsError"] = str(e)


def warm_import() -> None:
    """Au démarrage du serveur : onnxruntime met parfois >10 s à se charger sous Windows ; on le fait d'avance, en fond.
    Si la dictée est installée mais aucune voix neuronale, la voix de la langue de dictée s'installe d'office (permis : la voix
    est activée et l'installation des voix est ouverte à tout compte)."""
    if tts.deps_ok() and not tts.fake() and tts.installed_langs():
        threading.Thread(target=lambda: _safe(tts.preload, tts.installed_langs()[:2]), daemon=True).start()
    st = config.load()
    if st["voice"].get("installed") and st["kits"].get("voice", True) and not tts.fake() and not (tts.deps_ok() and tts.installed_langs()):
        _start_tts_job([tts.norm_lang(st["voice"].get("lang")) if tts.norm_lang(st["voice"].get("lang")) in tts.VOICES else "fr"])


def _job_running(kind: str):
    return next((j for j in _srv().JOBS.values() if j["kind"] == kind and j["status"] == "running"), None)


def _start_tts_job(langs: list[str]) -> dict:
    j = _job_running("tts")
    if j:
        return j

    def work(progress, j):
        tts.install(langs, progress)
        try:
            vad.install(progress)
        except Exception:  # noqa: BLE001 - la détection Silero est un plus, pas une condition
            pass
        if session_open():
            tts.preload(langs)
        j["label"] = "Voix installées : " + ", ".join(tts.LANG_NAMES.get(x, x) for x in langs)
    return _srv().job("tts", "Voix neuronales (" + ", ".join(tts.LANG_NAMES.get(x, x) for x in langs) + ")", work)


def _start_conv_job() -> dict:
    j = _job_running("voiceconv")
    if j:
        return j

    def work(progress, j):
        voice.install_conv(progress)
        if session_open():
            _warm(SESSION["langs"])
        j["label"] = "Reconnaissance rapide prête"
    return _srv().job("voiceconv", "Reconnaissance vocale rapide (" + voice.conv_model(config.load().get("hardware")) + ")", work)


def _watch() -> None:
    """Arrête le whisper de conversation quand la session vocale se termine (fermée ou plus de signe de vie)."""
    while True:
        time.sleep(5)
        if not session_open():
            voice.stop_conv()
            SESSION["watch"] = False
            return


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception:  # noqa: BLE001
        pass


# ── Session vocale ───────────────────────────────────────────────────────────
@router.post("/api/voice/session")
async def voice_session(req: Request):
    b = await req.json()
    if b.get("open") is False:
        SESSION.update(open=False)
        await asyncio.to_thread(voice.stop_conv)
        return {"open": False}
    first = not session_open()
    SESSION.update(open=True, beat=time.time(), langs=[x for x in b.get("langs") or [] if isinstance(x, str)][:6])
    installing = []
    st = config.load()
    if first:
        SESSION["since"] = time.time()
        # première ouverture : modèle de reconnaissance rapide et voix de la langue de l'interface, téléchargés d'office
        if st["voice"].get("installed") and not voice.conv_ready():
            installing.append(_start_conv_job()["kind"])
        ui = tts.norm_lang(b.get("uiLang"))
        if not tts.fake() and auth_web.current().get("role") != "invite" and not (tts.deps_ok() and tts.installed_langs()):
            installing.append(_start_tts_job([ui if ui in tts.VOICES else "fr"])["kind"])
        threading.Thread(target=_warm, args=(SESSION["langs"],), daemon=True).start()
        if not SESSION.get("watch"):
            SESSION["watch"] = True
            threading.Thread(target=_watch, daemon=True).start()
    rt = _srv().RT.info
    return {"open": True, "model": (rt.get("model") or {}).get("name"), "modelStatus": rt["status"], "tts": tts.installed_langs() if tts.deps_ok() else [],
            "warm": SESSION["warm"], "whisper": voice.running(), "installing": installing,
            "fastAsr": voice.conv_ready(), "jobs": [j for j in _srv().JOBS.values() if j["kind"] in ("tts", "voiceconv") and j["status"] == "running"]}


# ── Voix neuronales ──────────────────────────────────────────────────────────
@router.get("/api/voice/tts")
def tts_status():
    return {**tts.status(), "vad": vad.available()}


@router.post("/api/voice/tts/install")
async def tts_install(req: Request):
    """Ouvert à tout compte connecté (sauf invité) : une voix n'ajoute que des fichiers de données, comme la dictée."""
    if auth_web.current().get("role") == "invite":
        raise HTTPException(403, "Réservé aux administrateurs.")
    langs = [x for x in (await req.json()).get("langs") or ["fr", "en"] if x in tts.VOICES]
    if not langs:
        raise HTTPException(400, "Langue inconnue.")
    return _start_tts_job(langs)


@router.delete("/api/voice/tts/{lang}")
def tts_remove(lang: str):
    auth_web.require_admin()
    try:
        tts.remove(lang)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e
    return tts.status()


@router.post("/api/voice/speak")
async def voice_speak(req: Request):
    """Une phrase → WAV (voix neuronale de la langue). 404 si aucune voix ne convient : le navigateur prend une voix du système."""
    b = await req.json()
    text = (b.get("text") or "")[:1200]
    try:
        speed = float(b.get("speed") or 1.0)
    except (TypeError, ValueError):
        speed = 1.0
    try:
        r = await asyncio.to_thread(tts.speak, text, b.get("lang"), speed)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
    return Response(r["wav"], media_type="audio/wav", headers={"X-Lang": r["lang"], "X-Voice": r["voice"], "X-Synth-Ms": str(r["ms"]),
                                                               "Cache-Control": "no-store"})


# ── Tour de parole ───────────────────────────────────────────────────────────
def _langs(q: str | None) -> list[str]:
    return [x for x in dict.fromkeys((q or "").split(",")) if tts.norm_lang(x)]


@router.post("/api/voice/turn")
async def voice_turn(req: Request):
    """WAV 16 kHz d'un tour → {text, lang, ms, …}.
    lang : langue VERROUILLÉE de la conversation (whisper ne détecte plus la langue à chaque tour).
    chunk=1 : morceau d'une phrase en cours (affichage en direct) ; final=1 : transcription finale, plus précise.
    ctx : derniers échanges (noms propres, vocabulaire) ; prev : début de la phrase déjà transcrit.
    Silero écarte d'abord les tours sans voix (sauf morceaux)."""
    wav = await req.body()
    q = req.query_params
    lang = q.get("lang") or "auto"
    lang = lang if lang == "auto" or tts.norm_lang(lang) else "auto"
    t0 = time.perf_counter()
    chunk = q.get("chunk") == "1"
    a = await asyncio.to_thread(vad.analyse, wav) if not chunk else {"ok": True, "speech": None, "trimmed": wav}
    vad_ms = round((time.perf_counter() - t0) * 1000)
    if not a["ok"]:
        return {"text": "", "lang": None, "speech": a["speech"], "vadMs": vad_ms, "ms": 0, "skipped": True, "dropped": "silence"}
    recent = [x for x in ((q.get("ctx") or "")[-400:], q.get("prev") or "") if x]
    prompt = voice.build_prompt(None if lang == "auto" else lang, recent) if recent or not chunk else None
    try:
        r = await asyncio.to_thread(voice.transcribe_turn, a["trimmed"] if not chunk else wav, lang, prompt,
                                    True, q.get("final") == "1")
    except (RuntimeError, httpx.HTTPError) as e:
        raise HTTPException(503, str(e)) from e
    return {**r, "speech": a["speech"], "vadMs": vad_ms}


@router.post("/api/voice/detect")
async def voice_detect(req: Request):
    """Changement de langue : détection sur une phrase de plus de 2 s, limitée aux langues déclarées (allowed=fr,en).
    switch : la langue à adopter si la probabilité dépasse 0,85 et qu'elle diffère de la langue actuelle (lang)."""
    wav = await req.body()
    allowed, cur = _langs(req.query_params.get("allowed")), req.query_params.get("lang")
    if len(allowed) < 2 or max(0, len(wav) - 44) / 32000 < 2:
        return {"lang": None, "p": 0, "switch": None}
    try:
        d = await asyncio.to_thread(voice.detect_language, wav, allowed)
    except (RuntimeError, httpx.HTTPError) as e:
        raise HTTPException(503, str(e)) from e
    return {**d, "switch": d["lang"] if d["lang"] and d["lang"] != cur and d["p"] > 0.85 else None}


@router.post("/api/voice/retract")
async def voice_retract(req: Request):
    """Réponse spéculative annulée (l'utilisateur a repris la parole) : retire le dernier échange de la conversation."""
    b = await req.json()
    c = auth_web.conv_access(store.get(b.get("conversationId")), "edit")
    msgs, text = c["messages"], (b.get("text") or "").strip()
    while msgs and msgs[-1]["role"] == "assistant":
        msgs.pop()
    if msgs and msgs[-1]["role"] == "user" and msgs[-1].get("content", "").strip() == text:
        msgs.pop()
    store.save(c)
    return {"ok": True, "messages": len(msgs)}


# ── Apprendre une langue ─────────────────────────────────────────────────────
@router.post("/api/voice/learn/recap")
async def learn_recap(req: Request):
    b = await req.json()
    msgs = []
    if b.get("conversationId"):
        c = auth_web.conv_access(store.get(b["conversationId"]), "read")
        msgs = c["messages"]
    return await asyncio.to_thread(langlearn.recap, msgs, b.get("lang") or "en", b.get("level") or "A2", b.get("conversationId"),
                                   auth_web.owner_id(), b.get("started"), int(b.get("startIndex") or 0))


@router.get("/api/voice/learn/sessions")
def learn_sessions(lang: str = ""):
    return langlearn.sessions(auth_web.owner_id(), lang or None)


@router.get("/api/voice/learn/review")
def learn_review(lang: str = ""):
    return langlearn.review(auth_web.owner_id(), lang or None)


@router.delete("/api/voice/learn/sessions/{sid}")
def learn_delete(sid: str):
    langlearn.delete(sid, auth_web.owner_id())
    return {"ok": True}

