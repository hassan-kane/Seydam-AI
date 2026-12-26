"""Kit Voix : dictée locale avec whisper.cpp (whisper-server). La lecture passe par les voix neuronales locales (kits/tts.py),
sinon par les voix du système (navigateur)."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import zipfile
import tarfile
from pathlib import Path

import httpx

from ..config import P, load, save
from ..util import NO_WINDOW, download, find_file, get_json, spawn

PORT = int(os.environ.get("SEYDAM_WHISPER_PORT") or 8094)
RELEASES = "https://api.github.com/repos/ggml-org/whisper.cpp/releases?per_page=6"
_proc: subprocess.Popen | None = None
_lock = threading.Lock()
EXE = ".exe" if sys.platform == "win32" else ""


def pick_model(hw: dict) -> str:
    """Large-v3-turbo (quantifié) si le CPU est costaud, sinon small : bon français dans les deux cas."""
    return "ggml-large-v3-turbo-q5_0.bin" if (hw or {}).get("cpu", {}).get("physicalCores", 4) >= 10 else "ggml-small-q8_0.bin"


def _asset(releases: list | None = None) -> dict | None:
    """Binaire officiel de whisper.cpp pour cette plateforme (Windows x64/arm64, Linux x64/arm64), ou None (macOS)."""
    from .. import platforms
    return platforms.whisper_asset(releases if releases is not None else get_json(RELEASES), platforms.current())


BUILD_HINT = ("whisper.cpp ne publie pas de binaire pour cette plateforme. Installe-le avec ton gestionnaire de paquets "
              "(macOS : brew install whisper-cpp) ou installe cmake et un compilateur C++ : Seydam le compilera "
              "(voir docs/plateformes.md).")


def build_from_source(on_progress=None) -> Path:
    """Compile whisper-server depuis les sources officielles de la dernière publication (cmake + compilateur requis).
    Sous macOS, Metal est activé par défaut par le projet."""
    import shutil
    if not (shutil.which("cmake") and (shutil.which("c++") or shutil.which("g++") or shutil.which("clang++"))):
        raise RuntimeError(BUILD_HINT)
    tag = get_json(RELEASES)[0]["tag_name"]
    src = download(f"https://github.com/ggml-org/whisper.cpp/archive/refs/tags/{tag}.tar.gz", P.downloads / f"whisper.cpp-{tag}.tar.gz",
                   f"whisper.cpp {tag} (sources)", on_progress)
    root = P.engine / "whisper-src"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    with tarfile.open(src) as t:
        t.extractall(root, filter="data")
    top = next(p for p in root.iterdir() if p.is_dir())
    for cmd in (["cmake", "-S", str(top), "-B", str(top / "build"), "-DCMAKE_BUILD_TYPE=Release", "-DWHISPER_BUILD_TESTS=OFF"],
                ["cmake", "--build", str(top / "build"), "--config", "Release", "-j", str(os.cpu_count() or 4), "--target", "whisper-server"]):
        r = subprocess.run(cmd, capture_output=True, timeout=3600)
        if r.returncode:
            raise RuntimeError("Compilation de whisper.cpp impossible : " + (r.stdout + r.stderr).decode("utf-8", "replace")[-400:])
    server = find_file(top / "build", "whisper-server" + EXE, depth=5)
    if not server:
        raise RuntimeError("whisper-server introuvable après compilation.")
    return server


def install(on_progress=None) -> dict:
    from shutil import which
    from .. import platforms
    from ..engine import verify_sha256
    st = load()
    model = pick_model(st.get("hardware"))
    d = P.engine / "whisper"
    a = _asset()
    if a:
        f = download(a["url"], P.downloads / a["name"], a["name"], on_progress)
        verify_sha256(f, a.get("sha256"))
        d.mkdir(parents=True, exist_ok=True)
        if f.name.endswith(".zip"):
            zipfile.ZipFile(f).extractall(d)
        else:
            tarfile.open(f).extractall(d, filter="data")
        server = find_file(d, "whisper-server" + EXE) or find_file(d, "server" + EXE)
        if not server:
            raise RuntimeError("whisper-server introuvable dans l'archive.")
        if sys.platform != "win32":
            for x in Path(server).parent.iterdir():  # l'exécutable et ses bibliothèques partagées
                if x.is_file() and not os.access(x, os.X_OK):
                    x.chmod(x.stat().st_mode | 0o755)
    else:  # macOS : whisper.cpp installé par brew, sinon compilé depuis les sources officielles
        server = which("whisper-server") or build_from_source(on_progress)
    probe = platforms.probe_exec(str(server), ("--help",))
    if probe["blocked"]:
        raise RuntimeError(platforms.block_message(probe, "whisper-server") + " La dictée utilisera la reconnaissance vocale du "
                           "navigateur. " + platforms.SIGNING_NOTE)
    mpath = download(f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{model}", P.models / model, model, on_progress)
    st["voice"].update(installed=True, server=str(server), model=str(mpath))
    save(st)
    return st["voice"]


# Deux whisper-server : la DICTÉE (modèle précis, large-v3-turbo sur un gros processeur) et la CONVERSATION (modèle
# rapide, small ou base), qui ne tourne que pendant une session vocale, sur son propre port.
CONV_PORT = int(os.environ.get("SEYDAM_WHISPER_CONV_PORT") or 8095)
_conv: subprocess.Popen | None = None


def conv_model(hw: dict | None) -> str:
    """Modèle de conversation : small (meilleur) si le processeur a de la marge, sinon base. Comparé sur la transcription
    FINALE (24 cœurs) : medium-q5_0 fait un peu moins d'erreurs mais ~1,2 s par phrase, large-v3-turbo-q5_0 ~1,5 s et se
    dégrade avec un contexte audio réduit : hors budget pour une conversation.
    Mesures (24 cœurs, 16 fils, contexte audio réduit) : small ~200 ms pour 4,7 s de parole, ~100 ms pour un morceau d'1 s ;
    base ~100 ms / ~50 ms."""
    cores = (hw or {}).get("cpu", {}).get("physicalCores", 4)
    return "ggml-small-q8_0.bin" if cores >= 12 else "ggml-base-q8_0.bin"


def conv_model_path() -> Path:
    return P.models / conv_model(load().get("hardware"))


def conv_ready() -> bool:
    return bool(load()["voice"].get("installed")) and conv_model_path().exists()


def install_conv(on_progress=None) -> Path:
    m = conv_model(load().get("hardware"))
    return download(f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{m}", P.models / m, m, on_progress)


def _threads() -> str:
    cores = (load().get("hardware") or {}).get("cpu", {}).get("physicalCores", 8)
    return str(max(2, min(12, cores // 2)))  # la moitié des cœurs : le PC reste fluide pendant la voix


def _launch(conv: bool) -> bool:
    global _proc, _conv
    port = CONV_PORT if conv else PORT
    with _lock:
        proc = _conv if conv else _proc
        if proc and proc.poll() is None:
            if getattr(proc, "seydam_ready", False):
                return True
            spawned = False  # lancé par une autre requête, pas encore prêt (dictée qui commence pendant le chargement)
        else:
            spawned = True
    if not spawned:
        return _wait_ready(proc, port)
    with _lock:
        proc = _conv if conv else _proc
        if proc and proc.poll() is None:  # lancé entre-temps
            return getattr(proc, "seydam_ready", False) or _wait_ready(proc, port)
        v = load()["voice"]
        if not v.get("installed"):
            return False
        model = str(conv_model_path()) if conv else v["model"]
        if conv and not Path(model).exists():
            return False
        lang = v.get("lang") or "fr"  # langue par défaut ; chaque requête peut la changer (« auto » : détection)
        P.logs.mkdir(parents=True, exist_ok=True)
        log = open(P.logs / ("whisper-conv.log" if conv else "whisper.log"), "w", encoding="utf-8", errors="replace")
        proc = spawn([v["server"], "-m", model, "--host", "127.0.0.1", "--port", str(port), "-t", _threads(), "-l", lang, "-nf"],
                     cwd=str(Path(v["server"]).parent), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        if conv:
            _conv = proc
        else:
            _proc = proc
    return _wait_ready(proc, port)


def _wait_ready(proc, port: int) -> bool:
    """Attend (30 s au plus) que whisper-server réponde sur son port. Marque le processus lui-même comme prêt
    (pas son id() : un nouveau processus peut réutiliser l'id d'un ancien, arrêté entre-temps)."""
    for _ in range(120):
        try:
            httpx.get(f"http://127.0.0.1:{port}/", timeout=1)
            proc.seydam_ready = True
            return True
        except httpx.HTTPError:
            if proc.poll() is not None:
                return False
            time.sleep(0.25)
    return False


def _start() -> bool:
    return _launch(False)


def transcribe(wav: bytes, language: str | None = None) -> str:
    """Le navigateur envoie un WAV 16 kHz mono ; whisper-server renvoie le texte."""
    return transcribe_turn(wav, language, conv=False)["text"]


# whisper renvoie le nom complet de la langue détectée (« french ») : on garde le code court
WHISPER_LANGS = {"french": "fr", "english": "en", "spanish": "es", "german": "de", "italian": "it", "portuguese": "pt", "arabic": "ar",
                 "dutch": "nl", "russian": "ru", "chinese": "zh", "japanese": "ja", "polish": "pl", "turkish": "tr", "catalan": "ca"}


def audio_ctx(wav: bytes) -> int:
    """Contexte audio de whisper ajusté à la durée (1500 = 30 s) : un morceau court se transcrit 3 à 8 fois plus vite."""
    n = max(0, len(wav) - 44) / 32000  # WAV 16 kHz, 16 bits, mono
    return min(1500, int(n * 50) + 64)


# ── Fiabilité de la transcription ───────────────────────────────────────────
# Phrases que whisper invente sur du silence ou du bruit (héritées des sous-titres de son corpus d'entraînement)
HALLUCINATIONS = re.compile(
    r"sous[- ]titr|merci d'avoir regard|merci de (?:votre attention|nous avoir suivis)|abonnez[- ]vous|amara\.org|"
    r"thanks? (?:you )?for watching|subtitles? by|please subscribe|like and subscribe|"
    r"untertitel|vielen dank f(?:ü|ue)rs zuschauen|subt[ií]tulos|gracias por ver|sottotitoli|grazie per la visione|legendas? pela|"
    r"^\W*(?:musique|music|musik|applaudissements|applause|rires|laughter|silence)\W*$|♪", re.I)
_NAME = re.compile(r"\b([A-ZÀ-ÖØ-Þ][\wÀ-ÿ'-]{2,}|[a-z]+[A-Z]\w*)")
# mots courants qui commencent une phrase : pas des noms propres
_COMMON = set("""on je tu il elle nous vous ils elles le la les un une des mon ma mes ton ta ses est peux peut pouvez oui non merci
bonjour salut est-ce quel quelle quand comment pourquoi combien voici voilà alors donc mais et avec pour dans sur
the this that these those yes no can could please how what when where why who which you your hello thanks thank and but
der die das ein eine ich sie wir ja nein bitte danke hola gracias ciao grazie sì olá obrigado""".split())


def build_prompt(lang: str | None, recent: list[str], names: list[str] | None = None) -> str:
    """Invite initiale de whisper : noms propres de la conversation, puis la fin des derniers échanges.
    Elle oriente le vocabulaire (noms, termes techniques) et l'orthographe, sans forcer la langue."""
    found: list[str] = ["Seydam"]
    for t in [*(names or []), *recent]:
        for m in _NAME.findall(t or ""):
            if m not in found and m.lower() not in _COMMON:
                found.append(m)
    ctx = " ".join(t.strip() for t in recent if t and t.strip())[-160:]
    if ctx and " " in ctx[:40]:
        ctx = ctx[ctx.index(" ") + 1:] if not ctx[0].isupper() else ctx
    head = ", ".join(found[:12]) + "."
    return (head + " " + ctx).strip()[-220:]


def _dedupe(text: str) -> str:
    """Boucles de whisper : même phrase répétée, ou même mot / groupe de 2 à 4 mots trois fois de suite ou plus."""
    words = text.split()
    key = [re.sub(r"\W", "", w.lower()) for w in words]
    out: list[int] = []
    i = 0
    while i < len(words):
        for n in (1, 2, 3, 4, 5, 6, 8, 10, 12):
            reps = 1
            while key[i:i + n] and key[i + reps * n:i + (reps + 1) * n] == key[i:i + n]:
                reps += 1
            if reps >= (3 if n <= 4 else 2) and any(key[i:i + n]):  # une phrase entière doublée, ou une boucle courte
                out.extend(range(i, i + n))
                i += reps * n
                break
        else:
            out.append(i); i += 1
    return " ".join(words[k] for k in out)


def _sans_boucle(t: str) -> str:
    """Whisper tourne parfois en rond sur un morceau court (« avec une vitrine chaude, au petit matin, avec une vitrine… ») : une
    suite d'au moins trois mots répétée trois fois ou plus est gardée une seule fois, avec le bout de répétition coupé à la fin."""
    mots = t.split()
    cles = [re.sub(r"\W+", "", m).lower() for m in mots]
    n = len(mots)
    for i in range(n):
        for k in range(3, min(30, (n - i) // 3) + 1):
            fois = 1
            while cles[i + fois * k:i + (fois + 1) * k] == cles[i:i + k]:
                fois += 1
            if fois < 3:
                continue
            fin = i + fois * k
            reste = 0
            while fin + reste < n and cles[fin + reste] == cles[i + reste % k]:
                reste += 1
            if fin + reste < n:   # la phrase continue autrement : ces mots lui appartiennent
                reste = 0
            return " ".join(mots[:i + k] + mots[fin + reste:]).rstrip(" ,;")
    return t


def clean_transcript(j: dict, lang: str | None = None, prompt: str | None = None, speech: float | None = None) -> dict:
    """Réponse verbose_json de whisper → {text, dropped, logprob}. Écarte les segments sans voix, les phrases
    hallucinées, les répétitions, et un texte qui ne fait que recopier l'invite.
    speech : secondes de voix mesurées par Silero. Avec au moins 0,6 s de vraie voix, un texte présent dans l'invite est gardé :
    l'utilisateur peut redire une phrase des derniers échanges (« d'accord, et ensuite ? ») sans qu'elle soit prise pour
    une recopie de l'invite (celle-ci n'arrive que sur du silence ou du bruit)."""
    segs = j.get("segments")
    if segs is None:
        segs = [{"text": j.get("text") or ""}]
    keep, lp, dropped = [], [], None
    for s in segs:
        t = (s.get("text") or "").strip()
        nsp, alp = s.get("no_speech_prob", 0) or 0, s.get("avg_logprob", 0) or 0
        if not t:
            continue
        if nsp > 0.6 and alp < -0.7:  # règle de whisper : probablement pas de voix
            dropped = "silence"; continue
        if HALLUCINATIONS.search(t):
            dropped = "hallucination"; continue
        keep.append(t); lp.append(alp)
    text = _sans_boucle(_dedupe(" ".join(keep)))
    sents = re.split(r"(?<=[.!?…])\s+", text)
    text = " ".join(x for k, x in enumerate(sents) if not k or x.strip(" .!?…").lower() != sents[k - 1].strip(" .!?…").lower())
    if not re.search(r"\w", text):  # « ... », ponctuation seule
        text, dropped = "", dropped or "bruit"
    if re.fullmatch(r"\W*[\[(].*[\])]\W*", text or ""):
        text, dropped = "", "bruit"
    voiced = speech is not None and speech >= 0.6
    if prompt and text and len(text) > 8 and not voiced and text.lower().strip(" .") in prompt.lower():
        text, dropped = "", "invite"
    return {"text": text, "dropped": None if text else dropped, "logprob": round(sum(lp) / len(lp), 3) if lp else None}


def final_ctx(wav: bytes) -> int:
    """Transcription FINALE : contexte audio 3 fois la durée (2 fois au-delà de 5 s). Mesuré sur 16 phrases piégeuses
    bruitées (small, 12 fils) : contexte = durée → 12,5 % d'erreurs de mots, ×3 → 11 % en ~0,4 s, 30 s → 7,6 % mais ~1,1 s."""
    n = max(0, len(wav) - 44) / 32000
    return min(1500, int(n * 50 * (3 if n < 5 else 2)) + 64)


def transcribe_turn(wav: bytes, language: str | None = None, prompt: str | None = None, conv: bool = True,
                    final: bool = False, speech: float | None = None) -> dict:
    """Un tour (ou un morceau) de parole → {text, lang, ms, model, logprob, dropped, seconds}.
    `language` : code de langue (verrouillée), « auto » (dictée seulement) ou None (réglage).
    conv=True : modèle rapide de conversation s'il est prêt, sinon le modèle de dictée.
    Le texte passe par le filtre anti-hallucination (clean_transcript)."""
    use_conv = conv and _launch(True)
    if not use_conv and not _start():
        raise RuntimeError("La dictée n'est pas installée (Réglages → Voix).")
    lang = language or load()["voice"].get("lang") or "fr"
    data = {"response_format": "verbose_json", "language": lang, "temperature": "0", "no_timestamps": "true",
            "audio_ctx": str(final_ctx(wav) if final else audio_ctx(wav))}
    if conv and not final:  # morceau affiché en direct : pas de nouvelles passes à température plus haute (jusqu'à ~2 s)
        data["temperature_inc"] = "0"
    if prompt:  # noms propres et fin des derniers échanges : oriente le vocabulaire
        data["prompt"] = prompt[-220:]
    t0 = time.perf_counter()
    r = httpx.post(f"http://127.0.0.1:{CONV_PORT if use_conv else PORT}/inference", files={"file": ("audio.wav", wav, "audio/wav")}, data=data, timeout=120)
    r.raise_for_status()
    j = r.json()
    got = (j.get("detected_language") or j.get("language") or "").lower()
    code = WHISPER_LANGS.get(got, got if len(got) == 2 else None)
    c = clean_transcript(j, lang, prompt, speech)
    return {**c, "lang": code if lang == "auto" else lang, "ms": round((time.perf_counter() - t0) * 1000),
            "model": "conv" if use_conv else "dictee", "seconds": round(max(0, len(wav) - 44) / 32000, 2)}


def detect_language(wav: bytes, allowed: list[str]) -> dict:
    """Langue parlée parmi `allowed` : {lang, p, probs, ms}. p : probabilité brute de whisper ; probs : probabilités
    ramenées aux seules langues autorisées (somme 1), qui servent au choix de la langue de transcription."""
    port = CONV_PORT if _launch(True) else PORT
    if port == PORT and not _start():
        raise RuntimeError("La dictée n'est pas installée (Réglages → Voix).")
    t0 = time.perf_counter()
    r = httpx.post(f"http://127.0.0.1:{port}/inference", files={"file": ("audio.wav", wav, "audio/wav")},
                   data={"response_format": "verbose_json", "language": "auto", "detect_language": "true",
                         # contexte audio réduit à la phrase : ~4 fois plus rapide qu'une fenêtre de 30 s
                         "audio_ctx": str(final_ctx(wav))}, timeout=60)
    r.raise_for_status()
    probs = r.json().get("language_probabilities") or {}
    best = max(((k, v) for k, v in probs.items() if k in allowed), key=lambda x: x[1], default=(None, 0.0))
    tot = sum(float(probs.get(k) or 0) for k in allowed) or 1.0
    rel = {k: round(float(probs.get(k) or 0) / tot, 4) for k in allowed}
    return {"lang": best[0], "p": round(float(best[1]), 3), "probs": rel, "ms": round((time.perf_counter() - t0) * 1000)}


def tour_precis(wav: bytes, allowed: list[str], prompt: str | None = None, speech: float | None = None) -> dict:
    """Langue ET texte en un seul passage du modèle de dictée, plus grand et plus lent (~2,5 s), qui comprend une langue
    parlée avec accent. ecrit : langue dans laquelle il a écrit, None si ce n'est pas une des langues parlées."""
    if not _start():
        raise RuntimeError("La dictée n'est pas installée (Réglages → Voix).")
    t0 = time.perf_counter()
    r = httpx.post(f"http://127.0.0.1:{PORT}/inference", files={"file": ("audio.wav", wav, "audio/wav")},
                   data={"response_format": "verbose_json", "language": "auto", "temperature": "0", "temperature_inc": "0",
                         "no_timestamps": "true", "audio_ctx": str(min(1500, audio_ctx(wav) * 3 // 2)),
                         **({"prompt": prompt[-220:]} if prompt else {})}, timeout=60)
    r.raise_for_status()
    j = r.json()
    probs = j.get("language_probabilities") or {}
    tot = sum(float(probs.get(k) or 0) for k in allowed) or 1.0
    c, brut = clean_transcript(j, None, prompt, speech), max(probs, key=probs.get, default=None)
    from .tts import detect_lang
    lu = detect_lang(c["text"])   # il écrit parfois en anglais tout en croyant entendre du français : le texte l'emporte
    return {**c, "ecrit": lu if lu in allowed else brut if brut in allowed and not lu else None, "lu": lu if lu in allowed else None,
            "probs": {k: round(float(probs.get(k) or 0) / tot, 4) for k in allowed}, "model": "dictee",
            "seconds": round(max(0, len(wav) - 44) / 32000, 2), "ms": round((time.perf_counter() - t0) * 1000)}


def _warm(port: int) -> None:
    import io
    import wave
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000)
    try:
        httpx.post(f"http://127.0.0.1:{port}/inference", files={"file": ("w.wav", b.getvalue(), "audio/wav")},
                   data={"response_format": "json", "language": "fr", "audio_ctx": "128"}, timeout=60)
    except httpx.HTTPError:
        pass


def preload() -> bool:
    """Session vocale : démarre le whisper de conversation (sinon celui de dictée) et le fait tourner une fois à vide."""
    if _launch(True):
        _warm(CONV_PORT)
        return True
    if not _start():
        return False
    _warm(PORT)
    return True


def running() -> bool:
    return bool((_conv and _conv.poll() is None) or (_proc and _proc.poll() is None))


def stop_conv() -> None:
    """Fin de session vocale : le whisper de conversation libère la mémoire."""
    global _conv
    if _conv and _conv.poll() is None:
        _conv.terminate()
    _conv = None


def stop() -> None:
    stop_conv()
    if _proc and _proc.poll() is None:
        _proc.terminate()
