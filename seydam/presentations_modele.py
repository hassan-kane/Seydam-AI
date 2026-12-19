"""Création de diapositives : un modèle 16:9 sobre dont tout le dessin vient du thème (couleurs et polices se changent d'un coup),
et des dispositions simples : ouverture, intercalaire, puces, deux colonnes, tableau, graphique.
"""
from __future__ import annotations

import io
import re

from .documents import DocumentError, brut
from .presentations import EMU, _q, ecrire_texte

L169, H169 = 12192000, 6858000
THEME = {"dk1": "1F2430", "lt1": "FFFFFF", "dk2": "1F3A5F", "lt2": "F3F5F8", "accent1": "1F5C8B", "accent2": "E08A1E", "accent3": "2E8B6F",
         "accent4": "B5462F", "accent5": "6B5CA5", "accent6": "7A8797", "hlink": "1F5C8B", "folHlink": "6B5CA5"}
DISPO = {"title": (0, ("title slide", "diapositive de titre")), "content": (1, ("title and content", "titre et contenu")), "section": (2, ("section header", "titre de section")),
         "two": (3, ("two content", "deux contenus")), "title_only": (5, ("title only", "titre seul")), "blank": (6, ("blank", "vide"))}
AUTRES_NOMS = {"titre": "title", "cover": "title", "title_slide": "title", "two_columns": "two", "two_content": "two", "bullets": "content", "title_and_content": "content", "vide": "blank"}


def _zone(p) -> str:
    return str(p.placeholder_format.type).split()[0] if p.is_placeholder else ""


def theme(prs, couleurs: dict, titres: str | None = None, textes: str | None = None) -> None:
    """Couleurs et polices du thème de chaque masque : toute la présentation suit."""
    from lxml import etree
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for m in prs.slide_masters:
        part = next((r.target_part for r in m.part.rels.values() if r.reltype.endswith("/theme")), None)
        if part is None:
            continue
        x = etree.fromstring(part.blob)
        sch = x.find(f".//{a}clrScheme")
        for k, v in couleurs.items():
            e = sch.find(a + k) if sch is not None else None
            if e is not None:
                for y in list(e):
                    e.remove(y)
                etree.SubElement(e, a + "srgbClr").set("val", v)
        for nom, pol in (("majorFont", titres), ("minorFont", textes)):
            e = x.find(f".//{a}{nom}/{a}latin")
            if pol and e is not None:
                e.attrib.clear(); e.set("typeface", pol)
        part._blob = etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)


def _place(sh, x, y, w, h) -> None:
    sh.left, sh.top, sh.width, sh.height = (int(v) for v in (x, y, w, h))


def _aplat(hote, x, y, w, h, col: str) -> None:
    """Rectangle décoratif derrière le texte, à une couleur du thème."""
    from lxml import etree
    arbre = hote.shapes._spTree
    nid = max([int(v) for v in arbre.xpath(".//p:cNvPr/@id")] + [1]) + 1
    arbre.insert(2, etree.fromstring(
        '<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f'<p:nvSpPr><p:cNvPr id="{nid}" name="Aplat {nid}"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{int(x)}" y="{int(y)}"/><a:ext cx="{int(w)}" cy="{int(h)}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:schemeClr val="{col}"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="fr-FR"/></a:p></p:txBody></p:sp>', arbre.getroottree().parser))


def _style(sh, taille: int, gras: bool, ancre: str) -> None:
    """Texte clair d'une ouverture ou d'un intercalaire."""
    tx = sh.text_frame._txBody
    ls = tx.find(_q("a:lstStyle"))
    for x in list(ls):
        ls.remove(x)
    n = ls.makeelement(_q("a:lvl1pPr"), {"marL": "0", "indent": "0", "algn": "l"}); ls.append(n)
    n.append(n.makeelement(_q("a:buNone"), {}))
    d = n.makeelement(_q("a:defRPr"), {"sz": str(taille * 100), "b": str(int(gras)), "cap": "none"}); n.append(d)
    f = d.makeelement(_q("a:solidFill"), {}); d.append(f)
    f.append(f.makeelement(_q("a:schemeClr"), {"val": "bg1"}))
    tx.find(_q("a:bodyPr")).set("anchor", ancre)


def modele(clair: bool = False):
    """Présentation vide, 16:9. clair : la couleur principale est trop claire pour porter du texte blanc."""
    from pptx import Presentation
    prs = Presentation()
    prs.slide_width, prs.slide_height = L169, H169
    theme(prs, THEME, "Calibri", "Calibri")
    m, marge = prs.slide_master, int(1.6 * EMU)
    larg, corps_y, corps_h = L169 - 2 * marge, 3.4 * EMU, H169 - 5.4 * EMU
    # masque : titre à gauche, corps en dessous, pied discret, filet de couleur en haut
    t = {_zone(p): p for p in m.placeholders}
    _place(t["TITLE"], marge, 0.9 * EMU, larg, 1.9 * EMU)
    _place(t["BODY"], marge, corps_y, larg, corps_h)
    _place(t["DATE"], marge, H169 - 1.5 * EMU, 6 * EMU, 0.8 * EMU)
    _place(t["FOOTER"], L169 / 2 - 6 * EMU, H169 - 1.5 * EMU, 12 * EMU, 0.8 * EMU)
    _place(t["SLIDE_NUMBER"], L169 - marge - 4 * EMU, H169 - 1.5 * EMU, 4 * EMU, 0.8 * EMU)
    t["TITLE"].text_frame._txBody.find(_q("a:bodyPr")).set("anchor", "b")
    st = m._element.find(_q("p:txStyles"))
    d = st.find(_q("p:titleStyle")).find(_q("a:lvl1pPr")); d.set("algn", "l")
    dr = d.find(_q("a:defRPr")); dr.set("sz", "3000"); dr.set("b", "1"); dr.find(_q("a:solidFill"))[0].set("val", "tx2")
    for k, sz in enumerate((2000, 1800, 1600, 1400, 1400), 1):
        e = st.find(_q("p:bodyStyle")).find(_q(f"a:lvl{k}pPr"))
        e.find(_q("a:defRPr")).set("sz", str(sz))
        av = e.find(_q("a:spcBef"))
        if av is not None:
            for x in list(av):
                av.remove(x)
            av.append(av.makeelement(_q("a:spcPts"), {"val": "900" if k == 1 else "400"}))
        bu = e.makeelement(_q("a:buClr"), {}); bu.append(bu.makeelement(_q("a:schemeClr"), {"val": "accent1"}))
        next(x for x in e if x.tag in (_q("a:buFont"), _q("a:buChar"), _q("a:defRPr"))).addprevious(bu)
    _aplat(m, 0, 0, L169, 0.22 * EMU, "accent1")
    for i, l in enumerate(prs.slide_layouts):
        for sh in l.placeholders:               # zones à la place du masque ; celles des dispositions rares, élargies
            xf = sh._element.spPr.find(_q("a:xfrm"))
            if xf is not None and i < 7:
                sh._element.spPr.remove(xf)
            elif xf is not None:
                sh.left, sh.width = int(sh.left * L169 / 9144000), int(sh.width * L169 / 9144000)
    for i, fond, taille in ((0, "tx2", 44), (2, "tx2" if clair else "accent1", 38)):        # ouverture et intercalaire : pleine couleur, texte clair
        l = prs.slide_layouts[i]
        p = {_zone(x): x for x in l.placeholders}
        l._element.set("showMasterSp", "0")
        titre, sous = p.get("CENTER_TITLE") or p["TITLE"], p.get("SUBTITLE") or p["BODY"]
        _place(titre, 2.2 * EMU, 5.2 * EMU, L169 - 4.4 * EMU, 4.4 * EMU); _style(titre, taille, True, "b")
        _place(sous, 2.2 * EMU, 10.3 * EMU, L169 - 4.4 * EMU, 3.2 * EMU); _style(sous, 20, False, "t")
        for k in ("DATE", "FOOTER", "SLIDE_NUMBER"):
            l.shapes._spTree.remove(p[k]._element)
        _aplat(l, 2.45 * EMU, 9.85 * EMU, 3.2 * EMU, 0.14 * EMU, "accent2")
        _aplat(l, 0, 0, L169, H169, fond)
    demi = (larg - EMU) // 2
    for k, x in enumerate(x for x in prs.slide_layouts[3].placeholders if x.placeholder_format.idx in (1, 2)):
        _place(x, marge + k * (demi + EMU), corps_y, demi, corps_h)
        ls = x.text_frame._txBody.find(_q("a:lstStyle"))
        for y in list(ls):
            ls.remove(y)
    return prs


def nouveau(diapos: list[dict], titre: str = "", charte: dict | None = None) -> bytes:
    if diapos is not None and not isinstance(diapos, list):
        raise DocumentError("slides est une liste de diapositives")
    if charte:
        from .charte import presentation
        prs = presentation(charte)
    else:
        prs = modele()
    for d in diapos or [{"layout": "title", "title": titre or "Présentation"}]:
        ajouter(prs, d)
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


def _lignes(d: dict) -> str:
    """Puces d'une diapositive, sous-puces comprises, quelle que soit la façon dont le modèle les décrit."""
    v = next((d[k] for k in ("bullets", "items", "content", "text", "body") if d.get(k)), "")
    if isinstance(v, str):
        v = v.strip("\n").split("\n")
    out: list[str] = []

    def marche(l, n):
        for x in l:
            if isinstance(x, list):
                marche(x, n + 1)
            elif isinstance(x, dict):
                out.append("\t" * n + str(x.get("text") or x.get("title") or ""))
                marche(x.get("items") or x.get("bullets") or x.get("children") or [], n + 1)
            else:
                s = str(x).expandtabs(2)
                k = len(s) - len(s.lstrip())
                out.append("\t" * min(n + k // 2, 4) + re.sub(r"^[-•*]\s+", "", s.strip()).replace("\n", "\v"))
    marche(v if isinstance(v, list) else [v], 0)
    return "\n".join(out)


def _remplir(z, texte: str, prs) -> None:
    from pptx.enum.text import MSO_AUTO_SIZE
    ecrire_texte(z.text_frame._txBody, texte)
    par_ligne = 95 if (z.width or 0) > prs.slide_width * 0.6 else 45
    haut = sum(1 + len(brut(l)) // par_ligne for l in texte.split("\n"))
    if haut > 9:                                # beaucoup de texte : il rétrécit au lieu de déborder
        z.text_frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
        z.text_frame._txBody.find(_q("a:bodyPr")).find(_q("a:normAutofit")).set("fontScale", str(max(50000, int(100000 * (9 / haut) ** 0.55))))


def _disposition(l, nom: str, rang: int, noms: tuple):
    """Disposition voulue : par son nom, sinon par ses zones (les modèles d'entreprise ont leurs propres noms), sinon par son rang."""
    x = next((x for x in l if x.name.lower() in noms), None)
    if x is not None:
        return x
    veut = {"title": ("ctrTitle", 0), "section": ("title", 1), "content": ("title", 1), "two": ("title", 2), "title_only": ("title", 0), "blank": (None, 0)}[nom]
    for x in l:
        z = [str(p._element.xpath(".//p:nvPr/p:ph/@type")[:1] or "obj") for p in x.placeholders]
        titre = next((t for t in ("ctrTitle", "title") if any(t in y for y in z)), None)
        corps = sum(any(t in y for t in ("obj", "body")) for y in z)
        if titre == veut[0] and (corps == veut[1] or nom == "title"):
            return x
    return l[min(rang, len(l) - 1)]


def ajouter(prs, d: dict):
    """Ajoute une diapositive à la fin et la renvoie."""
    if not isinstance(d, dict):
        raise DocumentError("chaque diapositive est un objet {layout, title, …}")
    col = d.get("columns") if isinstance(d.get("columns"), list) and len(d["columns"]) >= 2 else None
    graph = d.get("chart") if isinstance(d.get("chart"), dict) else None
    rows = d.get("rows") or d.get("table")
    if isinstance(rows, dict):                  # {headers, rows}, comme pour Excel
        rows = ([rows["headers"]] if rows.get("headers") else []) + list(rows.get("rows") or [])
    elif rows and d.get("headers"):
        rows = [d["headers"], *rows]
    txt = _lignes(d)
    nom = str(d.get("layout") or "").lower().replace("-", "_").replace(" ", "_")
    nom = AUTRES_NOMS.get(nom, nom)
    if col:
        nom = "two"
    elif graph or rows:
        nom = "two" if txt else "title_only"
    elif nom not in ("title", "section", "blank"):
        nom = "content" if txt else "section" if d.get("title") else "blank"
    rang, noms = DISPO[nom]
    l = prs.slide_layouts
    s = prs.slides.add_slide(_disposition(l, nom, rang, noms))
    zones = sorted((p for p in s.placeholders if _zone(p) not in ("DATE", "FOOTER", "SLIDE_NUMBER") and p.has_text_frame), key=lambda p: p.placeholder_format.idx)
    titre = next((p for p in zones if _zone(p) in ("TITLE", "CENTER_TITLE")), None)
    corps = [p for p in zones if p is not titre]
    if titre is not None and d.get("title"):
        ecrire_texte(titre.text_frame._txBody, str(d["title"]).replace("\n", "\v"))
    if nom in ("title", "section"):
        if corps and (d.get("subtitle") or txt):
            ecrire_texte(corps[0].text_frame._txBody, str(d.get("subtitle") or txt))
    elif col:
        for z, c in zip(corps, col):
            t = _lignes(c if isinstance(c, dict) else {"bullets": c})
            _remplir(z, (f"**{brut(str(c['title']))}**\n" if isinstance(c, dict) and c.get("title") else "") + t, prs)
            if isinstance(c, dict) and c.get("title"):          # titre de colonne : sans puce
                pp = z.text_frame.paragraphs[0]._p.get_or_add_pPr()
                pp.set("marL", "0"); pp.set("indent", "0")
                if pp.find(_q("a:buNone")) is None:
                    pp.append(pp.makeelement(_q("a:buNone"), {}))
    elif txt and corps:
        _remplir(corps[0], txt, prs)
    if graph or rows:
        z = corps[1] if len(corps) > 1 else None
        contenu(s, {**graph, "kind": "chart"} if graph else {"kind": "table", "rows": rows},
                [z.left, z.top, z.width, z.height] if z is not None else [int(1.6 * EMU), int(prs.slide_height * 0.2), prs.slide_width - int(3.2 * EMU), int(prs.slide_height * 0.68)])
    for p in list(s.placeholders):              # une zone vide afficherait « Cliquez pour ajouter du texte »
        if p.has_text_frame and not p.text_frame.text.strip():
            p._element.getparent().remove(p._element)
    if d.get("notes"):
        s.notes_slide.notes_text_frame.text = brut(str(d["notes"]))
    return s


def contenu(s, o: dict, boite: list[int]) -> None:
    """Zone de texte, tableau ou graphique posé sur une diapositive, aux couleurs du thème."""
    from pptx.util import Pt
    genre = o.get("kind") or ("table" if o.get("rows") else "chart" if o.get("series") else "text")
    if genre == "text":
        t = _lignes(o)
        if not t.strip():
            raise DocumentError("donne le texte (text) de la nouvelle zone")
        z = s.shapes.add_textbox(*boite)
        z.text_frame.word_wrap = True
        ecrire_texte(z.text_frame._txBody, t)
        for r in (r for p in z.text_frame.paragraphs for r in p.runs):
            r.font.size = Pt(18)
    elif genre == "table":
        _tableau(s, o.get("rows"), boite)
    elif genre == "chart":
        _graphique(s, o, boite)
    else:
        raise DocumentError("zone possible : text, table ou chart")


def _accent1(s) -> str:
    """Valeur de la couleur principale du thème (pour choisir un texte lisible dessus)."""
    part = next((r.target_part for r in s.slide_layout.slide_master.part.rels.values() if r.reltype.endswith("/theme")), None)
    m = re.search(rb"<a:accent1>\s*<a:srgbClr val=\"([0-9A-Fa-f]{6})\"", part.blob) if part is not None else None
    return m[1].decode() if m else THEME["accent1"]


def _tableau(s, rows, boite) -> None:
    from pptx.enum.dml import MSO_THEME_COLOR as C
    from pptx.util import Pt
    if not isinstance(rows, list) or not rows or not all(isinstance(r, list) and r for r in rows) or len(rows) > 60 or max(map(len, rows)) > 20:
        raise DocumentError("rows : 1 à 60 lignes de 1 à 20 cellules, la première contient les en-têtes")
    from .charte import texte_sur
    larg, sur = max(map(len, rows)), C.BACKGROUND_1 if texte_sur(_accent1(s)) == "FFFFFF" else C.TEXT_1
    t = s.shapes.add_table(len(rows), larg, boite[0], boite[1], boite[2], min(boite[3], int(1.1 * EMU) * len(rows))).table
    taille = Pt(16 if len(rows) <= 8 and larg <= 5 else 13 if len(rows) <= 14 else 10)
    for i, r in enumerate(rows):
        for j in range(larg):
            c = t.cell(i, j)
            ecrire_texte(c._tc.get_or_add_txBody(), str(r[j]) if j < len(r) and r[j] is not None else "")
            c.fill.solid(); c.fill.fore_color.theme_color = C.ACCENT_1 if i == 0 else C.BACKGROUND_1 if i % 2 else C.BACKGROUND_2
            for x in (x for p in c.text_frame.paragraphs for x in p.runs):
                x.font.size, x.font.color.theme_color = taille, sur if i == 0 else C.TEXT_1
                if i == 0:
                    x.font.bold = True


def _graphique(s, o: dict, boite) -> None:
    from pptx.chart.data import CategoryChartData
    from pptx.enum.dml import MSO_THEME_COLOR as C
    from pptx.enum.chart import XL_CHART_TYPE as X, XL_LEGEND_POSITION
    from pptx.util import Pt
    types = {"column": X.COLUMN_CLUSTERED, "bar": X.BAR_CLUSTERED, "line": X.LINE_MARKERS, "pie": X.PIE, "area": X.AREA, "doughnut": X.DOUGHNUT}
    t = str(o.get("type") or "column").lower()
    if t not in types:
        raise DocumentError("graphiques possibles : " + ", ".join(types))
    cat, series = o.get("categories") or o.get("labels"), o.get("series")
    if isinstance(series, dict):
        series = [{"name": k, "values": v} for k, v in series.items()]
    if not isinstance(cat, list) or not cat or not isinstance(series, list) or not series or not all(isinstance(x, dict) for x in series):
        raise DocumentError("un graphique a besoin de categories et de series [{name, values}]")
    cd = CategoryChartData()
    cd.categories = [str(c) for c in cat]
    for x in series:
        try:
            v = [None if y is None else float(re.sub(r"[\s\u00a0\u202f%€$]", "", str(y)).replace(",", ".")) for y in (x.get("values") or x.get("data"))]
        except (TypeError, ValueError):
            raise DocumentError("les valeurs d'un graphique sont des nombres") from None
        if len(v) != len(cat):
            raise DocumentError(f"la série « {x.get('name')} » a {len(v)} valeurs pour {len(cat)} catégories")
        cd.add_series(str(x.get("name") or ""), v)
    ch = s.shapes.add_chart(types[t], *boite, cd).chart
    ch.font.size = Pt(14)
    ch.has_legend = len(series) > 1 or t in ("pie", "doughnut")
    if ch.has_legend:
        ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    if t in ("pie", "doughnut"):
        pl = ch.plots[0]
        pl.has_data_labels = True
        pl.data_labels.show_percentage, pl.data_labels.show_value = True, False
        pl.data_labels.number_format, pl.data_labels.number_format_is_linked = "0%", False
        pl.data_labels.font.size, pl.data_labels.font.bold = Pt(16), True
        pl.data_labels.font.color.theme_color = C.BACKGROUND_1
    else:                                           # quadrillage discret, pas de trait d'axe sur les valeurs
        gr = ch.value_axis.major_gridlines.format.line
        gr.color.theme_color, gr.color.brightness, gr.width = C.TEXT_1, 0.8, Pt(0.75)
        ch.value_axis.format.line.fill.background()
        ch.category_axis.format.line.color.theme_color = C.TEXT_1
        ch.category_axis.format.line.color.brightness = 0.6
    ch.has_title = bool(o.get("title"))
    if ch.has_title:
        ch.chart_title.text_frame.text = str(o["title"])
