"""Kit Voix — lecture : voix neuronales locales Piper (ONNX), une voix par langue, installées à la demande.

Choix technique (voir README) :
- les voix Piper (modèles VITS, ~63 Mo, licence MIT pour le dépôt rhasspy/piper-voices ; jeux de données libres, voir VOICES)
  sont rapides sur processeur (une phrase courte se synthétise en ~0,1 à 0,3 s) et couvrent fr, en, es, de, it, pt ;
- l'inférence passe par onnxruntime (MIT) directement dans le processus Python : aucun exécutable téléchargé à lancer,
  donc rien que Smart App Control puisse bloquer ;
- les phonèmes viennent d'espeak-ng (GPL-3.0, chargé dynamiquement depuis le paquet espeakng-loader, MIT), comme pour Piper.

Les bibliothèques sont installées dans ~/.seydam-ai/engine/tts-py (pip --target), pas dans l'environnement de Seydam.
Pour les tests, SEYDAM_TTS_FAKE=1 remplace la synthèse par un son factice (aucun téléchargement).
"""
from __future__ import annotations

import ctypes
import io
import math
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
import wave
from pathlib import Path

from ..config import P, load, save
from ..util import NO_WINDOW, download

HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
DEPS = ["onnxruntime>=1.20", "espeakng-loader>=0.2"]
# Une voix par langue : jeux de données compatibles avec un usage commercial (CC0, domaine public, CC-BY 4.0 avec mention).
VOICES = {
    "fr": {"id": "fr_FR-siwis-medium", "path": "fr/fr_FR/siwis/medium", "name": "Siwis (français)", "license": "CC-BY 4.0 (jeu SIWIS, mention requise)", "mb": 63},
    "en": {"id": "en_US-ljspeech-medium", "path": "en/en_US/ljspeech/medium", "name": "LJSpeech (anglais US)", "license": "domaine public (LJ Speech)", "mb": 63},
    "es": {"id": "es_ES-davefx-medium", "path": "es/es_ES/davefx/medium", "name": "Davefx (espagnol)", "license": "CC0", "mb": 63},
    "de": {"id": "de_DE-thorsten-medium", "path": "de/de_DE/thorsten/medium", "name": "Thorsten (allemand)", "license": "CC0", "mb": 63},
    "it": {"id": "it_IT-paola-medium", "path": "it/it_IT/paola/medium", "name": "Paola (italien)", "license": "CC0", "mb": 63},
    "pt": {"id": "pt_BR-faber-medium", "path": "pt/pt_BR/faber/medium", "name": "Faber (portugais BR)", "license": "CC0", "mb": 63},
}
LANG_NAMES = {"fr": "français", "en": "anglais", "es": "espagnol", "de": "allemand", "it": "italien", "pt": "portugais", "ar": "arabe"}


def deps_dir() -> Path:
    return P.engine / "tts-py"


def voices_dir() -> Path:
    return P.models / "voices"


def fake() -> bool:
    return os.environ.get("SEYDAM_TTS_FAKE") == "1"


# ── Langues et découpage ─────────────────────────────────────────────────────
def norm_lang(lang: str | None) -> str | None:
    """« fr-FR », « pt_BR », « French » → code court connu, sinon None."""
    if not lang:
        return None
    s = lang.strip().lower().replace("_", "-")
    full = {"french": "fr", "english": "en", "spanish": "es", "german": "de", "italian": "it", "portuguese": "pt", "arabic": "ar",
            "français": "fr", "anglais": "en", "espagnol": "es", "allemand": "de", "italien": "it", "portugais": "pt", "arabe": "ar"}
    s = full.get(s, s.split("-")[0])
    return s if re.fullmatch(r"[a-z]{2}", s) else None


def installed_langs() -> list[str]:
    if fake():
        return list(VOICES)
    d = voices_dir()
    return [k for k, v in VOICES.items() if (d / f"{v['id']}.onnx").exists() and (d / f"{v['id']}.onnx.json").exists()]


def voice_for(lang: str | None, available: list[str] | None = None) -> str | None:
    """Langue de la voix à utiliser pour une phrase : celle de la phrase si sa voix est installée, sinon None (repli : voix du système)."""
    available = installed_langs() if available is None else available
    lang = norm_lang(lang)
    return lang if lang in available else None


_WORDS = {
    "fr": "le la les des est et une un que qui pour pas vous je tu du au avec ce cette dans sur mais très tout être fait comme ont sont nous il elle c'est j'ai bonjour salut merci oui non comment aujourd'hui pourquoi",
    "en": "the and is are you to of in that it for what with this have be your do did we can was how about would like my me there they will i'm it's hello hi thanks yes today why",
    "es": "el los las es y una que por para con como pero muy usted yo está qué hay tiene también del soy estoy hola gracias hoy sí bien cómo",
    "de": "der die das und ist nicht ich du ein eine mit zu auf für sie wir auch sehr haben bin bist hallo danke heute ja gut wie",
    "it": "il gli è una che per non con sono questo della anche come più molto io sei ciao grazie oggi bene buongiorno",
    "pt": "o os as é e um uma que não com para você eu está muito também isso tem são obrigado olá obrigada hoje tudo",
}
_SETS = {k: set(v.split()) for k, v in _WORDS.items()}


def detect_lang(text: str) -> str | None:
    """Langue probable d'une phrase (mots courants + lettres propres) ; None si trop court ou ambigu."""
    if sum(1 for ch in text if "؀" <= ch <= "ۿ") > max(3, len(text) * 0.25):
        return "ar"
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", text.lower())
    if len(words) < 2:
        return None
    sc = {k: sum(1 for w in words if w in s) for k, s in _SETS.items()}
    if re.search(r"[éèêàçùœ]", text, re.I):
        sc["fr"] += 1.5
    if re.search(r"[ñ¿¡]", text, re.I):
        sc["es"] += 2
    if re.search(r"[äöüß]", text, re.I):
        sc["de"] += 2
    if re.search(r"[ãõ]|ção\b", text, re.I):
        sc["pt"] += 2
    (a, va), (_, vb) = sorted(sc.items(), key=lambda x: -x[1])[:2]
    return a if va >= 1.5 and va >= vb * 1.4 else None


_ABBR = re.compile(r"\b(M|Mme|Mlle|Dr|Pr|St|Mr|Mrs|Ms|etc|ex|cf|p|vs|Sr|Sra)\.$", re.I)


def split_sentences(text: str, min_len: int = 2) -> tuple[list[str], str]:
    """Découpe un texte qui arrive en flux en phrases complètes à lire ; renvoie (phrases, reste non terminé).
    Une phrase se termine par . ! ? … (ou ; :) suivi d'un espace, ou par un saut de ligne. Les nombres (3.5) et
    abréviations courantes (M., Dr.) ne coupent pas."""
    out, start = [], 0
    for m in re.finditer(r"([.!?…;:]+)(?=\s)|\n+", text):
        end = m.end()
        piece = text[start:end]
        if m.group(1) and m.group(1) == "." and _ABBR.search(piece.rstrip()):
            continue
        s = piece.strip()
        if len(re.sub(r"[\W_]+", "", s)) >= min_len:
            out.append(s)
            start = end
        elif s and not re.search(r"\w", s):
            start = end  # ponctuation seule
    return out, text[start:]


def clean_for_speech(text: str) -> str:
    """Retire ce qui ne se lit pas : markdown, liens, notes d'apprentissage, émojis."""
    t = re.sub(r"<note>.*?(</note>|$)", " ", text, flags=re.S | re.I)
    t = re.sub(r"<think>.*?(</think>|$)", " ", t, flags=re.S)
    t = re.sub(r"```.*?(```|$)", " ", t, flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\[\d+\]", "", t)
    t = re.sub(r"[*_`#>|~]+", "", t)
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = "".join(ch for ch in t if not (unicodedata.category(ch) in ("So", "Cs") or 0x1F000 <= ord(ch) <= 0x1FAFF))
    return re.sub(r"\s+", " ", t).strip()


# ── Installation ─────────────────────────────────────────────────────────────
def deps_ok() -> bool:
    if fake():
        return True
    d = deps_dir()
    return (d / "onnxruntime").is_dir() and (d / "espeakng_loader").is_dir()


def install(langs: list[str] | None = None, on_progress=None) -> dict:
    """Installe le moteur (onnxruntime + espeak-ng, ~25 Mo) puis les voix demandées (~63 Mo chacune)."""
    langs = [lang for lang in (langs or ["fr", "en"]) if lang in VOICES]
    if not deps_ok():
        if on_progress:
            on_progress({"done": 0, "total": 0, "speed": 0, "label": "Moteur de voix (onnxruntime, espeak-ng)"})
        deps_dir().mkdir(parents=True, exist_ok=True)
        # --no-deps : numpy est déjà là ; les autres dépendances d'onnxruntime ne servent qu'à ses outils
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-deps", "--upgrade",
                            "--target", str(deps_dir()), *DEPS], capture_output=True, text=True, creationflags=NO_WINDOW)
        if r.returncode:
            raise RuntimeError("Installation du moteur de voix impossible : " + (r.stderr or r.stdout)[-400:])
    for lang in langs:
        v = VOICES[lang]
        for ext in (".onnx.json", ".onnx"):
            download(f"{HF}/{v['path']}/{v['id']}{ext}", voices_dir() / f"{v['id']}{ext}", f"Voix {v['name']}", on_progress)
    st = load()
    st["voice"]["tts"] = {"engine": "piper", "langs": installed_langs()}
    save(st)
    return status()


def remove(lang: str) -> None:
    v = VOICES.get(lang)
    if v:
        _VOICE_CACHE.pop(lang, None)  # libère la session ONNX avant d'effacer le fichier (Windows le verrouille)
        import gc
        gc.collect()
        for ext in (".onnx", ".onnx.json"):
            for i in range(10):
                try:
                    (voices_dir() / f"{v['id']}{ext}").unlink(missing_ok=True)
                    break
                except PermissionError:  # fichier encore ouvert (antivirus, lecture en cours) : on réessaie un instant
                    if i == 9:
                        raise RuntimeError("Voix en cours d'utilisation : réessaie dans un instant.") from None
                    time.sleep(0.2)


def status() -> dict:
    inst = installed_langs() if deps_ok() else []
    return {"engine": "fake" if fake() else "piper", "ready": bool(inst), "deps": deps_ok(), "installed": inst,
            "voices": [{"lang": k, "id": v["id"], "name": v["name"], "license": v["license"], "mb": v["mb"], "installed": k in inst}
                       for k, v in VOICES.items()],
            "loaded": sorted(_VOICE_CACHE)}


# ── Phonèmes (espeak-ng) ─────────────────────────────────────────────────────
_espeak = None
_espeak_lock = threading.Lock()


def _import_path() -> None:
    d = str(deps_dir())
    if d not in sys.path:
        sys.path.insert(0, d)


def _espeak_lib():
    global _espeak
    if _espeak is None:
        _import_path()
        import espeakng_loader
        lib = ctypes.cdll.LoadLibrary(espeakng_loader.get_library_path())
        lib.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        lib.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
        lib.espeak_TextToPhonemes.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int, ctypes.c_int]
        lib.espeak_TextToPhonemes.restype = ctypes.c_char_p
        if lib.espeak_Initialize(2, 0, str(espeakng_loader.get_data_path()).encode(), 0) < 0:  # AUDIO_OUTPUT_SYNCHRONOUS
            raise RuntimeError("espeak-ng n'a pas pu démarrer.")
        _espeak = lib
    return _espeak


def phonemize(text: str, espeak_voice: str) -> str:
    """Phonèmes IPA d'une phrase, ponctuation gardée entre les propositions (comme Piper)."""
    lib = _espeak_lib()
    out = []
    with _espeak_lock:
        if lib.espeak_SetVoiceByName(espeak_voice.encode()) != 0:
            raise RuntimeError(f"Voix espeak-ng « {espeak_voice} » introuvable.")
        for part, punct in re.findall(r"([^,;:.!?…]+)([,;:.!?…]*)", text):
            if not part.strip():
                continue
            buf = ctypes.create_string_buffer(part.strip().encode("utf-8"))
            ptr = ctypes.c_void_p(ctypes.addressof(buf))
            ph = []
            while ptr.value:
                r = lib.espeak_TextToPhonemes(ctypes.byref(ptr), 1, 0x02)  # espeakCHARS_UTF8, espeakPHONEMES_IPA
                if r:
                    ph.append(r.decode("utf-8", "replace"))
            s = re.sub(r"\([a-z-]+\)", "", " ".join(ph)).strip()  # marqueurs de changement de langue « (en) »
            p = (punct or "")[:1].replace("…", ".").replace(";", ",").replace(":", ",")
            out.append(s + p)
    return " ".join(out)


# ── Voix chargées (restent en mémoire tant que le mode vocal est ouvert) ────
class Voice:
    def __init__(self, lang: str):
        import json
        _import_path()
        import onnxruntime as ort
        v = VOICES[lang]
        self.lang, self.id = lang, v["id"]
        self.cfg = json.loads((voices_dir() / f"{v['id']}.onnx.json").read_text(encoding="utf-8"))
        self.rate = int(self.cfg["audio"]["sample_rate"])
        self.map = self.cfg["phoneme_id_map"]
        o = ort.SessionOptions()
        o.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 4) // 2))
        o.inter_op_num_threads = 1
        self.sess = ort.InferenceSession(str(voices_dir() / f"{v['id']}.onnx"), sess_options=o, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}

    def ids(self, phonemes: str) -> list[int]:
        m, out = self.map, list(self.map["^"]) + list(self.map["_"])
        for ch in unicodedata.normalize("NFD", phonemes):
            if ch in m:
                out += m[ch] + m["_"]
        return out + list(m["$"])

    def synth(self, text: str, speed: float = 1.0):
        import numpy as np
        inf = self.cfg.get("inference") or {}
        ph = phonemize(text, (self.cfg.get("espeak") or {}).get("voice") or self.lang)
        ids = self.ids(ph)
        feed = {"input": np.array([ids], dtype=np.int64), "input_lengths": np.array([len(ids)], dtype=np.int64),
                "scales": np.array([inf.get("noise_scale", 0.667), inf.get("length_scale", 1.0) / max(0.5, min(2.0, speed)),
                                    inf.get("noise_w", 0.8)], dtype=np.float32)}
        if "sid" in self.inputs:
            feed["sid"] = np.array([0], dtype=np.int64)
        audio = self.sess.run(None, feed)[0].squeeze()
        peak = float(np.max(np.abs(audio))) if audio.size else 0
        if peak > 0:
            audio = audio * min(0.95 / peak, 4.0)
        return (np.clip(audio, -1, 1) * 32767).astype(np.int16), self.rate


class FakeVoice:
    """Synthétiseur factice pour les tests : un bip dont la durée suit la longueur du texte."""

    def __init__(self, lang: str):
        self.lang, self.id, self.rate = lang, f"fake-{lang}", 16000

    def synth(self, text: str, speed: float = 1.0):
        import numpy as np
        n = int(self.rate * min(4.0, 0.05 * len(text) / speed + 0.1))
        f = {"fr": 440, "en": 523, "es": 587, "de": 659, "it": 698, "pt": 784}.get(self.lang, 400)
        t = np.arange(n) / self.rate
        return (np.sin(2 * math.pi * f * t) * 8000).astype(np.int16), self.rate


_VOICE_CACHE: dict[str, Voice | FakeVoice] = {}
_load_lock = threading.Lock()


def get_voice(lang: str):
    v = _VOICE_CACHE.get(lang)
    if v:
        return v
    with _load_lock:
        if lang not in _VOICE_CACHE:
            _VOICE_CACHE[lang] = FakeVoice(lang) if fake() else Voice(lang)
        return _VOICE_CACHE[lang]


def preload(langs: list[str] | None = None) -> list[str]:
    """Charge les voix (et espeak-ng) à l'avance : la première phrase ne paie pas le chargement."""
    done = []
    for lang in langs or installed_langs():
        if voice_for(lang):
            try:
                v = get_voice(lang)
                v.synth("ok")  # premier passage : onnxruntime alloue ses tampons
                done.append(lang)
            except Exception:  # noqa: BLE001 - une voix abîmée ne doit pas empêcher les autres
                pass
    return done


def unload() -> None:
    _VOICE_CACHE.clear()


def to_wav(pcm, rate: int) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return b.getvalue()


def speak(text: str, lang: str | None = None, speed: float = 1.0) -> dict:
    """Synthétise une phrase : {wav, lang, voice, ms}. Langue : celle demandée, sinon détectée, sinon la première installée."""
    say = clean_for_speech(text)
    if not say:
        raise ValueError("Rien à lire.")
    avail = installed_langs() if deps_ok() else []
    if not avail:
        raise RuntimeError("Aucune voix neuronale installée (Réglages → Voix).")
    if lang:  # langue demandée : sa voix, ou rien (le navigateur prend alors une voix du système qui a le bon accent)
        lang = voice_for(lang, avail)
    else:
        guess = norm_lang(detect_lang(say))
        lang = voice_for(guess, avail) or (None if guess else ("fr" if "fr" in avail else avail[0]))
    if not lang:
        raise LookupError("Pas de voix installée pour cette langue.")
    t0 = time.perf_counter()
    v = get_voice(lang)
    pcm, rate = v.synth(say, speed)
    return {"wav": to_wav(pcm, rate), "lang": lang, "voice": v.id, "ms": round((time.perf_counter() - t0) * 1000), "seconds": round(len(pcm) / rate, 2)}
