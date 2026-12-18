"""Prononciation : texte → phonèmes (alphabet phonétique attendu par les voix Piper), sans composant GPL.

- polyg2p (Apache-2.0) écrit les mêmes symboles qu'espeak-ng, avec lesquels les voix ont été entraînées ;
- son paquet publié ne contient pas le dictionnaire anglais : il est fourni ici (voir LICENCES.txt) ;
- la voix anglaise a été entraînée avec une prononciation britannique, alors que polyg2p écrit de l'américain : « britannique »
  convertit les symboles. Sans cette conversion, deux fois plus de mots sont mal compris (mesure : docs/voix-prononciation.md)."""
from __future__ import annotations

import re
import threading
import unicodedata
from pathlib import Path

VERSION = "0.1.0"
DONNEES = Path(__file__).parent
_LIGATURES = str.maketrans({"ʧ": "tʃ", "ʤ": "dʒ", "ʣ": "dz", "ʦ": "ts", "…": "."})  # les voix attendent deux symboles
_moteurs: dict[str, object] = {}
_lock = threading.Lock()

_MILLIERS = re.compile(r"(?<![\d.,])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)")  # « 1 250 » se lirait « un, deux cent cinquante »
_V = "aeiouɐɑɒɔəɛɜɪʊʌæᵻ"
_AVANT_VOYELLE, _SINON = f"(?=[ˈˌ]?[{_V}])", f"(?![ˈˌ]?[{_V}])"
_BRITANNIQUE = [(re.compile(a), b) for a, b in (
    ("ɾ", "t"), ("oʊ", "əʊ"), ("ᵻ", "ɪ"), ("æ", "a"),
    ("[ɚɝ]" + _AVANT_VOYELLE, "əɹ"), ("ɚ", "ə"), ("ɝ", "ɜː"), ("ɜːɹ" + _SINON, "ɜː"),
    ("[ɔo]ːɹ" + _SINON, "ɔː"), ("ɪɹ" + _SINON, "iə"), ("ɛɹ" + _SINON, "eə"), ("ʊɹ" + _SINON, "ʊə"),
    ("ɑː(?!ɹ)|ɑː(?=ɹ[ˈˌ]?[" + _V + "])", "ɒ"), ("ɑːɹ", "ɑː"), ("ɔː(?=[ŋfsθ])", "ɒ"))]


def britannique(ph: str) -> str:
    for rx, b in _BRITANNIQUE:
        ph = rx.sub(b, ph)
    return ph


def _moteur(lang: str):
    k = "en" if lang == "en" else "autres"
    with _lock:
        if k not in _moteurs:
            from polyg2p import Phonemizer
            _moteurs[k] = Phonemizer(data_dir=str(DONNEES)) if k == "en" else Phonemizer()  # le dossier remplace les données intégrées
        return _moteurs[k]


def phonemes(texte: str, lang: str, voix: str | None = None) -> str:
    """Phonèmes d'une phrase, ponctuation gardée. `voix` : prononciation attendue par la voix (« en », « en-us »…)."""
    texte = _MILLIERS.sub(lambda m: re.sub(r"\s", "", m.group()), texte)
    ph = unicodedata.normalize("NFD", _moteur(lang)(texte, lang)).translate(_LIGATURES)
    return britannique(ph) if lang == "en" and (voix or "en") != "en-us" else ph
