"""Écrans d'application : le modèle dit CE QUE montre l'écran (des blocs), Seydam décide OÙ (la mise en page).

Un petit modèle local place mal au pixel près : textes qui se chevauchent, bouton illisible. Ici, positions, tailles, marges et contrastes
viennent de règles ; le résultat reste une toile ordinaire, modifiable à la main."""
from __future__ import annotations

import re

from . import design

FORMATS = ("mobile", "tablette", "web", "web-long")
CONSIGNE = (
    'Réponds par un seul objet JSON : {"blocs": [ … ]}, de haut en bas, 4 à 8 blocs. Seydam s\'occupe des positions, des tailles et des couleurs.\n'
    "Blocs possibles :\n"
    '{"type":"entete","titre":"…","texte":"sous-titre facultatif","retour":true si on arrive depuis un autre écran}\n'
    '{"type":"banniere","titre":"…","texte":"…","bouton":"…","vers":"écran"}\n'
    '{"type":"recherche","texte":"ce qu\'on peut chercher"}\n'
    '{"type":"filtres","items":["…"]}\n'
    '{"type":"titre","texte":"…"}\n'
    '{"type":"texte","texte":"un vrai paragraphe"}\n'
    '{"type":"image","alt":"ce que montre la photo"}\n'
    '{"type":"liste","items":[{"titre":"…","texte":"…","valeur":"prix, date ou statut","vers":"écran"}],"images":true ou false}\n'
    '{"type":"grille","items":[{"titre":"…","valeur":"…","vers":"écran"}]} (cartes avec photo)\n'
    '{"type":"chiffres","items":[{"valeur":"…","titre":"…"}]}\n'
    '{"type":"recapitulatif","items":[{"titre":"…","valeur":"…"}]} (la dernière ligne est le total)\n'
    '{"type":"formulaire","items":[{"titre":"nom du champ","texte":"exemple de saisie"}]}\n'
    '{"type":"bouton","texte":"…","vers":"écran","secondaire":false}\n'
    '"vers" est le nom exact d\'un écran, ou absent. Contenu réaliste et précis (vrais noms, vrais prix), 3 à 6 entrées par liste, jamais de texte bouche-trou. '
    "Ne décris pas la barre de navigation : Seydam la pose."
)


def _rvb(c: str) -> tuple[int, int, int]:
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def _lum(c: str) -> float:
    v = [x / 255 for x in _rvb(c)]
    r, g, b = (x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v)
    return .2126 * r + .7152 * g + .0722 * b


def contraste(a: str, b: str) -> float:
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + .05) / (y + .05)


def melange(a: str, b: str, p: float) -> str:
    return "#" + "".join(f"{round(x * (1 - p) + y * p):02x}" for x, y in zip(_rvb(a), _rvb(b)))


def theme(style: str) -> dict:
    """Palette écrite dans le plan → couleurs lisibles entre elles."""
    c = [x.lower() for x in re.findall(r"#[0-9a-fA-F]{6}\b", style or "")]
    fond, texte, vive = (c + ["#ffffff", "#1b1a2e", "#2f5fd0"][len(c):])[:3] if len(c) < 3 else c[:3]
    if contraste(fond, texte) < 7:
        texte = "#17161f" if _lum(fond) > .3 else "#f7f6f2"
    if contraste(fond, vive) < 1.6:   # une couleur principale invisible sur le fond
        vive = next((x for x in c[3:] if contraste(fond, x) >= 1.6), texte)
    police = next((f for f in design.FONTS if re.search(rf"\b{re.escape(f)}\b", style or "", re.I)), "Inter")
    clair = _lum(fond) > .3
    return {"fond": fond, "texte": texte, "vive": vive, "sur_vive": "#ffffff" if contraste("#ffffff", vive) >= 3 else "#17161f",
            "doux": melange(texte, fond, .38), "carte": melange(fond, "#ffffff", .75) if clair else melange(fond, "#ffffff", .08), "trait": melange(fond, texte, .12),
            "zone": melange(fond, vive, .14), "police": police, "rayon": 4 if re.search(r"carr[ée]|droit|anguleux|square|sharp", style or "", re.I) else 14,
            "lien": vive if contraste(fond, vive) >= 4 else texte}


def _s(v, n: int = 200) -> str:
    return re.sub(r"\s+", " ", str(v)).strip()[:n] if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""


def _items(b: dict, n: int = 8) -> list[dict]:
    out = []
    for x in b.get("items") if isinstance(b.get("items"), list) else []:
        x = x if isinstance(x, dict) else {"titre": x}
        x = {"titre": _s(x.get("titre") or x.get("nom") or x.get("title"), 90), "texte": _s(x.get("texte") or x.get("text"), 160),
             "valeur": _s(x.get("valeur") or x.get("prix") or x.get("value"), 30), "vers": _s(x.get("vers"), 60)}
        if x["titre"] or x["valeur"] or x["texte"]:
            out.append(x)
    return out[:n]


class _Page:
    def __init__(self, t: dict, w: float):
        self.t, self.w, self.n = t, w, []
        self.marge = 24 if w < 600 else 40 if w < 1000 else max(48, (w - 1080) / 2)
        self.x, self.l, self.y = self.marge, w - 2 * self.marge, 0.0
        self.grand = w >= 1000

    def rect(self, x, y, w, h, fond, nom="", rayon=None, trait=None, lien=""):
        self.n.append({"type": "rect", "name": nom, "x": x, "y": y, "w": w, "h": h, "fill": fond, "radius": self.t["rayon"] if rayon is None else rayon,
                       **({"stroke": trait, "strokeWidth": 1} if trait else {}), **({"link": lien} if lien else {})})

    def texte(self, s, x, y, w, taille, gras=400, coul=None, align="left", lignes=0, nom="", lien="") -> float:
        """Pose un texte et rend sa hauteur réelle ; `lignes` : au-delà, il est abrégé."""
        n = {"type": "text", "name": nom, "x": x, "y": y, "w": w, "text": s, "fontSize": taille, "fontWeight": gras, "fontFamily": "Inter" if gras < 600 and self.t["police"] == "Poppins" else self.t["police"],   # Poppins : graisses fortes seulement
             "lineHeight": 1.25 if taille >= 20 else 1.4, "fill": coul or self.t["texte"], "align": align, **({"link": lien} if lien else {})}
        une = taille * n["lineHeight"]
        def trop() -> bool:
            return design.text_height(n) > une * lignes + 1 or any(design.text_width(m, taille, self.t["police"], gras) > w + 1 for m in n["text"].split())
        while lignes and len(n["text"]) > 4 and trop():
            n["text"] = n["text"][:-2].rstrip(" ,.;…")[: -1 if len(n["text"]) > 60 else None] + "…"
        self.n.append(n)
        return design.text_height(n)

    def bouton(self, s, x, y, w, vers="", secondaire=False, h=52):
        t = self.t
        self.rect(x, y, w, h, t["fond"] if secondaire else t["vive"], f"Bouton {s}"[:60], min(h / 2, t["rayon"] + 2), t["trait"] if secondaire else None, vers)
        self.texte(s, x + 8, y + (h - 16 * 1.4) / 2, w - 16, 16, 600, t["texte"] if secondaire else t["sur_vive"], "center", 1, lien=vers)

    def image(self, x, y, w, h, alt, rayon=None, lien=""):
        self.n.append({"type": "image", "name": alt[:60] or "Image", "x": x, "y": y, "w": w, "h": h, "alt": alt, "radius": self.t["rayon"] if rayon is None else rayon, **({"link": lien} if lien else {})})


def _entete(p: _Page, b: dict):
    x, y = p.x, p.y + (20 if p.grand else 28)
    if b.get("retour") is True:
        p.rect(x - 8, y - 6, 40, 40, p.t["zone"], "Retour", 20, lien="retour")
        p.n.append({"type": "icon", "icon": "arrow-left", "x": x, "y": y + 2, "w": 24, "h": 24, "color": p.t["texte"], "link": "retour"})
        x += 44
    h = p.texte(_s(b.get("titre")) or " ", x, y, p.w - p.marge - x, 34 if p.grand else 26, 800, lignes=2, nom="Titre")
    if _s(b.get("texte")):
        h += 4 + p.texte(_s(b["texte"]), x, y + h + 4, p.w - p.marge - x, 16, 400, p.t["doux"], lignes=2)
    p.y = y + max(h, 34)


def _banniere(p: _Page, b: dict):
    pad, y0, k = 24, p.y, len(p.n)
    p.rect(p.x, y0, p.l, 10, p.t["vive"], "Bannière")
    y, larg = y0 + pad, min(p.l - 2 * pad, 620)
    if _s(b.get("titre")):
        y += p.texte(_s(b["titre"]), p.x + pad, y, larg, 36 if p.grand else 24, 800, p.t["sur_vive"], lignes=3) + 6
    if _s(b.get("texte")):
        y += p.texte(_s(b["texte"]), p.x + pad, y, larg, 16, 400, p.t["sur_vive"], lignes=3) + 6
    if _s(b.get("bouton")):
        s = _s(b["bouton"], 40)
        w = min(larg, design.text_width(s, 15, p.t["police"], 600) + 44)
        p.rect(p.x + pad, y + 8, w, 44, p.t["fond"], f"Bouton {s}", 22, lien=_s(b.get("vers"), 60))
        p.texte(s, p.x + pad, y + 8 + 11.5, w, 15, 600, p.t["texte"], "center", 1, lien=_s(b.get("vers"), 60))
        y += 60
    p.n[k]["h"] = y - y0 + pad - 6
    p.y = y0 + p.n[k]["h"]


def _liste(p: _Page, b: dict):
    photo, cols = b.get("images") is not False, 2 if p.w >= 1000 else 1
    larg, y, bas = (p.l - 16 * (cols - 1)) / cols, p.y, p.y
    for k, it in enumerate(_items(b)):
        x = p.x + (k % cols) * (larg + 16)
        y = bas + (12 if k else 0) if k % cols == 0 else y
        fond = len(p.n)
        p.rect(x, y, larg, 10, p.t["carte"], it["titre"], trait=p.t["trait"], lien=it["vers"])
        gx, cote = x + 14, 64
        if photo:
            p.image(x + 12, y + 12, cote, cote, it["titre"], 10)
            gx = x + 12 + cote + 14
        val = min(design.text_width(it["valeur"], 15, p.t["police"], 700) + 4, larg * .36) if it["valeur"] else 0
        w = x + larg - 14 - gx - (val + 10 if val else 0)
        h = p.texte(it["titre"] or it["valeur"], gx, y + 14, w, 16, 600, lignes=2)
        if it["texte"]:
            h += 2 + p.texte(it["texte"], gx, y + 16 + h, w, 14, 400, p.t["doux"], lignes=2)
        if val:
            p.texte(it["valeur"], x + larg - 14 - val, y + 14, val, 15, 700, p.t["lien"], "right", 2)
        p.n[fond]["h"] = max(h + 28, cote + 24 if photo else 0)
        bas = max(bas if k % cols else 0, y + p.n[fond]["h"])
    p.y = bas


def _grille(p: _Page, b: dict):
    cols = 4 if p.w >= 1000 else 3 if p.w >= 600 else 2
    larg, y, haut = (p.l - 16 * (cols - 1)) / cols, p.y, 0.0
    cartes = []
    for k, it in enumerate(_items(b)):
        if k % cols == 0:
            y, haut = y + (haut + 16 if k else 0), 0.0
        x, fond, ph = p.x + (k % cols) * (larg + 16), len(p.n), round(larg * .68)
        p.rect(x, y, larg, 10, p.t["carte"], it["titre"], trait=p.t["trait"], lien=it["vers"])
        p.image(x, y, larg, ph, it["titre"])
        h = ph + 12 + p.texte(it["titre"] or it["texte"] or " ", x + 12, y + ph + 12, larg - 24, 15, 600, lignes=2)
        if it["valeur"] or it["texte"]:
            h += 2 + p.texte(it["valeur"] or it["texte"], x + 12, y + h + 2, larg - 24, 14, 700 if it["valeur"] else 400, p.t["lien"] if it["valeur"] else p.t["doux"], lignes=1)
        cartes.append((fond, y))
        haut = max(haut, h + 14)
        for f, yy in cartes:
            if yy == y:
                p.n[f]["h"] = haut
    p.y = y + haut


def _chiffres(p: _Page, b: dict):
    its = _items(b, 4)
    cols = min(len(its), 4 if p.w >= 600 else 2) or 1
    larg = (p.l - 12 * (cols - 1)) / cols
    for k, it in enumerate(its):
        x, y = p.x + (k % cols) * (larg + 12), p.y + (k // cols) * 100
        p.rect(x, y, larg, 88, p.t["zone"], it["titre"], lien=it["vers"])
        p.texte(it["valeur"] or "–", x + 14, y + 14, larg - 28, 26, 800, lignes=1)
        p.texte(it["titre"] or it["texte"], x + 14, y + 54, larg - 28, 14, 400, p.t["doux"], lignes=1)
    p.y += ((len(its) - 1) // cols) * 100 + 88


def _recapitulatif(p: _Page, b: dict):
    its, y0, k0 = _items(b), p.y, len(p.n)
    p.rect(p.x, y0, p.l, 10, p.t["carte"], "Récapitulatif", trait=p.t["trait"])
    y = y0 + 16
    for k, it in enumerate(its):
        fin = k == len(its) - 1 and len(its) > 1
        if fin:
            p.n.append({"type": "line", "x": p.x + 16, "y": y, "w": p.l - 32, "h": 0, "stroke": p.t["trait"], "strokeWidth": 1})
            y += 12
        val = min(design.text_width(it["valeur"], 18 if fin else 15, p.t["police"], 700) + 4, p.l * .45)
        h = p.texte(it["titre"], p.x + 16, y, p.l - 42 - val, 18 if fin else 15, 700 if fin else 400, None if fin else p.t["doux"], lignes=2)
        p.texte(it["valeur"], p.x + p.l - 16 - val, y, val, 18 if fin else 15, 700 if fin else 600, align="right", lignes=1)
        y += h + 10
    p.n[k0]["h"], p.y = y - y0 + 6, y + 6


def _formulaire(p: _Page, b: dict):
    larg = min(p.l, 560)
    for k, it in enumerate(_items(b)):
        p.y += 16 if k else 0
        p.y += p.texte(it["titre"], p.x, p.y, larg, 14, 600, lignes=1) + 6
        p.rect(p.x, p.y, larg, 48, p.t["carte"], f"Champ {it['titre']}"[:60], 10, p.t["trait"])
        p.texte(it["texte"] or it["valeur"] or " ", p.x + 14, p.y + 13, larg - 28, 16, 400, p.t["doux"], lignes=1)
        p.y += 48


def _filtres(p: _Page, b: dict):
    x = p.x
    for k, it in enumerate(_items(b)):
        w = design.text_width(it["titre"], 14, p.t["police"], 600) + 30
        if x + w > p.x + p.l:
            if k == 0:
                w = p.l
            elif p.w < 600:
                break   # une seule rangée sur mobile
            else:
                x, p.y = p.x, p.y + 44
        p.rect(x, p.y, w, 36, p.t["vive"] if k == 0 else p.t["carte"], it["titre"], 18, None if k == 0 else p.t["trait"], it["vers"])
        p.texte(it["titre"], x, p.y + 8.2, w, 14, 600, p.t["sur_vive"] if k == 0 else p.t["texte"], "center", 1)
        x += w + 8
    p.y += 36


def composer(brut: dict, plan: dict, i: int, pre: dict) -> dict:
    """Blocs du modèle → cadre de la toile (liens encore écrits en noms d'écrans)."""
    bl = brut.get("blocs") if isinstance(brut, dict) else brut
    bl = [b for b in bl if isinstance(b, dict)][:14] if isinstance(bl, list) else []
    t, large = theme(plan.get("style", "")), pre["w"] > 900
    p = _Page(t, pre["w"])
    nav, e = plan.get("navigation") or [], plan["ecrans"][i]
    if large and (nav or plan.get("nom")):   # grand écran : le menu commun, en haut
        p.rect(0, 0, p.w, 72, t["carte"], "Menu", 0, t["trait"])
        p.texte(plan.get("nom") or "", p.marge, 22, 320, 20, 800, t["lien"], lignes=1, nom="Marque")
        x = p.w - p.marge
        for nom in reversed(nav):
            w = design.text_width(nom, 15, t["police"], 700) + 4
            x -= w
            ici = nom == e["nom"]
            p.texte(nom, x, 25, w, 15, 700 if ici else 500, t["lien"] if ici else t["texte"], lien="" if ici else nom)
            x -= 28
        p.y = 72
    if not bl or bl[0].get("type") != "entete":
        bl.insert(0, {"type": "entete", "titre": e["nom"], "retour": False})
    avant = None
    for b in bl:
        g, s = b.get("type"), _s(b.get("texte") or b.get("titre"), 900)
        y0, k0 = p.y, len(p.n)
        p.y += 0 if avant is None else 12 if avant == "titre" or (avant, g) == ("bouton", "bouton") else 24
        y1 = p.y
        if g == "entete":
            _entete(p, b)
        elif g == "banniere":
            _banniere(p, b)
        elif g == "recherche":
            p.rect(p.x, p.y, min(p.l, 560), 48, t["carte"], "Recherche", 24, t["trait"])
            p.n.append({"type": "icon", "icon": "search", "x": p.x + 16, "y": p.y + 14, "w": 20, "h": 20, "color": t["doux"]})
            p.texte(s or " ", p.x + 46, p.y + 13, min(p.l, 560) - 62, 16, 400, t["doux"], lignes=1)
            p.y += 48
        elif g == "titre" and s:
            p.y += p.texte(s, p.x, p.y, p.l, 24 if p.grand else 20, 700, lignes=2)
        elif g == "texte" and s:
            p.y += p.texte(s, p.x, p.y, min(p.l, 720), 16, 400, t["doux"])
        elif g == "image":
            h = 360 if p.grand else 280 if p.w >= 600 else 210
            p.image(p.x, p.y, p.l, h, _s(b.get("alt") or s))
            p.y += h
        elif g == "bouton" and s:
            larg = p.l if p.w < 600 else min(p.l, 320)
            p.bouton(s, p.x, p.y, larg, _s(b.get("vers"), 60), b.get("secondaire") is True)
            p.y += 52
        elif g in ("liste", "grille", "chiffres", "recapitulatif", "formulaire", "filtres") and _items(b):
            {"liste": _liste, "grille": _grille, "chiffres": _chiffres, "recapitulatif": _recapitulatif, "formulaire": _formulaire, "filtres": _filtres}[g](p, b)
        if len(p.n) == k0 or p.y <= y1:   # bloc vide ou inconnu : aucune place perdue
            p.y = y0
            continue
        avant = g
    if avant in (None, "entete"):
        raise design.DesignError("L'écran dessiné est vide : réessaie.")
    from .ecrans import BARRE
    bas = 32 + (BARRE if len(nav) > 1 and not large else 0)
    return {"name": e["nom"], "w": pre["w"], "h": max(pre["h"], round(p.y + bas)), "fill": t["fond"], "children": p.n}
