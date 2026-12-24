"""Plusieurs écrans en une demande (espace Design) : la liste d'abord, que la personne corrige, puis chaque écran, un par un.

Les écrans ont leur identifiant dès le plan : un bouton dessiné sur le premier peut donc mener à un écran pas encore dessiné.
Un lien vaut « #ecran:<id du cadre> » ou « #retour » ; le prototype (ui/prototype.js) le suit, l'export en code en fait une page.
Même style partout : palette et ton viennent du plan, et le premier écran dessiné sert de modèle aux suivants."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

from . import blocs, design

MAX = 12
RETOUR = "#retour"
BARRE = 76   # hauteur de la barre de navigation posée par Seydam sur mobile et tablette
SIGNES = (("home", r"accueil|home|inicio|start|anasayfa|главная|首页|ホーム|الرئيسية"), ("cart", r"panier|cart|carrito|carrinho|carrello|warenkorb|winkel|sepet|koszyk|корзина|购物车|カート|السلة"),
          ("user", r"profil|compte|account|perfil|cuenta|conta|konto|hesap|профиль|我的|الحساب"), ("search", r"recherche|search|buscar|pesquisa|cerca|suche|zoek|arama|szukaj|поиск|搜索|検索|بحث"),
          ("heart", r"favori|favorit|aime|preferiti|избранн|收藏|المفضلة"), ("calendar", r"agenda|calendrier|calendar|rendez|kalender|calendario|календар|日历|التقويم"),
          ("chat", r"message|chat|discussion|nachricht|mensaje|сообщен|消息|الرسائل"), ("settings", r"r[ée]glage|param[èe]tre|setting|einstellung|ajuste|настройк|设置|الإعدادات"))


def _cle(s) -> str:
    """Nom comparable : sans accents, casse ni ponctuation, dans toutes les écritures."""
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c)).lower()
    return re.sub(r"[\W_]+", " ", s).strip()


def _t(v, n: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def nettoyer(p: dict) -> dict:
    """Plan du modèle ou corrigé par la personne → plan sûr, noms uniques, liens vers des écrans qui existent."""
    p = p if isinstance(p, dict) else {}
    ecrans, vus = [], set()
    for e in (p.get("ecrans") if isinstance(p.get("ecrans"), list) else [])[:MAX]:
        nom = _t(e.get("nom"), 60) if isinstance(e, dict) else ""
        if not nom or _cle(nom) in vus:
            continue
        vus.add(_cle(nom))
        eid = e.get("id") if isinstance(e.get("id"), str) and design.ID_RE.match(e["id"]) else design.nid("f")
        ecrans.append({"id": eid, "nom": nom, "contenu": _t(e.get("contenu"), 600), "vers": [_t(v, 60) for v in (e.get("vers") if isinstance(e.get("vers"), list) else [])[:12]]})
    if not ecrans:
        raise design.DesignError("Aucun écran dans la liste : décris l'application en une phrase et réessaie.")
    la = [{"id": x["id"], "nom": _t(x.get("nom"), 60)} for x in (p.get("existants") if isinstance(p.get("existants"), list) else [])[:40]
          if isinstance(x, dict) and isinstance(x.get("id"), str) and design.ID_RE.match(x["id"]) and _t(x.get("nom"), 60) and _cle(x["nom"]) not in vus]
    noms = {_cle(e["nom"]): e["nom"] for e in [*la, *ecrans]}   # on peut mener à un écran déjà sur la toile
    for e in ecrans:
        e["vers"] = list(dict.fromkeys(noms[_cle(v)] for v in e["vers"] if _cle(v) in noms and _cle(v) != _cle(e["nom"])))
    nav = [noms[_cle(v)] for v in (p.get("navigation") if isinstance(p.get("navigation"), list) else []) if _cle(v) in noms]
    return {"nom": _t(p.get("nom"), 60), "style": _t(p.get("style"), 900), "navigation": list(dict.fromkeys(nav))[:5], "ecrans": ecrans, **({"existants": la} if la else {})}


def couleurs(f: dict | None) -> str:
    """Style d'un écran déjà là, pour que les nouveaux lui ressemblent."""
    if not isinstance(f, dict):
        return ""
    vus = Counter(str(n.get(k)).lower() for n in design.walk(f.get("children") or []) for k in ("fill", "color") if re.match(r"^#[0-9a-fA-F]{6}$", str(n.get(k))))
    pol = Counter(n["fontFamily"] for n in design.walk(f.get("children") or []) if n.get("fontFamily"))
    return f"fond {f.get('fill')}, couleurs {', '.join(c for c, _ in vus.most_common(5))}, police {next(iter(pol), 'Inter')}" if vus else ""


def consigne_plan(demande: str, w: float, h: float, label: str, deja: str = "", existants: list[str] | None = None) -> str:
    return ((f"Des écrans existent déjà, garde leur style : {deja}.\n" if deja else "") +
            (f"Déjà dessinés, à ne pas refaire mais où l'on peut mener : {', '.join(existants)}.\n" if existants else "") +
            f"Quelqu'un veut une maquette de plusieurs écrans : {demande.strip()}\nFormat de chaque écran : {label}, {int(w)} × {int(h)} px.\n"
            "Prépare la liste des écrans, sans les dessiner. Réponds par un seul objet JSON :\n"
            '{"nom": "nom court du produit", "style": "palette en #rrggbb (fond, texte, couleur principale, accent), police parmi ' + ", ".join(list(design.FONTS)[:8]) + ', forme des coins, ton", '
            '"navigation": ["écrans présents dans la barre commune, 5 au plus, ou liste vide"], '
            '"ecrans": [{"nom": "court et unique", "contenu": "ce que l\'écran montre, en une ou deux phrases", "vers": ["noms des écrans où ses boutons mènent"]}]}\n'
            "3 à 8 écrans selon la demande (respecte le nombre s'il est donné), dans l'ordre où on les découvre. Chaque écran est atteignable depuis un autre. Noms écrits normalement, avec des espaces. "
            "Écris dans la langue de la demande.")


def consigne_ecran(demande: str, plan: dict, i: int, modele: dict | None, w: float, h: float, label: str) -> str:
    e, mobile = plan["ecrans"][i], w <= 900
    t = (f"Tu dessines l'écran « {e['nom']} » ({i + 1} sur {len(plan['ecrans'])}) d'une même maquette : {plan['nom'] or demande.strip()[:200]}.\nDemande d'origine : {demande.strip()[:1500]}\n"
         f"Contenu de cet écran : {e['contenu'] or e['nom']}\nFormat du cadre : {label}, {int(w)} × {int(h)} px (w et h du cadre exactement ceux-là).\n"
         f"Style commun, à respecter à la lettre : {plan['style'] or 'sobre et lisible, le même sur tous les écrans'}\n"
         "Tous les écrans : " + " ; ".join(x["nom"] for x in plan["ecrans"]) + ".\n"
         'Liens : ajoute "link": "nom exact de l\'écran" au rectangle ou au texte sur lequel on clique, et "link": "retour" au bouton de retour. '
         + (f"Depuis cet écran on va vers : {', '.join(e['vers'])}. " if e["vers"] else "")
         + ("" if not plan["navigation"] else f"Ne dessine pas de barre de navigation : laisse vides les {BARRE} derniers pixels du bas, Seydam y pose la barre commune. " if mobile else
            f"Menu commun en haut de chaque écran : {', '.join(plan['navigation'])} ; chaque entrée porte son lien, l'entrée « {e['nom']} » est mise en avant si elle y figure. ")
         + "\nRenvoie un seul cadre, complet et réaliste, qui occupe toute la hauteur : en-tête, contenu principal (pour une liste, au moins 3 entrées détaillées avec image, titre et prix ou texte), boutons. "
           "Compte 15 à 35 éléments, tous dans « children », chacun étant un objet.")
    if modele:
        t += ("\nPremier écran déjà dessiné, à prendre pour modèle (mêmes couleurs, polices, tailles, marges, en-tête et barre de navigation ; contenu différent) :\n"
              f"```json\n{design.compact(modele)[:9000]}\n```")
    return t


def consigne_blocs(demande: str, plan: dict, i: int) -> str:
    e = plan["ecrans"][i]
    return (f"Tu prépares l'écran « {e['nom']} » ({i + 1} sur {len(plan['ecrans'])}) d'une application : {plan['nom'] or demande.strip()[:200]}.\nDemande d'origine : {demande.strip()[:1500]}\n"
            f"Contenu de cet écran : {e['contenu'] or e['nom']}\nTon : {plan['style'][-200:] or 'simple'}\n"
            "Tous les écrans : " + " ; ".join(f"{x['nom']} ({x['contenu'][:80]})" for x in plan["ecrans"]) + ".\n"
            + (f"Depuis cet écran on va vers : {', '.join(e['vers'])}.\n" if e["vers"] else "") + blocs.CONSIGNE + " Écris dans la langue de la demande.")


def _cibler(bl: list, plan: dict, i: int) -> None:
    """Le plan dit où mène l'écran : une liste sans lien ouvre la fiche prévue, un bouton sans lien l'écran suivant."""
    noms = {_cle(e["nom"]) for e in [*plan["ecrans"], *plan.get("existants", [])]}
    bl = [b for b in bl if isinstance(b, dict)] if isinstance(bl, list) else []

    def bon(x) -> bool:
        return isinstance(x, dict) and _cle(x.get("vers")) in noms
    pris = {_cle(x.get("vers")) for b in bl for x in [b, *(b.get("items") if isinstance(b.get("items"), list) else [])] if bon(x)}
    reste = [v for v in plan["ecrans"][i]["vers"] if _cle(v) not in pris]
    for b in bl:
        its = [x for x in b.get("items") or [] if isinstance(x, dict)] if b.get("type") in ("liste", "grille") and isinstance(b.get("items"), list) else []
        if its and any(map(bon, its)):   # une entrée ouvre sa fiche : les autres aussi
            v = next(x["vers"] for x in its if bon(x))
        elif reste and (its or b.get("type") in ("bouton", "banniere") and not bon(b)):
            v = reste.pop(0)
        else:
            continue
        for x in its or [b]:
            if not bon(x):
                x["vers"] = v


def dessiner(port, demande: str, plan: dict, i: int, modele: dict | None, pre: dict) -> tuple[dict, list[str]]:
    if pre["id"] not in blocs.FORMATS:   # diapositives, publications… : dessin libre
        res, issues, _n = design.ask(port, consigne_ecran(demande, plan, i, modele, pre["w"], pre["h"], pre["label"]), None, 8000)
        return cadre(res, plan, i, pre), issues
    msgs, err = [{"role": "user", "content": consigne_blocs(demande, plan, i)}], ""
    for _essai in (1, 2):
        brut = design._chat(port, msgs, 5000)
        try:
            res = design._repair_json(brut[min((k for k in (brut.find("{"), brut.find("[")) if k >= 0), default=0):])
            _cibler(res.get("blocs") if isinstance(res, dict) else res, plan, i)
            return cadre(blocs.composer(res, plan, i, pre), plan, i, pre), []
        except (design.DesignError, ValueError, TypeError, AttributeError) as x:
            err = str(x)
            msgs = [msgs[0], {"role": "assistant", "content": brut[:3000]}, {"role": "user", "content": "Réponse illisible. Renvoie uniquement l'objet JSON {\"blocs\": [ … ]} demandé."}]
    raise design.DesignError(f"Cet écran n'a pas pu être dessiné ({err[:200]}). Réessaie ou reformule son contenu.")


def _objets(nodes) -> list[dict]:
    """Un petit modèle glisse parfois un texte ou une liste parmi les éléments : on garde ce qui est lisible."""
    out = []
    for n in nodes if isinstance(nodes, list) else []:
        if isinstance(n, list):
            out += _objets(n)
        elif isinstance(n, dict):
            if isinstance(n.get("link"), str) and not re.match(r"^(https?://|mailto:|tel:)", n["link"]):
                n["link"] = "#" + n["link"].lstrip("#")   # un nom avec des espaces serait refusé par le schéma
            if "children" in n:
                n["children"] = _objets(n["children"])
            out.append(n)
    return out


def cadre(res: dict, plan: dict, i: int, pre: dict) -> dict:
    """Réponse du modèle → cadre validé, au bon format, avec l'identifiant prévu et ses liens."""
    pose = "frames" not in res and "nodes" not in res   # déjà mis en page par blocs.py
    f = res if pose else next((x for x in res.get("frames") or [] if isinstance(x, dict)), None) or {"children": res.get("nodes") or []}
    e = plan["ecrans"][i]
    h = f["h"] if isinstance(f.get("h"), (int, float)) and pre["h"] <= f["h"] <= pre["h"] * 4 else pre["h"]
    kids = f.get("children", f.get("elements", f.get("nodes")))
    f = {"fill": f.get("fill", f.get("background", "#ffffff")), "id": e["id"], "name": e["nom"], "preset": pre["id"], "w": pre["w"], "h": h, "children": _objets(kids)}
    propre = design.validate({"frames": [f]})[0]["frames"][0]
    if not propre["children"]:
        raise design.DesignError("L'écran dessiné est vide : réessaie.")
    return barre(relier(propre if pose else soigner(propre), plan, i), plan, i)


def _large(t: dict) -> float:
    return design.text_width(t["text"], t["fontSize"], t.get("fontFamily", "Inter"), t.get("fontWeight", 400), t.get("letterSpacing", 0))


def _encre(t: dict) -> tuple[float, float]:
    """Où commence et finit vraiment un texte sur une ligne, selon son alignement."""
    w = min(_large(t), t["w"])
    x = t["x"] + {"center": (t["w"] - w) / 2, "right": t["w"] - w}.get(t.get("align"), 0)
    return x, x + w


def soigner(f: dict) -> dict:
    """Ce qu'un petit modèle place mal, corrigé par règles : texte d'un bouton hors du milieu, icône posée sur le titre de l'en-tête."""
    tous = list(design.walk(f["children"]))
    textes, icones = [n for n in tous if n["type"] == "text"], [n for n in tous if n["type"] == "icon"]
    for r in (n for n in tous if n["type"] == "rect" and 24 <= n["h"] <= 72 and n["w"] < f["w"] * .97):
        dedans = [t for t in textes if _dans(t, r)]
        if len(dedans) == 1 and "\n" not in dedans[0]["text"] and not any(_dans(x, r) for x in icones) and _large(dedans[0]) <= r["w"] - 8:
            t = dedans[0]
            t["y"] = round(r["y"] + (r["h"] - t["fontSize"] * t.get("lineHeight", 1.25)) / 2, 1)
            if t.get("align") == "center":
                t["x"], t["w"] = r["x"], r["w"]
    for ic in (x for x in icones if x["y"] < 120):
        for t in (t for t in textes if t["y"] < ic["y"] + ic["h"] and ic["y"] < t["y"] + t["fontSize"] * 1.3):
            a, b = _encre(t)
            if a - 4 < ic["x"] + ic["w"] and ic["x"] < b + 4:
                pris = [x["x"] for x in icones if x is not ic and abs(x["y"] - ic["y"]) < 20]
                x = 16 if ic["x"] + ic["w"] / 2 < f["w"] / 2 else f["w"] - 16 - ic["w"]
                while any(abs(p - x) < ic["w"] + 4 for p in pris):
                    x += (ic["w"] + 12) * (1 if x < f["w"] / 2 else -1)
                if x + ic["w"] < a - 4 or x > b + 4:   # sinon il n'y a pas de place : on ne touche à rien
                    ic["x"] = x
    return f


def barre(f: dict, plan: dict, i: int) -> dict:
    """Mobile et tablette : la même barre en bas de chaque écran, avec ses liens et l'écran courant mis en avant."""
    nav = plan["navigation"]
    if len(nav) < 2 or f["w"] > 900:
        return f
    y, w = f["h"] - BARRE, f["w"] / len(nav)
    f["children"] = [n for n in f["children"] if not (n["y"] >= y - 14 and n["h"] <= BARRE + 24)]   # une barre dessinée malgré la consigne
    c = re.findall(r"#[0-9a-fA-F]{6}\b", plan["style"])
    vive, ids = c[2] if len(c) > 2 else "#1b1a2e", {e["nom"]: e["id"] for e in [*plan.get("existants", []), *plan["ecrans"]]}
    kids = [{"type": "rect", "name": "Fond", "x": 0, "y": y, "w": f["w"], "h": BARRE, "fill": "#ffffff", "stroke": "#e3e2dc", "strokeWidth": 1}]
    for k, nom in enumerate(nav):
        ici = nom == plan["ecrans"][i]["nom"]
        coul, lien = vive if ici else "#6b6a78", {} if ici else {"link": f"#ecran:{ids[nom]}"}
        signe = next((s for s, m in SIGNES if s in design.ICONS and re.search(m, nom.lower())), None)
        kids.append({"type": "rect", "name": nom, "x": round(k * w, 1), "y": y + 1, "w": round(w, 1), "h": BARRE - 1, "fill": "#ffffff", **lien})
        if signe:
            kids.append({"type": "icon", "icon": signe, "x": round(k * w + w / 2 - 12, 1), "y": y + 13, "w": 24, "h": 24, "color": coul})
        kids.append({"type": "text", "x": round(k * w, 1), "y": y + (43 if signe else 30), "w": round(w, 1), "text": nom, "fontSize": 12, "fontWeight": 700 if ici else 500, "fill": coul, "align": "center", **lien})
    f["children"].append({"type": "group", "name": "Barre de navigation", "children": kids})
    return design.validate({"frames": [f]})[0]["frames"][0]


def _dans(t: dict, r: dict) -> bool:
    return (r["x"] <= t["x"] + 4 and r["y"] <= t["y"] + 4 and r["x"] + r["w"] >= t["x"] + min(t.get("w") or 0, 8)
            and r["y"] + r["h"] >= t["y"] + min(t.get("h") or 0, 8))


def relier(cadre: dict, plan: dict, i: int) -> dict:
    """Noms d'écrans → liens ; un lien posé sur un texte s'étend à son bouton ; un lien prévu mais oublié est posé sur le texte qui porte ce nom."""
    ids = {_cle(e["nom"]): e["id"] for e in [*plan.get("existants", []), *plan["ecrans"]]}
    moi = plan["ecrans"][i]["id"]

    def cible(v) -> str | None:
        c = _cle(str(v).removeprefix("#ecran:").removeprefix("#"))
        if c in ("retour", "back", "volver", "zuruck", "indietro", "voltar", "terug"):
            return RETOUR
        if str(v).startswith("#ecran:") and str(v)[7:] in ids.values():
            return str(v)
        eid = ids.get(c) or next((x for k, x in ids.items() if c and (k.startswith(c + " ") or c.startswith(k + " "))), None)
        return f"#ecran:{eid}" if eid and eid != moi else None

    tous = list(design.walk(cadre.get("children") or []))
    for n in tous:
        if isinstance(n.get("link"), str):
            if (c := cible(n["link"])):
                n["link"] = c
            elif not re.match(r"^(https?://|mailto:|tel:)", n["link"]):
                n.pop("link")
    faits = {n["link"] for n in tous if n.get("link")}
    e = plan["ecrans"][i]
    for nom in plan["navigation"]:   # la barre commune mène partout, même si un autre bouton y va déjà
        for n in tous:
            if (lien := cible(nom)) and n.get("type") == "text" and not n.get("link") and _cle(n.get("text")) == _cle(nom):
                n["link"] = lien
                faits.add(lien)
    for nom in dict.fromkeys(e["vers"] + plan["navigation"]):
        lien = cible(nom)
        if lien and lien not in faits:
            t = next((n for n in tous if n.get("type") == "text" and not n.get("link") and (_cle(n.get("text")) == _cle(nom) or f" {_cle(nom)} " in f" {_cle(n.get('text'))} ")), None)
            if t:
                t["link"] = lien
                faits.add(lien)
    # un écran prévu que rien n'ouvre : le dernier bouton libre y mène, sinon la première image (une carte de liste)
    for nom in e["vers"]:
        if (lien := cible(nom)) and lien not in faits:
            libres = [t for t in tous if t.get("type") == "text" and not t.get("link")
                      and any(r.get("type") == "rect" and not r.get("link") and not str(r.get("name")).startswith(("Champ", "Recherche")) and 24 <= r["h"] <= 80 and _dans(t, r) for r in tous)]
            n = libres[-1] if libres else next((x for x in tous if x.get("type") == "image" and not x.get("link")), None)
            if n:
                n["link"] = lien
                faits.add(lien)
    # le bouton entier est cliquable, pas seulement son texte
    for t in [n for n in tous if n.get("type") in ("text", "icon") and n.get("link")]:
        autour = [r for r in tous if r.get("type") == "rect" and not r.get("link") and r["h"] <= 140 and r["w"] < cadre["w"] * .98
                  and _dans(t, r)]
        if autour:
            min(autour, key=lambda r: r["w"] * r["h"])["link"] = t["link"]
    return cadre


def pour_code(doc: dict, pages: dict[str, str]) -> dict:
    """Copie du design où les liens entre écrans pointent vers les pages exportées (pages : id de cadre → fichier)."""
    import copy
    doc = copy.deepcopy(doc)
    premiere = next(iter(pages.values()), "#")
    vient = {}   # écran → premier écran qui y mène : là où « retour » ramène dans une page simple
    for f in doc["frames"]:
        for n in design.walk(f["children"]):
            if str(n.get("link") or "").startswith("#ecran:"):
                vient.setdefault(n["link"][7:], f["id"])
    for f in doc["frames"]:
        for n in design.walk(f["children"]):
            l = str(n.get("link") or "")
            if l == RETOUR:
                n["link"] = pages.get(vient.get(f["id"], ""), premiere)
            elif l.startswith("#ecran:"):
                n["link"] = pages.get(l[7:], "#")
    return doc
