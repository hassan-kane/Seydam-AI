"""Routes du mode vocal : voix neuronales (installation, synthèse), tours de parole, session vocale et apprentissage des langues.

Session vocale : tant que le mode conversation est ouvert (le navigateur envoie un signe de vie toutes les 20 s),
whisper et les voix restent chargés, et le choix automatique du modèle ne recharge AUCUN autre modèle (router.choose(voice=True)).
Dictée en direct : son propre signe de vie garde seulement le whisper rapide chargé (ni voix, ni verrou du modèle).
Latences : le navigateur envoie les mesures de chaque tour (fin de parole → texte, → début de réponse, → premier son),
gardées dans logs/voice-latency.jsonl (500 dernières) et résumées par GET /api/voice/latency.
"""
from __future__ import annotations

import asyncio
import json
import statistics
import threading
import time
import wave

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from . import appel, auth_web, config, cours, cours_web, fonctions, gouvernance, store
from .kits import langlearn, prononciation, tts, vad, voice, voix_gpu

router = APIRouter()
SESSION = {"open": False, "beat": 0.0, "since": 0.0, "langs": [], "warm": {}, "dictBeat": 0.0}
TTL = 60  # sans signe de vie pendant 60 s, la session est considérée fermée (onglet fermé, veille)
_warm_lock = threading.Lock()


def _srv():
    from . import server
    return server


def session_open() -> bool:
    """Une conversation vocale est-elle en cours ? (le routeur garde alors le modèle chargé)"""
    return SESSION["open"] and time.time() - SESSION["beat"] < TTL


voix_gpu.GARDER[0] = lambda: session_open() and "ar" in SESSION["langs"]


def asr_wanted() -> bool:
    """Le whisper rapide doit-il rester chargé ? (conversation ouverte, ou dictée il y a moins d'une minute)"""
    return session_open() or time.time() - SESSION.get("dictBeat", 0.0) < TTL


def _warm_asr() -> None:
    """Dictée : démarre le whisper rapide (sinon celui de dictée) et le fait tourner une fois à vide."""
    with _warm_lock:
        try:
            v = config.load()["voice"]
            if v.get("installed"):
                voice.preload()
        except Exception:  # noqa: BLE001 - la transcription relancera whisper au besoin
            pass


def _ensure_watch() -> None:
    if not SESSION.get("watch"):
        SESSION["watch"] = True
        threading.Thread(target=_watch, daemon=True).start()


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
    if not fonctions.active("voix"):
        return
    if tts.deps_ok() and not tts.fake() and tts.installed_langs():
        threading.Thread(target=lambda: _safe(tts.preload, [x for x in tts.installed_langs() if not tts.VOICES[x].get("gpu")][:2]), daemon=True).start()
    st = config.load()
    if st["voice"].get("installed") and st["kits"].get("voice", True) and not tts.fake() and not (tts.deps_ok() and tts.installed_langs()):
        _start_tts_job([tts.norm_lang(st["voice"].get("lang")) if tts.norm_lang(st["voice"].get("lang")) in set(tts.VOICES) - {"ar"} else "fr"])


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
    """Arrête le whisper de conversation quand la session vocale et la dictée sont terminées (fermées ou plus de signe de vie)."""
    while True:
        time.sleep(5)
        if not asr_wanted():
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
    if b.get("dictation"):  # dictée en direct : whisper rapide seulement, sans téléchargement ni verrou du modèle
        cold = not asr_wanted()
        SESSION["dictBeat"] = time.time()
        if cold:
            threading.Thread(target=_warm_asr, daemon=True).start()
        _ensure_watch()
        return {"dictation": True, "whisper": voice.running(), "fastAsr": voice.conv_ready()}
    if b.get("open") is False:
        SESSION.update(open=False)
        if not asr_wanted():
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
            installing.append(_start_tts_job([ui if ui in tts.VOICES and not tts.VOICES[ui].get("gpu") else "fr"])["kind"])
        threading.Thread(target=_warm, args=(SESSION["langs"],), daemon=True).start()
        _ensure_watch()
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
    if "ar" in langs and not tts.fake() and (why := voix_gpu.impossible()):
        raise HTTPException(400, why)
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


# Changement automatique de langue, avec hystérésis : la langue verrouillée ne change que sur une détection nettement sûre,
# parmi les langues que l'utilisateur parle. Un mot étranger isolé (« OK », un nom propre, un anglicisme dans une phrase
# française) ne fait pas basculer : whisper reconnaît alors la langue de la phrase entière.
# Mesuré (whisper small, voix Piper) : la détection donne p ≈ 0,99 dès ~1 s de voix ; un mot seul (« Thanks. ») ≈ 0,5 s.
SWITCH_RULES = ((2.0, 0.85), (1.0, 0.95), (0.6, 0.97))   # (secondes de voix au moins, probabilité au-dessus)
SWITCH_FIRST = ((0.6, 0.7),)   # premier tour : aucune langue encore établie, la détection l'emporte sur l'interface
SWITCH_MIN = 0.6               # en dessous (« thanks », « OK ») : jamais de changement


def decide_switch(cur: str | None, lang: str | None, p: float, speech: float | None, first: bool = False) -> str | None:
    """Langue à adopter pour ce tour (ou None : on garde la langue verrouillée)."""
    if not lang or lang == cur or not speech:
        return None
    for dur, need in SWITCH_FIRST if first else SWITCH_RULES:
        if speech >= dur and p > need:
            return lang
    return None


# ── Langue automatique (auto=1) : la transcription n'est JAMAIS forcée dans une langue que l'audio ne parle pas ──
# Mesuré (voix5, 266 tours dégradés) : forcer la langue de la conversation traduisait la phrase dès que la bascule n'était
# pas décidée (67 tours traduits) : « Thanks. » → « Merci. », un Français qui parle anglais → « Où est-il un iriste… ».
# Désormais la phrase est transcrite dans la langue la plus probable selon whisper parmi les langues parlées.
# Essayé puis écarté : transcrire dans les deux langues candidates et garder la plus vraisemblable (log-probabilité) ;
# une traduction forcée est souvent jugée PLUS vraisemblable (« And in London? » → « Et dans l'Ordinien. », -0,06 contre
# -0,75), et chaque tour coûtait une transcription de plus.
# Mot isolé (moins de 0,6 s de voix) : la détection est fragile (« Oui. » donné anglais à 75-90 %) ; la langue de la
# conversation reçoit alors un avantage (AUTO_PRIOR), insuffisant pour masquer un « Yes. » net (anglais à 98 %).
# Pas au-delà : « Et à Marseille demain ? » (0,9 s, bruit) donné français à 51 % aurait été traduit en anglais.
# La langue de RÉPONSE garde une hystérésis : un mot isolé (moins de REPLY_MIN s) ne fait pas changer la conversation.
AUTO_SHORT = 0.6      # secondes de voix en dessous desquelles la langue de la conversation est avantagée
AUTO_PRIOR = 0.45     # poids de cet avantage (mélange avec les probabilités de whisper)
AUTO_HINT = 0.9       # détection anticipée (début de phrase) au-delà : pas de nouvelle détection sur la phrase entière
# Accent : le petit modèle prend l'anglais d'un francophone pour du français (« Hello Seydam, how are you? » → « Il nous ciede
# un parrain »). Mesuré sur 30 phrases : avec un accent, il hésite entre les langues parlées, ou n'est sûr ni de la langue ni
# du texte qu'il écrit (10 sur 10) ; sans accent, jamais (20 sur 20). Dans ce seul cas, le grand modèle tranche et écrit.
DOUTE_REL = 0.9       # part de la langue la plus probable parmi les langues parlées
DOUTE_COURT = 0.8     # même seuil pour une phrase de moins d'une seconde dans la langue de la conversation (« Oui, vas-y. »)
DOUTE_ABS = 0.5       # probabilité brute : en dessous, whisper pensait aussi à une langue que la personne ne parle pas
DOUTE_TEXTE = -0.6   # vraisemblance du texte (log-probabilité moyenne) : en dessous, il a écrit au hasard
GARDE = 0.2           # langue déjà adoptée dans la conversation : gardée sans nouvelle vérification au-dessus de ce seuil
REPLY_MIN = 0.6       # en dessous : la langue de réponse reste celle de la conversation


def asr_lang(cur: str, probs: dict, speech: float | None) -> str:
    """Langue dans laquelle transcrire la phrase : la plus probable, la conversation avantagée pour un mot isolé."""
    if not probs:
        return cur
    w = AUTO_PRIOR if (speech or 0) < AUTO_SHORT else 0.0
    score = {k: (1 - w) * v + (w if k == cur else 0.0) for k, v in probs.items()}
    return max(score, key=lambda k: (score[k], k == cur))


def hesite(cur: str, probs: dict, speech: float | None) -> bool:
    """Le petit modèle hésite entre les langues parlées : souvent un accent."""
    if not probs:
        return False
    court = (speech or 0) < 1 and max(probs, key=probs.get) == cur
    return max(probs.values()) < (DOUTE_COURT if court else DOUTE_REL)


def reply_lang(cur: str, lang: str, speech: float | None) -> str:
    """Langue de réponse : celle de la phrase, sauf pour un mot isolé (hystérésis)."""
    return lang if lang == cur or (speech or 0) >= REPLY_MIN else cur


def _hint(q: str | None, allowed: list[str]) -> dict | None:
    """Probabilités de la détection anticipée (navigateur, pendant que l'utilisateur parlait) : « fr:0.95,en:0.05 »."""
    out = {}
    for part in (q or "").split(","):
        k, _, v = part.partition(":")
        try:
            if k in allowed:
                out[k] = float(v)
        except ValueError:
            continue
    return out if len(out) >= 2 else None


@router.post("/api/voice/turn")
async def voice_turn(req: Request):
    """WAV 16 kHz d'un tour → {text, lang, ms, …}.
    lang : langue VERROUILLÉE de la conversation (whisper ne détecte plus la langue à chaque tour).
    chunk=1 : morceau d'une phrase en cours (affichage en direct) ; final=1 : transcription finale, plus précise.
    ctx : derniers échanges (noms propres, vocabulaire) ; prev : début de la phrase déjà transcrit.
    allowed=fr,en (finale) : langues parlées ; si whisper reconnaît nettement une autre de ces langues (decide_switch),
    le tour est transcrit dans cette langue et la réponse indique switch (la conversation la suit).
    auto=1 (langue automatique) : voir asr_lang ; la réponse donne lang (langue de la transcription) et replyLang
    (langue de réponse). hint=fr:0.9,en:0.1 : détection anticipée déjà faite (évite de la refaire si elle est nette).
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
    # ctx : jusqu'à ~4 derniers échanges ; les noms propres sont pris dans tout ce contexte.
    # Morceau en direct : seulement les noms et le début de la phrase (prev). Mesuré : avec la fin des échanges dans l'invite,
    # whisper recopiait l'invite sur les morceaux (« D'accord. Et ensuite ? D'accord ») et mettait ~0,85 s au lieu de ~0,15 s.
    ctx, prev = (q.get("ctx") or "")[-800:], (q.get("prev") or "")[-200:]
    allowed, det, switch = _langs(q.get("allowed")), None, None
    if not chunk and q.get("auto") == "1" and lang != "auto" and len(allowed) >= 2:
        return await _turn_auto(a, lang, allowed, ctx, prev, q, vad_ms)
    if not chunk and lang != "auto" and len(allowed) >= 2 and lang in allowed and (a["speech"] or 0) >= SWITCH_MIN:
        try:
            det = await asyncio.to_thread(voice.detect_language, a["trimmed"], allowed)
            switch = decide_switch(lang, det["lang"], det["p"], a["speech"], q.get("first") == "1")
        except (RuntimeError, httpx.HTTPError):
            det = None   # la détection est un plus : la transcription continue dans la langue verrouillée
    if switch:
        lang = switch
        ctx = ""   # les derniers échanges sont dans l'autre langue : ils tireraient whisper vers elle (noms propres gardés via prev)
    plang = None if lang == "auto" else lang
    if chunk:
        prompt = voice.build_prompt(plang, [prev] if prev else [], [ctx]) if ctx or prev else None
    else:
        prompt = voice.build_prompt(plang, [x for x in (ctx, prev) if x])
    try:
        r = await asyncio.to_thread(voice.transcribe_turn, a["trimmed"] if not chunk else wav, lang, prompt,
                                    True, q.get("final") == "1", a["speech"])
    except (RuntimeError, httpx.HTTPError) as e:
        raise HTTPException(503, str(e)) from e
    return {**r, "speech": a["speech"], "vadMs": vad_ms, "switch": switch, "detect": det}


async def _turn_auto(a: dict, cur: str, allowed: list[str], ctx: str, prev: str, q, vad_ms: int) -> dict:
    """Finale en langue automatique : détection (anticipée si nette, sinon sur la phrase entière), puis transcription
    dans la langue reconnue."""
    t0 = time.perf_counter()
    probs, det = _hint(q.get("hint"), allowed), None
    if not probs or max(probs.values()) < AUTO_HINT:
        try:
            det = await asyncio.to_thread(voice.detect_language, a["trimmed"], allowed)
            probs = det.get("probs") or ({det["lang"]: 1.0} if det.get("lang") else {})
        except (RuntimeError, httpx.HTTPError):
            probs = probs or {}   # détection impossible : la détection anticipée, sinon la langue de la conversation
    cur = cur if cur in allowed else allowed[0]
    lg, precis, r = asr_lang(cur, probs, a["speech"]), False, None
    # derniers échanges dans l'invite seulement s'ils sont dans la langue de la phrase : sinon ils tireraient whisper vers
    # leur langue (traduction) ; les noms propres restent (build_prompt les prend dans ctx)
    invite = lambda x: voice.build_prompt(x, [y for y in ((ctx if x == cur else ""), prev) if y], [ctx] if ctx else None)
    doute = (a["speech"] or 0) >= AUTO_SHORT and hesite(cur, probs, a["speech"])
    if not doute and (a["speech"] or 0) >= AUTO_SHORT and det and (det.get("p") or 0) < DOUTE_ABS:
        try:
            r = await asyncio.to_thread(voice.transcribe_turn, a["trimmed"], lg, invite(lg), True, True, a["speech"])
        except (RuntimeError, httpx.HTTPError) as e:
            raise HTTPException(503, str(e)) from e
        doute = (r.get("logprob") or 0) < DOUTE_TEXTE
    if doute:
        if q.get("sur") == "1" and probs.get(cur, 0) >= GARDE:
            lg, precis, r = cur, True, None
        else:
            try:
                sur = await asyncio.to_thread(voice.tour_precis, a["trimmed"], allowed, None, a["speech"])   # sans invite : elle l'égare
                probs = sur["probs"]
                lg, precis = sur["lu"] or asr_lang(cur, probs, a["speech"]), True
                r = sur if sur["text"] and sur["ecrit"] == lg else None
            except (RuntimeError, httpx.HTTPError):
                pass   # grand modèle indisponible : l'avis du petit
    try:
        r = r or await asyncio.to_thread(voice.transcribe_turn, a["trimmed"], lg, invite(lg), not precis, True, a["speech"])
    except (RuntimeError, httpx.HTTPError) as e:
        raise HTTPException(503, str(e)) from e
    rl = reply_lang(cur, lg, a["speech"]) if r.get("text") else cur
    return {**r, "lang": lg, "speech": a["speech"], "vadMs": vad_ms, "replyLang": rl, "switch": rl if rl != cur else None,
            "detect": det, "probs": probs, "ms": round((time.perf_counter() - t0) * 1000)}


@router.post("/api/voice/appel")
async def voice_appel(req: Request):
    """WAV 16 kHz d'une courte phrase entendue pendant l'attente de « Dis Seydam » → {appel, reste}.
    Sans appel, rien d'autre que « non » n'est renvoyé : ce sont peut-être les paroles d'une autre conversation."""
    wav = await req.body()
    if len(wav) > appel.OCTETS_MAX:
        raise HTTPException(413, "Enregistrement trop long.")
    ui = req.query_params.get("ui") or "fr"
    try:
        reste = await asyncio.to_thread(appel.ecouter, wav, req.query_params.get("lang") or "fr")
    except (RuntimeError, httpx.HTTPError) as e:
        raise HTTPException(503, "La dictée n'a pas répondu : réessaie.") from e
    except (ValueError, EOFError) as e:
        raise HTTPException(400, "Enregistrement illisible.") from e
    # l'appel est écouté en français ou en anglais : une demande dite dans une autre langue est réécoutée par l'assistant
    return {"appel": reste is not None, "reste": reste if reste and ui in ("fr", "en") else ""}


@router.post("/api/voice/detect")
async def voice_detect(req: Request):
    """Détection anticipée (pendant que l'utilisateur parle encore), limitée aux langues parlées (allowed=fr,en).
    switch : la langue à adopter selon decide_switch (durée de l'audio, probabilité ; first=1 au premier tour)."""
    wav = await req.body()
    allowed, cur = _langs(req.query_params.get("allowed")), req.query_params.get("lang")
    if len(allowed) < 2 or max(0, len(wav) - 44) / 32000 < SWITCH_MIN:
        return {"lang": None, "p": 0, "switch": None}
    try:
        d = await asyncio.to_thread(voice.detect_language, wav, allowed)
    except (RuntimeError, httpx.HTTPError) as e:
        raise HTTPException(503, str(e)) from e
    return {**d, "switch": decide_switch(cur, d["lang"], d["p"], max(0, len(wav) - 44) / 32000, req.query_params.get("first") == "1")}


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


# ── Latences ─────────────────────────────────────────────────────────────────
LAT_KEEP = 500
LAT_FIELDS = {"kind": str, "reason": str, "tr": float, "asr": float, "reply": float, "sound": float, "synth": float, "endSil": float,
              "confirm": float, "speech": float, "text": float, "dur": float, "final": bool}
_lat_lock = threading.Lock()


def _lat_path():
    return config.P.logs / "voice-latency.jsonl"


def lat_clean(b: dict) -> dict:
    """Garde seulement les mesures connues (nombres bornés, pas de texte libre) : jamais ce que l'utilisateur a dit."""
    out = {"ts": round(time.time(), 1)}
    for k, typ in LAT_FIELDS.items():
        v = b.get(k)
        if v is None or isinstance(v, (dict, list)):
            continue
        try:
            if typ is str:
                v = str(v)[:16]
            elif typ is bool:
                v = bool(v)
            else:
                v = round(float(v), 1)
                if not 0 <= v < 600000:
                    continue
        except (TypeError, ValueError):
            continue
        out[k] = v
    out["kind"] = out.get("kind") if out.get("kind") in ("conv", "dict") else "conv"
    return out


def lat_add(rec: dict) -> None:
    p = _lat_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with _lat_lock:
        lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
        lines = [*lines[-(LAT_KEEP - 1):], json.dumps(rec, ensure_ascii=False)]
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")


def lat_summary(n: int = 50) -> dict:
    p = _lat_path()
    rows = []
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines()[-LAT_KEEP:]:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    med = {}
    for kind, keys in (("conv", ("tr", "reply", "sound", "asr", "endSil")), ("dict", ("text", "asr"))):
        sel = [r for r in rows if r.get("kind") == kind][-n:]
        med[kind] = {"n": len(sel), **{k: round(statistics.median(v)) for k in keys if (v := [r[k] for r in sel if isinstance(r.get(k), (int, float))])}}
    return {"last": rows[-n:], "median": med}


@router.post("/api/voice/latency")
async def voice_latency(req: Request):
    rec = lat_clean(await req.json())
    await asyncio.to_thread(lat_add, rec)
    return {"ok": True}


@router.get("/api/voice/latency")
def voice_latency_get(n: int = 50):
    return lat_summary(max(1, min(LAT_KEEP, n)))


# ── Apprendre une langue ─────────────────────────────────────────────────────
@router.post("/api/voice/learn/recap")
async def learn_recap(req: Request):
    b = await req.json()
    msgs = []
    if b.get("conversationId"):
        c = auth_web.conv_access(store.get(b["conversationId"]), "read")
        msgs = c["messages"]
    lecon = b.get("cours") if isinstance(b.get("cours"), dict) else None
    if lecon:   # séance ouverte depuis une leçon : son bilan compte dans le cours
        lecon = {"id": str(lecon.get("id")), "n": str(lecon.get("n"))}
        cours_web._acces(lecon["id"], "edit")
    debut, releve = int(b.get("startIndex") or 0), None
    if any(m.get("role") == "user" for m in msgs[debut:]):
        try:
            from . import images_web, server
            st = config.load()
            m = images_web._modele(server.user_model(st))
            if m and gouvernance.modele_permis(st, gouvernance.etiquette_conversation(c), m["id"]):
                releve = await asyncio.wait_for(langlearn.corriger(await images_web.contexte(m), msgs[debut:], b.get("lang") or "en", b.get("native") or "fr"), 60)
        except Exception:  # noqa: BLE001 - modèle occupé ou réponse illisible : les notes prises pendant la séance restent
            pass
    r = await asyncio.to_thread(langlearn.recap, msgs, b.get("lang") or "en", b.get("level") or "A2", b.get("conversationId"),
                                auth_web.owner_id(), b.get("started"), debut, lecon, releve)
    if lecon:
        await asyncio.to_thread(cours.noter_pratique, lecon["id"], lecon["n"], r["turns"], r["errors"], r["words"])
    return r


@router.post("/api/voice/learn/sessions/{sid}/retirer")
async def learn_retirer(sid: str, req: Request):
    """{said} : « J'avais dit autre chose », la correction ne compte pas."""
    dit = str((await req.json()).get("said") or "")
    s = await asyncio.to_thread(langlearn.retirer, sid, dit, auth_web.owner_id())
    if not s:
        raise HTTPException(404, "Séance introuvable.")
    if s.get("cours"):
        await asyncio.to_thread(cours.retirer_erreur, s["cours"]["id"], dit)
    return s


@router.get("/api/voice/learn/sessions")
def learn_sessions(lang: str = ""):
    return langlearn.sessions(auth_web.owner_id(), lang or None)


@router.get("/api/voice/learn/review")
def learn_review(lang: str = ""):
    return langlearn.review(auth_web.owner_id(), lang or None)


# ── Prononciation ────────────────────────────────────────────────────────────
@router.get("/api/voice/prononciation")
def prononciation_etat(lang: str = "", cours_id: str = "", n: str = ""):
    """État de l'aide et phrases à travailler : celles de la leçon, puis les phrases corrigées en conversation."""
    phrases = []
    if cours_id:
        c, textes = cours_web._acces(cours_id, "read"), cours_web._textes(store.get(cours_id))
        phrases = [e["fix"] for e in cours.pratique(c, n).get("erreurs") or []][-4:] + prononciation.phrases(textes.get(n, ""), lang)
    phrases += [e["fix"] for e in langlearn.review(auth_web.owner_id(), lang or None)["errors"]]
    return {"pret": prononciation.pret(), "mo": prononciation.MO, "langues": sorted(prononciation.SONS), "voix": tts.installed_langs() if tts.deps_ok() else [],
            "phrases": list(dict.fromkeys(p for p in phrases if len(p) <= 200))[:15]}


@router.post("/api/voice/prononciation/installer")
def prononciation_installer():
    if auth_web.current().get("role") == "invite":
        raise HTTPException(403, "Réservé aux administrateurs.")
    return _job_running("prononciation") or _srv().job("prononciation", "Aide à la prononciation", lambda progress, _j: prononciation.installer(progress))


@router.delete("/api/voice/prononciation")
def prononciation_retirer():
    auth_web.require_admin()
    prononciation.retirer()
    return {"pret": prononciation.pret()}


@router.post("/api/voice/prononciation")
async def prononciation_analyser(req: Request):
    """WAV 16 kHz de la phrase lue (?phrase=&lang= en en-tête X-Phrase, encodée) → sons à revoir. L'enregistrement n'est pas gardé."""
    from urllib.parse import unquote
    if not prononciation.pret():
        raise HTTPException(409, "Installe d'abord l'aide à la prononciation.")
    wav = await req.body()
    if len(wav) > 2_000_000:
        raise HTTPException(413, "Enregistrement trop long : vingt secondes au plus.")
    try:
        return await asyncio.to_thread(prononciation.analyser, wav, unquote(req.headers.get("x-phrase") or ""), req.query_params.get("lang") or "")
    except (ValueError, EOFError) as e:
        raise HTTPException(400, str(e) if isinstance(e, ValueError) else "Enregistrement illisible.") from e
    except wave.Error as e:
        raise HTTPException(400, "Enregistrement illisible.") from e
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e


@router.delete("/api/voice/learn/sessions/{sid}")
def learn_delete(sid: str):
    langlearn.delete(sid, auth_web.owner_id())
    return {"ok": True}

