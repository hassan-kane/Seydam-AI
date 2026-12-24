"""Kit Voix — lecture : voix neuronales locales Piper (ONNX), une voix par langue, installées à la demande.

Choix technique (voir README) :
- les voix Piper (modèles VITS, ~63 Mo, licence MIT pour le dépôt rhasspy/piper-voices ; jeux de données libres, voir VOICES)
  sont rapides sur processeur (une phrase courte se synthétise en ~0,1 à 0,3 s) et couvrent fr, en, es, de, it, pt ;
- l'inférence passe par onnxruntime (MIT) directement dans le processus Python : aucun exécutable téléchargé à lancer,
  donc rien que Smart App Control puisse bloquer ;
- les phonèmes viennent de polyg2p (Apache-2.0), sans aucun composant GPL : voir g2p/.

Les bibliothèques sont installées dans ~/.seydam-ai/engine/tts-py (pip --target), pas dans l'environnement de Seydam.
Pour les tests, SEYDAM_TTS_FAKE=1 remplace la synthèse par un son factice (aucun téléchargement).
"""
from __future__ import annotations

import io
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import wave
from pathlib import Path

from ..config import P, load, save
from ..util import NO_WINDOW, download
from . import g2p, voix_gpu

HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
DEPS = {"onnxruntime": "onnxruntime>=1.20", "polyg2p": f"polyg2p=={g2p.VERSION}"}  # dossier installé → paquet (version testée, figée)
# Une voix par langue : jeux de données compatibles avec un usage commercial (CC0, domaine public, CC-BY 4.0 avec mention).
VOICES = {
    "fr": {"id": "fr_FR-siwis-medium", "path": "fr/fr_FR/siwis/medium", "name": "Siwis (français)", "license": "CC-BY 4.0 (jeu SIWIS, mention requise)", "mb": 63},
    "en": {"id": "en_US-ljspeech-medium", "path": "en/en_US/ljspeech/medium", "name": "LJSpeech (anglais US)", "license": "domaine public (LJ Speech)", "mb": 63},
    "es": {"id": "es_ES-davefx-medium", "path": "es/es_ES/davefx/medium", "name": "Davefx (espagnol)", "license": "CC0", "mb": 63},
    "de": {"id": "de_DE-thorsten-medium", "path": "de/de_DE/thorsten/medium", "name": "Thorsten (allemand)", "license": "CC0", "mb": 63},
    "it": {"id": "it_IT-paola-medium", "path": "it/it_IT/paola/medium", "name": "Paola (italien)", "license": "CC0", "mb": 63},
    "pt": {"id": "pt_BR-faber-medium", "path": "pt/pt_BR/faber/medium", "name": "Faber (portugais BR)", "license": "CC0", "mb": 63},
    # pas de voix Piper arabe à licence libre : modèle multilingue sur la carte graphique (voir voix_gpu.py)
    "ar": {"id": "voxcpm2-ar", "name": "VoxCPM2 (arabe)", "license": "Apache-2.0", "mb": voix_gpu.MO, "gpu": True},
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
    return [k for k, v in VOICES.items() if (voix_gpu.installee() if v.get("gpu") else (d / f"{v['id']}.onnx").exists() and (d / f"{v['id']}.onnx.json").exists())]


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
    arabes, lettres = sum("\u0620" <= ch <= "\u06d3" for ch in text), sum(ch.isalpha() for ch in text)
    if arabes >= 2 and arabes > lettres * 0.4:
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
def _manquants() -> list[str]:
    d = deps_dir()
    ok = {"onnxruntime": (d / "onnxruntime").is_dir(), "polyg2p": (d / "polyg2p").is_dir() and (d / f"polyg2p-{g2p.VERSION}.dist-info").is_dir()}
    return [p for k, p in DEPS.items() if not ok[k]]


def deps_ok() -> bool:
    return fake() or not _manquants()


def install(langs: list[str] | None = None, on_progress=None) -> dict:
    """Installe le moteur (onnxruntime et polyg2p, ~25 Mo) puis les voix demandées (~63 Mo chacune)."""
    langs = [lang for lang in (langs or ["fr", "en"]) if lang in VOICES]
    manque = [] if fake() else _manquants()
    if manque:
        if on_progress:
            on_progress({"done": 0, "total": 0, "speed": 0, "label": "Moteur de voix (onnxruntime, polyg2p)"})
        deps_dir().mkdir(parents=True, exist_ok=True)
        # seulement ce qui manque : remplacer onnxruntime pendant qu'il est chargé échoue sous Windows
        # --no-deps : numpy est déjà là ; les autres dépendances d'onnxruntime ne servent qu'à ses outils
        # --only-binary : jamais de compilation ni de script d'installation
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-deps", "--upgrade", "--only-binary", ":all:",
                            "--target", str(deps_dir()), *manque], capture_output=True, text=True, creationflags=NO_WINDOW)
        if r.returncode:
            raise RuntimeError("Installation du moteur de voix impossible : " + (r.stderr or r.stdout)[-400:])
    if not fake() and not _manquants():
        for x in deps_dir().glob("espeakng_loader*"):  # ancien moteur de prononciation (GPL), plus utilisé
            shutil.rmtree(x, ignore_errors=True)
    for lang in langs:
        v = VOICES[lang]
        if v.get("gpu"):
            voix_gpu.installer(on_progress)
            continue
        for ext in (".onnx.json", ".onnx"):
            download(f"{HF}/{v['path']}/{v['id']}{ext}", voices_dir() / f"{v['id']}{ext}", f"Voix {v['name']}", on_progress)
    st = load()
    st["voice"]["tts"] = {"engine": "piper", "langs": installed_langs()}
    save(st)
    return status()


def remove(lang: str) -> None:
    v = VOICES.get(lang)
    if v and v.get("gpu"):
        _VOICE_CACHE.pop(lang, None)
        return voix_gpu.retirer()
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


def _raison() -> dict | None:
    """Pourquoi la voix sur carte graphique ne peut pas tourner ici (message et code, pour la traduction)."""
    from .. import errors
    why = voix_gpu.impossible()
    return errors.body(why) if why else None


def status() -> dict:
    inst = installed_langs() if deps_ok() else []
    return {"engine": "fake" if fake() else "piper", "ready": bool(inst), "deps": deps_ok(), "installed": inst,
            "voices": [{"lang": k, "id": v["id"], "name": v["name"], "license": v["license"], "mb": v["mb"], "installed": k in inst,
                        "why": _raison() if v.get("gpu") and not fake() else None}
                       for k, v in VOICES.items()],
            "loaded": sorted(_VOICE_CACHE)}


# ── Voix chargées (restent en mémoire tant que le mode vocal est ouvert) ────
def _import_path() -> None:
    d = str(deps_dir())
    if d not in sys.path:
        sys.path.insert(0, d)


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
        ph = g2p.phonemes(text, self.lang, (self.cfg.get("espeak") or {}).get("voice"))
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


class VoixGpu:
    """Voix calculée par la carte graphique (même interface que Voice)."""

    def __init__(self, lang: str):
        self.lang, self.id = lang, VOICES[lang]["id"]

    def synth(self, text: str, speed: float = 1.0):
        return voix_gpu.dire(text, speed)


class FakeVoice:
    """Synthétiseur factice pour les tests : un bip dont la durée suit la longueur du texte."""

    def __init__(self, lang: str):
        self.lang, self.id, self.rate = lang, f"fake-{lang}", 16000

    def synth(self, text: str, speed: float = 1.0):
        import numpy as np
        n = int(self.rate * min(4.0, 0.05 * len(text) / speed + 0.1))
        f = {"fr": 440, "en": 523, "es": 587, "de": 659, "it": 698, "pt": 784, "ar": 494}.get(self.lang, 400)
        t = np.arange(n) / self.rate
        return (np.sin(2 * math.pi * f * t) * 8000).astype(np.int16), self.rate


_VOICE_CACHE: dict[str, Voice | VoixGpu | FakeVoice] = {}
_load_lock = threading.Lock()


def get_voice(lang: str):
    v = _VOICE_CACHE.get(lang)
    if v:
        return v
    with _load_lock:
        if lang not in _VOICE_CACHE:
            _VOICE_CACHE[lang] = FakeVoice(lang) if fake() else VoixGpu(lang) if VOICES[lang].get("gpu") else Voice(lang)
        return _VOICE_CACHE[lang]


def preload(langs: list[str] | None = None) -> list[str]:
    """Charge les voix et la prononciation à l'avance : la première phrase ne paie pas le chargement."""
    done = []
    # une voix sur la carte graphique n'est chargée d'avance que si on la demande : elle prend plusieurs gigaoctets
    for lang in langs or [x for x in installed_langs() if not VOICES[x].get("gpu")]:
        if voice_for(lang):
            try:
                if VOICES[lang].get("gpu") and not fake():
                    voix_gpu.demarrer()
                    voix_gpu._reference()
                    done.append(lang)
                    continue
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
