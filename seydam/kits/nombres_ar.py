"""Nombres, heures, pourcentages et sommes écrits en toutes lettres en arabe, pour la lecture à voix haute.

Le modèle de voix lit mal les chiffres (« 25000 » devenait « 5000 ») ; écrits en lettres, il les dit juste. Forme unique,
celle du comptage : l'accord en genre avec le nom qui suit n'est pas cherché.
"""
from __future__ import annotations

import re

UN = "صفر واحد اثنان ثلاثة أربعة خمسة ستة سبعة ثمانية تسعة عشرة".split()
DIX = "عشرون ثلاثون أربعون خمسون ستون سبعون ثمانون تسعون".split()
CENT = "مئة مئتان ثلاثمئة أربعمئة خمسمئة ستمئة سبعمئة ثمانمئة تسعمئة".split()
RANGS = [(10 ** 9, "مليار", "ملياران", "مليارات"), (10 ** 6, "مليون", "مليونان", "ملايين"), (1000, "ألف", "ألفان", "آلاف")]
HEURES = ["الثانية عشرة", "الواحدة", "الثانية", "الثالثة", "الرابعة", "الخامسة", "السادسة", "السابعة", "الثامنة", "التاسعة", "العاشرة", "الحادية عشرة"]
MONNAIES = {"€": "يورو", "$": "دولار", "£": "جنيه"}


def _petit(n: int) -> list[str]:
    """0 < n < 1000, en morceaux à relier par « و »."""
    out = []
    if n >= 100:
        out.append(CENT[n // 100 - 1]); n %= 100
    if 0 < n <= 10:
        out.append(UN[n])
    elif 10 < n < 20:
        out.append({11: "أحد", 12: "اثنا"}.get(n, UN[n - 10]) + " عشر")
    elif n:
        if n % 10:
            out.append(UN[n % 10])
        out.append(DIX[n // 10 - 2])
    return out


def mots(n: int) -> str:
    if n == 0:
        return UN[0]
    out = []
    for valeur, un, deux, plusieurs in RANGS:
        q, n = divmod(n, valeur)
        if q == 1:
            out.append(un)
        elif q == 2:
            out.append(deux)
        elif q:
            out.append(" و".join(_petit(q)) + " " + (plusieurs if q <= 10 else un))
    return " و".join(out + _petit(n))


def _chiffre_a_chiffre(s: str) -> str:
    return "، ".join(UN[int(c)] for c in s)


def _heure(m: re.Match) -> str:
    h, mn = int(m[1]), int(m[2])
    t = HEURES[h % 12] + {0: "", 15: " والربع", 30: " والنصف"}.get(mn, " ودقيقة" if mn == 1 else " ودقيقتان" if mn == 2 else f" و{mots(mn)} {'دقائق' if mn <= 10 else 'دقيقة'}")
    return t + (" ليلا" if h == 0 else " مساء" if h >= 17 else " بعد الظهر" if h > 12 else " ظهرا" if h == 12 else "")


def _nombre(m: re.Match) -> str:
    avant, entier, decimales, apres = m[1] or "", m[2], m[3] or "", m[4] or ""
    entier = re.sub(r"\D", "", entier)
    if len(entier) > 12 or (len(entier) > 1 and entier[0] == "0"):      # téléphone, référence
        t = _chiffre_a_chiffre(entier)
    else:
        t = mots(int(entier))
    if decimales:
        d = decimales[1:]
        t += " فاصلة " + (_chiffre_a_chiffre(d) if d[0] == "0" or len(d) > 2 else mots(int(d)))
    apres = apres.strip()
    t += " في المئة" if apres in ("%", "٪") else " " + MONNAIES[apres] if apres else ""
    return ("ناقص " if avant in ("-", "−") else "") + t + (" " + MONNAIES[avant] if avant in MONNAIES else "")


def en_lettres(texte: str) -> str:
    t = texte.translate({0x660 + i: str(i) for i in range(10)} | {0x66B: ",", 0x66C: "\u202f"})
    t = re.sub(r"(?<![\d:.])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])", _heure, t)
    return re.sub(r"(?<![A-Za-z0-9.,])((?<!\S)[-−]|[€$£])?(\d{1,3}(?:[ \u00a0\u202f]\d{3}|,\d{3}(?!\d))+|\d+)([.,]\d+)?(\s?[%٪€$£])?(?![A-Za-z0-9])", _nombre, t)
