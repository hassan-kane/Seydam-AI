"""Mode conversation vocale : consignes données au modèle (réponses orales courtes, langue du tour, apprentissage d'une langue).

Réglages reçus du navigateur (settings) :
- voice : True en mode conversation ;
- voiceLang : langue détectée par whisper pour ce tour (ou fixée par l'utilisateur), code court « fr », « en »… ;
- voiceLangFixed : True si l'utilisateur a imposé la langue ;
- learn : {lang, level, native, review: {words: [...], errors: [...]}} pour le mode « Apprendre une langue ».
"""
from __future__ import annotations

import re

LANGS = {"fr": ("français", "French"), "en": ("anglais", "English"), "es": ("espagnol", "Spanish"), "de": ("allemand", "German"),
         "it": ("italien", "Italian"), "pt": ("portugais", "Portuguese"), "ar": ("arabe", "Arabic"), "nl": ("néerlandais", "Dutch")}
LEVELS = {
    "A1": "débutant : phrases très courtes au présent, mots du quotidien, parle lentement et simplement, répète si besoin",
    "A2": "élémentaire : phrases simples, présent, passé composé et futur proche, vocabulaire courant",
    "B1": "intermédiaire : phrases liées, temps du passé et du futur, opinions simples, quelques expressions idiomatiques",
    "B2": "intermédiaire avancé : discours naturel, nuances, subjonctif et conditionnel, vocabulaire varié",
    "C1": "avancé : langue riche et idiomatique, registres, débat argumenté",
    "C2": "maîtrise : comme avec un natif cultivé, subtilités, humour, références culturelles",
}


def lang_name(code: str | None, english: bool = False) -> str:
    n = LANGS.get((code or "").lower())
    return (n[1] if english else n[0]) if n else (code or "")


def oral_prompt(lang: str | None, fixed: bool = False) -> str:
    p = ("Conversation orale en temps réel : ta réponse est lue à voix haute dès ses premiers mots. Parle comme à l'oral : "
         "commence directement par la réponse, avec une première phrase courte (moins de quinze mots) : elle est lue pendant que "
         "tu écris la suite. Une à trois phrases courtes et naturelles en tout (au plus une cinquantaine de mots), l'essentiel d'abord. "
         "Aucun markdown : pas de titre, de liste, de tableau, de gras, de bloc de code ni d'émoji. "
         "Pas de formule d'introduction (« Bien sûr ! », « Excellente question »). Écris les nombres et symboles comme on les dit. "
         "Si le sujet demande plus de détails, donne l'essentiel puis propose de développer. "
         "Mentionne les sources simplement (« d'après tes notes… »).")
    if lang and fixed:
        p += f" Réponds toujours en {lang_name(lang)} ({lang_name(lang, True)}), quelle que soit la langue de l'utilisateur."
    elif lang:
        p += (f" L'utilisateur vient de parler en {lang_name(lang)} : réponds en {lang_name(lang)} ({lang_name(lang, True)}). "
              "S'il change de langue, change avec lui.")
    else:
        p += " Réponds dans la langue de l'utilisateur ; s'il change de langue, change avec lui."
    return p


def learn_prompt(learn: dict) -> str:
    """Partenaire de conversation pour apprendre une langue au niveau CECRL choisi."""
    target = (learn.get("lang") or "en").lower()
    level = (learn.get("level") or "A2").upper()
    level = level if level in LEVELS else "A2"
    native = (learn.get("native") or "fr").lower()
    T, N = lang_name(target), lang_name(native)
    p = (f"Tu es un partenaire de conversation bienveillant qui aide l'utilisateur à apprendre le {T} ({lang_name(target, True)}). "
         f"Niveau de l'apprenant : {level} ({LEVELS[level]}). Sa langue maternelle : {N}.\n"
         f"- Converse en {T}, à l'oral, adapté au niveau {level} : une à trois phrases courtes, puis une question simple pour relancer.\n"
         "- Choisis des sujets du quotidien et intéresse-toi à ce qu'il raconte ; ne fais pas de cours magistral.\n"
         "- Si l'apprenant fait une erreur, ne l'interromps pas à l'oral : reformule naturellement la bonne forme dans ta réponse "
         "(reformulation implicite), et note la correction dans le bloc <note>.\n"
         f"- S'il parle en {N} ou te demande une traduction (« comment on dit… », « traduis »), aide-le brièvement en {N}, "
         f"donne le mot ou la phrase en {T}, puis reprends la conversation en {T}.\n"
         "- Propose de temps en temps un mot utile de la conversation.\n"
         "Aucun markdown, aucune liste dans la partie orale.\n"
         "À la fin de chaque réponse, ajoute un bloc écrit qui ne sera PAS lu à voix haute, exactement sous cette forme "
         "(omets les lignes inutiles, omets tout le bloc s'il n'y a rien à noter) :\n"
         "<note>\n"
         f"ERREUR: ce que l'apprenant a dit => forme correcte | courte explication en {N}\n"
         f"MOT: mot ou expression en {T} = traduction en {N}\n"
         f"TRAD: traduction de ta réponse en {N} (seulement s'il l'a demandée)\n"
         "</note>")
    rv = learn.get("review") or {}
    words = [w for w in (rv.get("words") or []) if isinstance(w, str)][:15]
    errors = [e for e in (rv.get("errors") or []) if isinstance(e, str)][:8]
    if words or errors:
        p += "\n\nSéance de révision : "
        if words:
            p += f"réutilise naturellement ces mots déjà vus et vérifie qu'il s'en souvient : {', '.join(words)}. "
        if errors:
            p += f"crée des occasions de réemployer correctement ces formes qu'il avait mal dites : {' ; '.join(errors)}."
    return p


def adapt(custom: str, settings: dict) -> tuple[str, dict]:
    """Consignes système et réglages pour un tour en mode vocal (appelé par agent.run)."""
    if not settings.get("voice"):
        return custom, settings
    learn = settings.get("learn") if isinstance(settings.get("learn"), dict) else None
    extra = learn_prompt(learn) if learn else oral_prompt(settings.get("voiceLang"), bool(settings.get("voiceLangFixed")))
    if learn:
        extra = oral_prompt(None).split(" Réponds dans")[0] + "\n\n" + extra
    return (custom + "\n" if custom else "") + extra, {**settings, "thinking": False}


NOTE_RE = re.compile(r"<note>(.*?)(?:</note>|$)", re.S | re.I)


def parse_notes(text: str) -> dict:
    """Extrait les corrections, mots et traductions des blocs <note> d'une réponse."""
    errors, words, trans = [], [], []
    for block in NOTE_RE.findall(text or ""):
        for line in block.splitlines():
            line = line.strip().lstrip("-•* ").strip()
            m = re.match(r"(ERREUR|ERROR|MOT|WORD|TRAD|TRANSLATION)\s*:\s*(.+)", line, re.I)
            if not m:
                continue
            kind, body = m.group(1).upper(), m.group(2).strip()
            if kind in ("ERREUR", "ERROR"):
                said, _, rest = body.partition("=>")
                fix, _, why = rest.partition("|")
                if fix.strip():
                    errors.append({"said": said.strip(" «»\"'"), "fix": fix.strip(" «»\"'"), "why": why.strip()})
            elif kind in ("MOT", "WORD"):
                w, _, meaning = body.partition("=")
                if w.strip():
                    words.append({"word": w.strip(" «»\"'"), "meaning": meaning.strip()})
            else:
                trans.append(body)
    return {"errors": errors, "words": words, "translations": trans}


def strip_notes(text: str) -> str:
    return NOTE_RE.sub("", text or "").strip()
