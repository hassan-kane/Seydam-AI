"""Preuves : la phrase de la source derrière chaque citation, et les chiffres contrôlés un par un, sans modèle.

Trois états pour une phrase citée qui contient des chiffres : retrouvée dans la source, recoupée par un autre site, introuvable."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .kits.retrieval import tokenize

_NB = re.compile(r"(?<![\w.,])\d{1,3}(?:[ \u00a0\u202f.,'’]\d{3})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)?")
_ECH = {"mille": 1e3, "thousand": 1e3, "million": 1e6, "millions": 1e6, "milliard": 1e9, "milliards": 1e9, "billion": 1e9, "billions": 1e9}
MOIS = {m: i + 1 for lot in ("janvier février mars avril mai juin juillet août septembre octobre novembre décembre", "january february march april may june july august september october november december")
        for i, m in enumerate(lot.split())}


def _lectures(t: str) -> list[list[float]]:
    """Chaque nombre d'un texte, quelle que soit l'écriture (25 198 821 ; 25,198,821 ; 25,2 millions), avec ses lectures possibles."""
    out = []
    for m in _NB.finditer(t):
        x, autre = re.sub(r"[ \u00a0\u202f'’]", "", m[0]), None
        seps = re.findall(r"[.,]", x)
        if len(set(seps)) == 2:                          # 1,234.56 : le dernier signe est la virgule décimale
            d = max(x.rfind("."), x.rfind(","))
            v = re.sub(r"[.,]", "", x[:d]) + "." + x[d + 1:]
        elif len(seps) > 1:                              # 25.198.821
            v = re.sub(r"[.,]", "", x)
        else:
            v = x.replace(",", ".")
            autre = re.sub(r"[.,]", "", x) if re.fullmatch(r"\d{1,3}[.,]\d{3}", x) else None    # 384.400 se lit de deux façons
        suite = re.match(r"\s*([a-zé]+)", t[m.end():m.end() + 14], re.I)
        k = _ECH.get(suite[1].lower(), 1) if suite else 1
        try:
            out.append([float(v) * k, *([float(autre) * k] if autre else [])])
        except ValueError:
            continue
    low = t.lower()
    return out + [[float(n)] for m, n in MOIS.items() if re.search(rf"(?<!\w){m}(?!\w)", low)]


def nombres(t: str) -> list[float]:
    return [v for l in _lectures(t) for v in l]


def _present(v: float, dans: list[float]) -> bool:
    if v in dans:
        return True
    entier = v == int(v)
    # arrondi admis pour les grandes valeurs et les décimales, jamais pour une année ou un petit entier
    return any(abs(v - x) <= abs(x) * (0.006 if v >= 10_000 or not entier else 0) for x in dans) if v >= 10_000 or not entier else any(not float(x).is_integer() and round(x) == v for x in dans)


def _lu(lectures, dans: list[float]) -> bool:
    return any(_present(v, dans) for v in lectures)


def _phrases(t: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[.!?…。؟])\s+|\n+|(?<=[。])", t) if p.strip()]


def _texte(s: dict) -> str:
    return f"{s.get('title') or ''}\n{s.get('excerpt') or s.get('text') or s.get('snippet') or ''}\n{s.get('date') or ''}"


def _site(s: dict) -> str:
    h = (urlparse(s.get("url") or "").hostname or "").lower()
    return ".".join(h.split(".")[-2:]) or str(s.get("n"))


def verifier(reponse: str, srcs: list[dict], question: str = "") -> dict | None:
    """Ajoute à chaque source citée sa phrase de preuve ; renvoie le bilan des chiffres, ou None s'il n'y a rien à contrôler."""
    par_n = {s["n"]: s for s in srcs if s.get("kind") in ("web", "zim", "doc")}
    lus = {n: nombres(_texte(s)) for n, s in par_n.items()}
    corps = re.sub(r"```.*?```", " ", reponse, flags=re.S)
    demandes = nombres(question)      # « 100 euros » : le montant demandé, et un calcul fait avec lui, ne sont pas des inventions
    retrouves, recoupes, introuvables = 0, 0, []
    for p in _phrases(corps):
        cites = [int(x) for x in re.findall(r"\[(\d+)\]", p) if int(x) in par_n]
        if not cites:
            continue
        nu = re.sub(r"\[\d+\]|https?://\S+|[*_`#|]", " ", re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", p))
        mots, chiffres = set(tokenize(nu)), [l for l in dict.fromkeys(map(tuple, _lectures(nu))) if l[0] > 12 or l[0] != int(l[0])]
        for n in cites:
            s, meilleur = par_n[n], (0.0, "")
            for x in _phrases(s.get("excerpt") or s.get("text") or s.get("snippet") or ""):
                note = len(mots & set(tokenize(x))) + 3 * sum(_lu(l, nombres(x)) for l in chiffres)
                if note > meilleur[0]:
                    meilleur = (note, x)
            if meilleur[0] >= 2 and "preuve" not in s:
                s["preuve"] = meilleur[1][:260]
        if not chiffres:
            continue
        ensemble = [x for n in cites for x in lus[n]]
        calcules = [*demandes, *(d * x for d in demandes if d for x in ensemble), *(d / x for d in demandes for x in ensemble if x), *(x / d for d in demandes if d for x in ensemble)]
        manque = [l[0] for l in chiffres if not _lu(l, ensemble) and not any(abs(v - c) <= 0.005 + abs(c) * 1e-6 for v in l for c in calcules)]
        if manque:
            introuvables.append({"phrase": re.sub(r"\s+", " ", nu).strip()[:200], "sources": cites, "chiffres": [f"{v:g}" if v < 1e6 else f"{v:.0f}" for v in manque[:4]]})
            continue
        retrouves += 1
        # recoupé : un AUTRE site donne lui aussi tous ces chiffres, et parle de la même chose
        sites = {_site(par_n[n]) for n, l in lus.items() if all(_lu(v, l) for v in chiffres) and len(mots & set(tokenize(_texte(par_n[n])))) >= 2}
        recoupes += len(sites) > 1
    return {"retrouves": retrouves, "recoupes": recoupes, "introuvables": introuvables[:6]} if retrouves or introuvables else None
