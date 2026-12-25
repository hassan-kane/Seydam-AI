"""« Dis Seydam » : reconnaît l'appel au début d'une courte phrase, avec la dictée déjà installée (aucun autre modèle).

Seydam n'existe dans aucun dictionnaire : seule, la dictée entend « Satan » ou « ces dents ». Un indice de vocabulaire suffit à la
corriger, mais il lui fait aussi entendre « Seydam » dans « ces dames » ; d'où le petit mot exigé devant (« Dis », « Hey »…).
Mesuré avec les voix de Seydam, de 0,85 à 1,3 fois la vitesse normale : « Dis Seydam » reconnu à chaque fois, aucun appel à tort sur 68 phrases pièges.
Ce qui est entendu sans appel n'est ni renvoyé, ni gardé, ni écrit dans un journal.
"""
from __future__ import annotations

import re
import unicodedata

from .kits import vad, voice

OCTETS_MAX = 400_000        # douze secondes ; la page en envoie six
INDICE = "Dis Seydam. Seydam, ouvre le Studio."
# la dictée colle souvent les deux mots : « Disseidam », « Hayseydam »
_APPEL = re.compile(r"^\W*(?:dis+|di|he+|hey+|hay(?:se)?|hei|eh|ok(?:ay)?|ope|oca?|oye|ola|hola|ehi|ei|hallo|hello|salut|bonjour|ciao)[\s,.!'’-]*"
                    r"[sc][eaiy]{1,3}d[ae]m\b[\s,.!?;:…-]*", re.I)


def reconnaitre(texte: str) -> str | None:
    """Ce qui suit l'appel (« » si rien), ou None si Seydam n'est pas appelé."""
    nu = "".join(unicodedata.normalize("NFD", ch)[0] for ch in texte)     # sans accents, même longueur
    m = _APPEL.match(nu)
    return texte[m.end():].strip() if m else None


def ecouter(wav: bytes, lang: str) -> str | None:
    v = vad.analyse(wav)
    if not v["ok"]:
        return None
    r = voice.transcribe_turn(v["trimmed"], lang if lang in ("fr", "en") else "en", INDICE, True, True, v["speech"])
    return reconnaitre(r.get("text") or "")
