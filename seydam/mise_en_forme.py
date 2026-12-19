"""Mise en forme d'un document Word ouvert par documents.Word : caractères, paragraphes, styles, cellules et page.

Une opération « format » vise des blocs (ids), un passage (from/to ou text), une cellule (row/col), tous les blocs d'un type
(type et level : le style du document est changé, les prochains titres suivront) ou tout le document (all).
"""
from __future__ import annotations

import copy
import hashlib
import re

from .documents import DocumentError

ALIGN = {"left": "left", "center": "center", "right": "right", "justify": "both"}
SURLIGNE = {"none": None, "yellow": "yellow", "green": "green", "cyan": "cyan", "pink": "magenta", "gray": "lightGray"}
PAGES = {"A3": (29.7, 42.0), "A4": (21.0, 29.7), "A5": (14.8, 21.0), "Letter": (21.59, 27.94), "Legal": (21.59, 35.56)}
CAR = ("font", "size", "color", "highlight", "bold", "italic", "underline", "strike")
PAR = ("align", "line", "before", "after", "indent")


def _nombre(o: dict, k: str, mini: float, maxi: float) -> float:
    try:
        v = float(str(o[k]).replace(",", "."))
    except ValueError:
        v = float("nan")
    if not mini <= v <= maxi:
        raise DocumentError(f"{k} doit être un nombre entre {mini:g} et {maxi:g}")
    return v


def couleur(v) -> str:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})", str(v).strip())
    if not m:
        raise DocumentError("une couleur s'écrit en hexadécimal, par exemple #1F5C8B")
    h = m[1].upper()
    return h if len(h) == 6 else "".join(c * 2 for c in h)


def _propres(o: dict) -> dict:
    """Propriétés vérifiées avant de toucher au document."""
    p: dict = {}
    for k in ("bold", "italic", "underline", "strike"):
        if o.get(k) is not None:
            p[k] = bool(o[k]) and str(o[k]).lower() != "false"
    if o.get("font"):
        p["font"] = re.sub(r"[^\w .\-+&']", "", str(o["font"]))[:60].strip()
        if not p["font"]:
            raise DocumentError("nom de police invalide")
    if o.get("size") is not None:
        p["size"] = _nombre(o, "size", 4, 200)
    if o.get("color"):
        p["color"] = "auto" if o["color"] == "auto" else couleur(o["color"])
    if o.get("highlight"):
        if o["highlight"] not in SURLIGNE:
            raise DocumentError("surlignage possible : " + ", ".join(SURLIGNE))
        p["highlight"] = o["highlight"]
    if o.get("align"):
        if o["align"] not in ALIGN:
            raise DocumentError("alignement possible : " + ", ".join(ALIGN))
        p["align"] = o["align"]
    for k, a, b in (("line", 0.5, 5), ("before", 0, 200), ("after", 0, 200), ("indent", 0, 15)):
        if o.get(k) is not None:
            p[k] = _nombre(o, k, a, b)
    if o.get("fill"):
        p["fill"] = None if o["fill"] == "none" else couleur(o["fill"])
    if o.get("clear"):
        p["clear"] = True
    if not p:
        raise DocumentError("aucune mise en forme demandée (font, size, color, highlight, bold, italic, underline, strike, align, line, before, after, indent, fill, clear)")
    return p


def _font(font, p: dict, q) -> None:
    from docx.enum.text import WD_COLOR_INDEX
    from docx.shared import Pt, RGBColor
    if "font" in p:
        font.name = p["font"]
        rf = font._element.rPr.find(q("w:rFonts"))
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            rf.attrib.pop(q(a), None)
        for a in ("w:cs", "w:eastAsia"):
            rf.set(q(a), p["font"])
    if "size" in p:
        font.size = Pt(p["size"])
        cs = font._element.rPr.find(q("w:szCs"))
        if cs is not None:
            cs.set(q("w:val"), str(round(p["size"] * 2)))
    if "color" in p:
        if p["color"] == "auto":
            font.color.rgb = None
        else:
            font.color.rgb = RGBColor.from_string(p["color"])
    if "highlight" in p:
        font.highlight_color = {"yellow": WD_COLOR_INDEX.YELLOW, "green": WD_COLOR_INDEX.BRIGHT_GREEN, "cyan": WD_COLOR_INDEX.TURQUOISE,
                                "pink": WD_COLOR_INDEX.PINK, "gray": WD_COLOR_INDEX.GRAY_25}.get(p["highlight"])
    for k in ("bold", "italic", "underline", "strike"):
        if k in p:
            setattr(font, k, p[k])


def _par(fmt, p: dict) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    from docx.shared import Cm, Pt
    if "align" in p:
        fmt.alignment = {"left": A.LEFT, "center": A.CENTER, "right": A.RIGHT, "justify": A.JUSTIFY}[p["align"]]
    if "line" in p:
        fmt.line_spacing = p["line"]
    if "before" in p:
        fmt.space_before = Pt(p["before"])
    if "after" in p:
        fmt.space_after = Pt(p["after"])
    if "indent" in p:
        fmt.left_indent = Cm(p["indent"])


def _runs(p, q) -> list:
    return [r for r in p.iter(q("w:r")) if next((a for a in r.iterancestors() if a.tag == q("w:p")), None) is p]


def _longueur(e, q) -> int:
    if e.tag == q("w:t"):
        return len(e.text or "")
    if e.tag == q("w:br") and e.get(q("w:type")) in ("page", "column"):
        return 0
    return int(e.tag in (q("w:tab"), q("w:br"), q("w:cr"), q("w:noBreakHyphen")))


def _passage(p, a: int, b: int, q) -> list:
    """Morceaux du paragraphe qui couvrent exactement les caractères a à b ; un morceau à cheval est coupé en deux."""
    for pos in (a, b):
        i = 0
        for r in _runs(p, q):
            n = sum(_longueur(e, q) for e in r)
            if i < pos < i + n:
                suite = copy.deepcopy(r)
                for x in list(suite):
                    if x.tag != q("w:rPr"):
                        suite.remove(x)
                k = i
                for e in [x for x in r if x.tag != q("w:rPr")]:
                    m = _longueur(e, q)
                    if k >= pos:
                        suite.append(e)
                    elif k + m > pos:
                        t = copy.deepcopy(e)
                        t.text, e.text = e.text[pos - k:], e.text[:pos - k]
                        for x in (t, e):
                            x.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                        suite.append(t)
                    k += m
                r.addnext(suite)
                break
            i += n
    out, i = [], 0
    for r in _runs(p, q):
        n = sum(_longueur(e, q) for e in r)
        if n and i >= a and i + n <= b:
            out.append(r)
        i += n
    return out


def _nettoyer(p, q) -> None:
    for r in _runs(p, q):
        x = r.find(q("w:rPr"))
        if x is not None:
            for e in list(x):
                if e.tag != q("w:rStyle"):
                    x.remove(e)
    ppr = p.find(q("w:pPr"))
    if ppr is not None:
        for n in ("w:jc", "w:spacing", "w:ind", "w:shd"):
            e = ppr.find(q(n))
            if e is not None:
                ppr.remove(e)


def _paragraphe(w, p, pr: dict, runs: list | None = None) -> None:
    """Mise en forme directe d'un paragraphe entier, ou de quelques-uns de ses morceaux."""
    from docx.text.paragraph import Paragraph
    from docx.text.run import Run
    para = Paragraph(p, w.doc._body)
    if pr.get("clear") and runs is None:
        _nettoyer(p, w.qn)
    car = {k: pr[k] for k in CAR if k in pr}
    if car:
        for r in _runs(p, w.qn) if runs is None else runs:
            _font(Run(r, para).font, car, w.qn)
    if runs is None:
        _par(para.paragraph_format, pr)


def _ancre(v, defaut: int) -> int:
    return int(v) if v is not None else defaut


def aplatir(o: dict) -> dict:
    """Un modèle range parfois les réglages dans un sous-objet ou donne un type au pluriel : on comprend quand même."""
    out: dict = {}
    for k, v in o.items():
        if isinstance(v, dict):
            out = {**aplatir(v), **out}
        else:
            out[k] = v
    m = re.fullmatch(r"(?:heading|titre)s?[ _-]?([1-6])", str(out.get("type") or ""), re.I)
    if m:
        out.update(type="heading", level=int(m[1]))
    return out


def du_modele(ops: list[dict], diapos: bool = False) -> tuple[list[dict], str]:
    """Demandes d'un modèle remises d'aplomb : réglages rangés au mauvais endroit, valeurs « vides » ajoutées sans raison.
    Renvoie aussi ce qui sera vraiment appliqué, pour que sa réponse dise vrai."""
    out, dit = [], []
    for o in ops:
        if not isinstance(o, dict):
            out.append(o)
            continue
        op = o.get("op")
        if op not in ("format", "page", "style", "replace"):
            out.append(o)
            continue
        if op in ("format", "page"):
            o = aplatir(o)
        if op == "page":
            out.append(o)
            dit.append("page : " + ", ".join(f"{k}={v}" for k, v in o.items() if k in ("size", "orientation", "margin", "top", "bottom", "left", "right")))
            continue
        # un schéma rempli en entier : plusieurs « false » ou des zéros qui accompagnent un vrai réglage ne sont pas une demande
        faux = [k for k in ("bold", "italic", "underline", "strike", "clear", "all") if o.get(k) is False]
        reel = [k for k in (*CAR, *PAR, "fill") if o.get(k) not in (None, False, 0, 0.0, "", "none")]
        if len(faux) > 1 or (faux and reel):
            o = {k: v for k, v in o.items() if k not in faux}
        if isinstance(o.get("line"), (int, float)) and o["line"] < 0.5:
            o = {k: v for k, v in o.items() if k != "line"}
        if diapos and op == "format" and len(reel) > 1 and str(o.get("fill", "")).lower() in ("#ffffff", "#fff") and o.get("row") is None and o.get("col") is None:
            o = {k: v for k, v in o.items() if k != "fill"}      # un fond blanc jamais demandé cacherait la diapositive
        if op == "replace" and isinstance(o.get("text"), str) and "\\n" in o["text"] and "\n" not in o["text"]:
            o = {**o, "text": o["text"].replace("\\n", "\n").replace("\\t", "\t")}      # retours à la ligne écrits en toutes lettres
        if diapos and op == "replace" and isinstance(o.get("text"), str) and "\t" not in o["text"]:
            o = {**o, "niveaux": True}                           # sous-puces oubliées : celles d'avant sont gardées
        if reel:
            o = {k: v for k, v in o.items() if not (k in ("before", "after", "indent") and v in (0, 0.0)) and v != ""}
        regl = {k: o[k] for k in (*CAR, *PAR, "fill", "clear") if k in o}
        if op != "format":
            out.append({k: v for k, v in o.items() if k not in regl})
            if not regl or o.get("id") is None:
                continue
            o = {"op": "format", "id": o["id"], **regl}         # « style » avec une police ou une couleur
            if op == "style" and not out[-1].get("type"):
                out.pop()
        out.append(o)
        ou = "tout le document" if o.get("all") else f"blocs {o.get('ids') or [o['id']]}" if o.get("ids") or o.get("id") is not None else f"diapositive {o['slide']}" if o.get("slide") is not None else f"tous les « {o.get('type')} {o.get('level') or ''} »"
        ou += f", seulement « {o['text']} »" if o.get("text") else f", ligne {o['row']}" if o.get("row") is not None else " en entier" if not o.get("all") else ""
        dit.append(f"{ou} : " + ", ".join(f"{k}={v}" for k, v in regl.items()))
    return out, " ; ".join(dit)[:900]


def _clair(hexa: str) -> bool:
    r, g, b = (int(hexa[i:i + 2], 16) for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b > 140


def appliquer(w, o: dict) -> int:
    """Une opération « format ». Renvoie le nombre d'éléments changés."""
    o = aplatir(o)
    q, pr = w.qn, _propres(o)
    if o.get("all"):
        ps = [p for p in w.corps.iter(q("w:p"))]
        for p in ps:
            _paragraphe(w, p, pr)
        return len(ps)
    ids = o.get("ids") if isinstance(o.get("ids"), list) else [o["id"]] if o.get("id") is not None else None
    if ids is None:
        if not o.get("type"):
            raise DocumentError("dis quoi mettre en forme : ids, type (et level) ou all")
        return _type(w, str(o["type"]), int(o.get("level") or 1), pr)
    n = 0
    for i in ids:
        e = w._bloc(i)
        if e.tag == q("w:tbl"):
            n += _table(w, e, o, pr)
            continue
        if e.tag != q("w:p"):
            raise DocumentError(f"le bloc {i} se met en forme dans Word")
        n += _bloc(w, e, o, pr)
    if not n:
        raise DocumentError("passage introuvable dans ce bloc")
    return n


def _bloc(w, p, o: dict, pr: dict) -> int:
    t = w._texte(p)
    if o.get("text"):
        zones = [(m.start(), m.end()) for m in re.finditer(re.escape(str(o["text"])), t)]
    elif o.get("from") is not None:
        a, b = max(0, int(o["from"])), min(len(t), _ancre(o.get("to"), len(t)))
        zones = [(a, b)] if a < b else []
    else:
        _paragraphe(w, p, pr)
        return 1
    if zones and w._obstacle(p) in ("suivi", "champ"):
        raise DocumentError("ce passage est protégé : mets en forme le bloc entier, ou modifie-le dans Word")
    for a, b in zones:
        _paragraphe(w, p, pr, _passage(p, a, b, w.qn))
    if zones and any(k in pr for k in PAR):
        _paragraphe(w, p, {k: pr[k] for k in PAR if k in pr})
    return len(zones)


def _table(w, tbl, o: dict, pr: dict) -> int:
    from docx.oxml import OxmlElement
    q, n = w.qn, 0
    if pr.get("fill") and "color" not in pr:        # le texte reste lisible sur le nouveau fond
        pr = {**pr, "color": "auto" if _clair(pr["fill"]) else "FFFFFF"}
    for l, r in enumerate(w._cellules(tbl)):
        for c, tc in enumerate(r):
            if (o.get("row") is not None and int(o["row"]) != l) or (o.get("col") is not None and int(o["col"]) != c):
                continue
            ps = tc.findall(q("w:p"))
            for p in ps:
                if (o.get("text") or o.get("from") is not None) and (len(ps) == 1 or o.get("text")):
                    n += _bloc(w, p, o, pr)
                else:
                    _paragraphe(w, p, pr); n += 1
            if "fill" in pr:
                tp = tc.get_or_add_tcPr()
                x = tp.find(q("w:shd"))
                if x is not None:
                    tp.remove(x)
                if pr["fill"]:
                    x = OxmlElement("w:shd")
                    for k, v in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", pr["fill"])):
                        x.set(q(k), v)
                    suivant = next((y for y in (tp.find(q(s)) for s in ("w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark")) if y is not None), None)
                    suivant.addprevious(x) if suivant is not None else tp.append(x)
    return n


def _type(w, t: str, niveau: int, pr: dict) -> int:
    """Tous les blocs d'un type. Titres, listes et citations : c'est leur style qui change."""
    q = w.qn
    ps = [e for e in w.els if e.tag == q("w:p") and e.getparent() is not None and w._type(e)["type"] == t and (t != "heading" or w._type(e)["level"] == niveau)]
    nom = w._nom_style(t, niveau)
    if not nom or pr.get("clear"):
        if not ps:
            raise DocumentError("aucun bloc de ce type dans le document")
        for p in ps:
            _paragraphe(w, p, pr)
        return len(ps)
    st = w.doc.styles[nom]
    _font(st.font, pr, q)
    _par(st.paragraph_format, pr)
    vise = {"font": ("w:rFonts",), "size": ("w:sz", "w:szCs"), "color": ("w:color",), "highlight": ("w:highlight",), "bold": ("w:b", "w:bCs"),
            "italic": ("w:i", "w:iCs"), "underline": ("w:u",), "strike": ("w:strike",)}
    for p in ps:                        # une mise en forme directe cacherait le nouveau style
        if w._style(p)[1].lower() != nom.lower():
            _paragraphe(w, p, pr)       # style maison (« Titre » du document, par exemple)
            continue
        for r in _runs(p, q):
            x = r.find(q("w:rPr"))
            for k, noms in vise.items():
                for m in noms if k in pr and x is not None else ():
                    y = x.find(q(m))
                    if y is not None:
                        x.remove(y)
        ppr = p.find(q("w:pPr"))
        y = ppr.find(q("w:jc")) if ppr is not None and "align" in pr else None
        if y is not None:
            ppr.remove(y)
    return max(1, len(ps))


def page(w) -> dict:
    """Réglages de la première section, en centimètres."""
    s = w.doc.sections[0]
    cm = lambda v: round((v or 0) / 360000, 2)
    l, h = cm(s.page_width), cm(s.page_height)
    nom = next((k for k, (a, b) in PAGES.items() if abs(min(l, h) - a) < 0.15 and abs(max(l, h) - b) < 0.15), "")
    return {"size": nom, "orientation": "landscape" if l > h else "portrait",
            **{k: cm(getattr(s, f"{k}_margin")) for k in ("top", "bottom", "left", "right")}}


def regler_page(w, o: dict) -> int:
    o = aplatir(o)
    from docx.enum.section import WD_ORIENT
    from docx.shared import Cm
    vu = False
    if o.get("size") and o["size"] not in PAGES:
        raise DocumentError("formats possibles : " + ", ".join(PAGES))
    if o.get("orientation") and o["orientation"] not in ("portrait", "landscape"):
        raise DocumentError("orientation possible : portrait, landscape")
    if o.get("margin") is not None:
        o = {**{k: o["margin"] for k in ("top", "bottom", "left", "right")}, **o}
    marges = {k: _nombre(o, k, 0, 10) for k in ("top", "bottom", "left", "right") if o.get(k) is not None}
    for s in w.doc.sections:
        l, h = s.page_width, s.page_height
        if o.get("size"):
            a, b = (Cm(x) for x in PAGES[o["size"]])
            l, h = (b, a) if (l or 0) > (h or 0) else (a, b)
            vu = True
        if o.get("orientation"):
            paysage = o["orientation"] == "landscape"
            l, h = (max(l, h), min(l, h)) if paysage else (min(l, h), max(l, h))
            s.orientation = WD_ORIENT.LANDSCAPE if paysage else WD_ORIENT.PORTRAIT
            vu = True
        if l - Cm(marges.get("left", (s.left_margin or 0) / 360000)) - Cm(marges.get("right", (s.right_margin or 0) / 360000)) < Cm(2):
            raise DocumentError("ces marges ne laissent plus de place au texte")
        s.page_width, s.page_height = l, h
        for k, v in marges.items():
            setattr(s, f"{k}_margin", Cm(v)); vu = True
    if not vu:
        raise DocumentError("donne size, orientation ou une marge (top, bottom, left, right, en centimètres)")
    return 1


def empreintes(w) -> dict[int, str]:
    """Empreinte de chaque bloc, mise en forme comprise, pour montrer ce qui n'a changé que d'aspect."""
    from lxml import etree
    return {i: hashlib.sha256(re.sub(rb' w:rsid\w*="[^"]*"', b"", etree.tostring(e))).hexdigest()[:16] for i, e in w.num.items()}
