"""Aide à la prononciation : la personne lit une phrase connue, Seydam compare les sons attendus à ceux entendus.

- Modèle : wav2vec2-lv-60-espeak-cv-ft (Meta, Apache-2.0), qui transcrit des sons et non des mots ; version ONNX int8, ~318 Mo,
  sur le processeur avec l'onnxruntime des voix. L'enregistrement est analysé sur la machine et n'est jamais gardé.
- Méthode : pour chaque son attendu, on cherche si un autre son (ou son absence) explique nettement mieux ce qui a été dit.
- La voix de Seydam lit la même phrase : ce que le modèle y juge faux vient de lui, pas de la personne, et ne compte pas.
- Mesuré sur 240 phrases d'apprenants chinois de l'anglais notées par des experts (speechocean762) : AUC 0,915. À ce seuil, sur
  71 remarques faites à des lecteurs faibles, 79 % étaient fondées ; 5 bonnes phrases sur 55 en ont reçu une à tort. D'où deux pistes au plus par phrase, à vérifier à l'oreille, et jamais de note.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import threading
import unicodedata
import wave
from functools import lru_cache

from ..config import P
from ..util import download
from . import g2p, tts

DEPOT = "https://huggingface.co/onnx-community/wav2vec2-lv-60-espeak-cv-ft-ONNX/resolve/c69750f5043e5e1f8a71ab95dd3b98338c280c92"
EMPREINTE = "74174710e34035bbb7f611601d016c32fc575de7a6f53b1078107dc10a84e7ae"
MO = 318
SEUIL, SEUIL_SANS_VOIX, SEUIL_VOIX, AUTRE = -6.0, -8.0, -2.0, -5.3
MAX_S = 20
# sons de chaque langue, avec un mot qui sert d'exemple (sans mot : la lettre suffit)
SONS = {
    "en": {"θ": "think", "ð": "this", "s": "see", "z": "zoo", "ʃ": "ship", "ʒ": "vision", "tʃ": "chair", "dʒ": "job", "ŋ": "sing", "ɹ": "red", "w": "we", "j": "yes", "h": "house", "v": "very", "f": "", "p": "", "b": "", "t": "", "d": "",
           "k": "", "ɡ": "", "m": "", "n": "", "l": "", "iː": "sheep", "ɪ": "ship", "ɛ": "bed", "æ": "cat", "ɑː": "father", "ʌ": "cup", "ɔː": "door", "ʊ": "book", "uː": "food", "ɜː": "bird", "ə": "about", "eɪ": "day", "aɪ": "my",
           "ɔɪ": "boy", "aʊ": "now", "oʊ": "go", "ʁ": "", "r": "", "y": ""},
    "fr": {"y": "rue", "u": "roue", "i": "lit", "e": "été", "ɛ": "mère", "ø": "feu", "œ": "peur", "o": "eau", "ɔ": "porte", "a": "chat", "ə": "petit", "ɛ̃": "pain", "ɑ̃": "vent", "ɔ̃": "bon", "ʁ": "rat", "ʒ": "jour", "ʃ": "chat",
           "ɲ": "montagne", "ɥ": "nuit", "j": "yeux", "w": "oui", "s": "", "z": "zéro", "p": "", "b": "", "t": "", "d": "", "k": "", "ɡ": "", "f": "", "v": "", "m": "", "n": "", "l": "", "ŋ": "", "ɹ": "", "r": "", "h": ""},
    "es": {"r": "perro", "ɾ": "pero", "x": "jamón", "θ": "zapato", "ɲ": "niño", "ʎ": "calle", "tʃ": "chico", "a": "", "e": "", "i": "", "o": "", "u": "", "p": "", "b": "", "t": "", "d": "", "k": "", "ɡ": "", "f": "", "s": "", "m": "",
           "n": "", "l": "", "w": "", "j": "", "v": "", "z": "", "ʃ": "", "h": "", "ʁ": "", "ɹ": "", "y": ""},
    "de": {"ç": "ich", "x": "Buch", "yː": "Bücher", "ʏ": "fünf", "øː": "schön", "œ": "können", "ts": "zwei", "ʃ": "Schule", "ʁ": "rot", "z": "Sonne", "ŋ": "singen", "iː": "sie", "ɪ": "bitte", "eː": "gehen", "ɛ": "Bett", "aː": "Vater",
           "a": "Mann", "oː": "rot", "ɔ": "offen", "uː": "gut", "ʊ": "und", "ə": "bitte", "aɪ": "mein", "aʊ": "Haus", "ɔø": "neu", "h": "Haus", "p": "", "b": "", "t": "", "d": "", "k": "", "ɡ": "", "f": "", "v": "", "s": "", "m": "", "n": "",
           "l": "", "j": "", "r": "", "ɹ": "", "w": ""},
    "it": {"r": "carro", "ʎ": "famiglia", "ɲ": "gnocchi", "tʃ": "ciao", "dʒ": "gelato", "ts": "pizza", "ʃ": "pesce", "a": "", "e": "", "ɛ": "bello", "i": "", "o": "", "ɔ": "porta", "u": "", "p": "", "b": "", "t": "", "d": "", "k": "",
           "ɡ": "", "f": "", "v": "", "s": "", "z": "", "m": "", "n": "", "l": "", "j": "", "w": "", "ʁ": "", "ɹ": "", "y": ""},
    "pt": {"ʎ": "filho", "ɲ": "vinho", "ʒ": "já", "ʃ": "chuva", "ɾ": "caro", "x": "carro", "a": "", "ɐ": "", "e": "", "ɛ": "café", "i": "", "o": "", "ɔ": "avó", "u": "", "p": "", "b": "", "t": "", "d": "", "k": "", "ɡ": "", "f": "", "v": "",
           "s": "", "z": "", "m": "", "n": "", "l": "", "j": "", "w": "", "tʃ": "tia", "dʒ": "dia", "ʁ": "", "r": "", "ɹ": "", "y": "", "h": ""},
}
# notations voisines ou variantes admises : passer de l'une à l'autre n'est pas une faute
_PAREILS = [set(x.split()) for x in ("ɑː ɔː ɒ ɔ ɑ ɑːɹ ɔːɹ oːɹ", "ʌ ə ɐ ᵻ", "ɚ ɜː ɹ ə", "t d ɾ ʔ", "uː u ʊ", "iː i", "ɪ ᵻ ə", "ɛɹ ɛ eɹ", "ɪɹ ɪ iə", "l əl ɫ", "h x", "ɛ e eː ɛː", "o ɔ oː", "a aː ɐ", "y yː ʏ", "ø øː œ ə", "ɛ̃ œ̃", "ɛ æ")]
_PAREILS_SAUF = {"fr": [{"t", "d"}, {"h", "x"}], "es": [{"t", "d"}], "it": [{"t", "d"}], "de": [{"t", "d"}, {"h", "x"}], "pt": [{"t", "d"}]}
_NEUTRES = {"ə", "ɚ", "ɐ", "ᵻ", "əl", "ʔ"}    # voyelles réduites : trop variables pour en dire quelque chose
_verrou = threading.Lock()


def dossier():
    return P.models / "prononciation"


def pret() -> bool:
    return tts.fake() or ((dossier() / "model_int8.onnx").exists() and (dossier() / "vocab.json").exists() and tts.deps_ok())


def installer(on_progress=None) -> None:
    if not tts.deps_ok():
        tts.install([], on_progress)
    download(f"{DEPOT}/vocab.json", dossier() / "vocab.json", "Aide à la prononciation", on_progress)
    f = dossier() / "model_int8.onnx"
    download(f"{DEPOT}/onnx/model_int8.onnx", f, "Aide à la prononciation", on_progress)
    with open(f, "rb") as x:
        if hashlib.file_digest(x, "sha256").hexdigest() != EMPREINTE:
            x.close()
            f.unlink()
            raise RuntimeError("Le fichier reçu n'est pas celui attendu : réessaie.")


def retirer() -> None:
    from . import onnx_proc
    onnx_proc.oublier()
    for n in ("model_int8.onnx", "vocab.json"):
        (dossier() / n).unlink(missing_ok=True)
    _reference.cache_clear()


# ── Sons d'une phrase ─────────────────────────────────────────────────────────
@lru_cache(1)
def _vocabulaire() -> tuple[dict, list]:
    v = json.loads((dossier() / "vocab.json").read_text(encoding="utf-8"))
    return v, sorted((k for k, i in v.items() if i > 3 and not re.search(r"[\d.?]", k)), key=len, reverse=True)


def _decouper(ph: str) -> list[list[str]]:
    """Phonèmes d'une phrase → sons connus du modèle, mot par mot."""
    _v, jetons = _vocabulaire()
    out = []
    for mot in re.sub(r"[ˈˌ.,;:!?…«»\"“”()\-]", "", unicodedata.normalize("NFC", ph)).split():
        i, sons = 0, []
        while i < len(mot):
            t = next((t for t in jetons if mot.startswith(t, i)), None)
            if t:
                sons.append(t)
            i += len(t) if t else 1
        out.append(sons)
    return out


def attendus(phrase: str, lang: str) -> list[tuple[str, list[str]]]:
    tts._import_path()
    voix = "en-us" if lang == "en" else None
    mots = [m for m in phrase.split() if re.search(r"\w", m)]
    sons = [s for s in _decouper(g2p.phonemes(phrase, lang, voix)) if s]
    if len(sons) != len(mots):   # nombres, abréviations : mot par mot
        sons = [sum(_decouper(g2p.phonemes(m, lang, voix)), []) for m in mots]
    return [(m, s) for m, s in zip(mots, sons)]


# ── Écoute ────────────────────────────────────────────────────────────────────
def _onde(wav: bytes):
    import numpy as np
    with wave.open(io.BytesIO(wav)) as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise ValueError("Enregistrement illisible.")
        r, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    if r != 16000:
        x = np.interp(np.linspace(0, len(x) - 1, int(len(x) * 16000 / r)), np.arange(len(x)), x)
    return x


def _probabilites(x):
    import numpy as np

    from .onnx_proc import Session
    x = np.concatenate([x, np.zeros(4800)]).astype(np.float32)      # le dernier son a besoin d'un peu de silence après lui
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
    s = Session(dossier() / "model_int8.onnx", max(1, min(6, (os.cpu_count() or 4) // 2)))
    z = s.run(None, {next(iter(s.entrees)): x[None].astype(np.float32)})[0][0]
    z = z - z.max(1, keepdims=True)
    return z - np.log(np.exp(z).sum(1, keepdims=True))


def _ctc(lp, suites: list[list[int]]):
    """log P(suite | son entendu) pour tout un lot de suites (algorithme avant de la CTC, blanc = 0)."""
    import numpy as np
    n, etats = len(suites), 2 * max(map(len, suites)) + 1
    ext, lon = np.zeros((n, etats), int), np.array([len(s) for s in suites])
    for b, s in enumerate(suites):
        ext[b, 1:2 * len(s):2] = s
    saute = np.zeros((n, etats), bool)
    saute[:, 2:] = (ext[:, 2:] != 0) & (ext[:, 2:] != ext[:, :-2])
    a = np.full((n, etats), -1e9)
    a[:, 0], a[:, 1] = lp[0, 0], lp[0, ext[:, 1]]
    for t in range(1, len(lp)):
        p1, p2 = np.full_like(a, -1e9), np.full_like(a, -1e9)
        p1[:, 1:], p2[:, 2:] = a[:, :-1], a[:, :-2]
        p2[~saute] = -1e9
        a = np.logaddexp(np.logaddexp(a, p1), p2) + lp[t, ext]
    r = np.arange(n)
    return np.logaddexp(a[r, 2 * lon], a[r, np.maximum(2 * lon - 1, 0)])


def _pareils(p: str, lang: str) -> set[str]:
    return {p}.union(*[e for e in _PAREILS if p in e and not any(x <= e for x in _PAREILS_SAUF.get(lang, []))])


def _ecarts(lp, sons: list[str], lang: str) -> list[tuple[float, str]]:
    """Pour chaque son attendu : (écart, son qui expliquerait le mieux l'enregistrement ; « » s'il manque). Négatif : un autre son convient mieux."""
    import numpy as np
    v, _j = _vocabulaire()
    suite = [v[p] for p in sons]
    lot, qui = [suite], [(-1, "", True)]
    for i, p in enumerate(sons):
        memes = _pareils(p, lang)
        for q in {*SONS[lang], *memes}:
            if q != p and q in v:
                lot.append([*suite[:i], v[q], *suite[i + 1:]])
                qui.append((i, q, q in memes))
        if len(sons) > 1:
            lot.append(suite[:i] + suite[i + 1:])
            qui.append((i, "", False))
    sc, out = _ctc(lp, lot), []
    for i in range(len(sons)):
        bon = max([sc[0]] + [sc[j] for j, q in enumerate(qui) if q[0] == i and q[2]])
        autres = [j for j, q in enumerate(qui) if q[0] == i and not q[2]]
        j = autres[int(np.argmax(sc[autres]))]
        out.append((float(bon - sc[j]), qui[j][1]))
    return out


def _entendu(lp) -> list[str]:
    v, _j = _vocabulaire()
    inv, out, avant = {i: k for k, i in v.items()}, [], 0
    for i in lp.argmax(1):
        if i != avant and i > 3:
            out.append(inv[int(i)])
        avant = i
    return out


def _vraisemblance(lp, sons: list[str]) -> float:
    """Combien la phrase attendue explique moins bien le son que la meilleure lecture libre, par son. Une autre phrase : sous -5,3 environ."""
    v, _j = _vocabulaire()
    s = _ctc(lp, [[v[p] for p in sons], [v[p] for p in _entendu(lp)] or [4]])
    return float(s[0] - s[1]) / len(sons)


@lru_cache(64)
def _reference(phrase: str, lang: str) -> tuple | None:
    """Les mêmes écarts, sur la voix de Seydam : les défauts du modèle ou de la notation."""
    if lang not in tts.installed_langs():
        return None
    sons = [s for _m, l in attendus(phrase, lang) for s in l]
    return tuple(x for x, _q in _ecarts(_probabilites(_onde(tts.speak(phrase, lang)["wav"])), sons, lang))


def analyser(wav: bytes, phrase: str, lang: str) -> dict:
    """→ {"etat": "ok"|"silence"|"autre", "mots": [{"mot", "doute"}], "pistes": [{"mot", "attendu", "exemple", "entendu", "exempleEntendu"}]}"""
    import numpy as np
    phrase = re.sub(r"\s+", " ", phrase).strip()[:200]
    if lang not in SONS:
        raise ValueError("Cette langue n'est pas encore proposée pour la prononciation.")
    x = _onde(wav)[:MAX_S * 16000]
    mots = attendus(phrase, lang)
    sons = [(k, s) for k, (_m, l) in enumerate(mots) for s in l]
    if not sons:
        raise ValueError("Écris d'abord une phrase à prononcer.")
    vide = {"mots": [{"mot": m, "doute": False} for m, _s in mots], "pistes": []}
    if len(x) < 4000 or float(np.sqrt(np.mean(x ** 2))) < 0.002:
        return {"etat": "silence", **vide}
    with _verrou:   # une analyse à la fois : elle occupe la moitié du processeur
        lp = _probabilites(x)
        seuls = [s for _k, s in sons]
        if len(lp) < len(seuls) or _vraisemblance(lp, seuls) < AUTRE:
            return {"etat": "autre", **vide}
        ref, ecarts = _reference(phrase, lang), _ecarts(lp, seuls, lang)
    seuil = SEUIL if ref else SEUIL_SANS_VOIX
    pistes, pris = [], set()
    for i in sorted(range(len(sons)), key=lambda i: ecarts[i][0]):
        k, p = sons[i]
        if ecarts[i][0] >= seuil or len(pistes) == 2:
            break
        if p in _NEUTRES or k in pris or (ref and ref[i] < SEUIL_VOIX):
            continue
        q = ecarts[i][1]
        pris.add(k)
        pistes.append({"mot": re.sub(r"^\W+|\W+$", "", mots[k][0]), "attendu": p, "exemple": SONS[lang].get(p, ""), "entendu": q, "exempleEntendu": SONS[lang].get(q, "")})
    return {"etat": "ok", "mots": [{"mot": m, "doute": k in pris} for k, (m, _s) in enumerate(mots)], "pistes": pistes}


def phrases(texte: str, lang: str) -> list[str]:
    """Expressions de la langue apprise citées dans une leçon : entre guillemets, en gras ou en italique."""
    out = []
    for m in re.finditer(r"«\s*([^«»\n]{3,90}?)\s*»|“([^”\n]{3,90})”|\"([^\"\n]{3,90})\"|\*\*([^*\n]{3,90})\*\*|(?<!\*)\*([^*\n]{3,90})\*(?!\*)", texte):
        t = re.sub(r"[*_`]", "", next(g for g in m.groups() if g)).strip()
        if len(t.split()) >= 2 and tts.detect_lang(t) == lang and t not in out:
            out.append(t)
    return out[:12]
