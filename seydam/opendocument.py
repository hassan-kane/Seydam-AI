"""OpenDocument (.odt, .ods, .odp) : ouvrir et enregistrer, sans dépendre d'une suite bureautique installée.

À l'ouverture, Seydam travaille sur une copie Word, Excel ou PowerPoint (les éditeurs de Seydam gardent leur fichier tel quel) ; à
l'enregistrement, il écrit un fichier OpenDocument. Dans les deux sens passent : le texte et sa mise en forme (gras, italique, souligné,
barré, couleur, taille, police, alignement), les titres, listes, tableaux, images, notes, feuilles, formules et formats de nombre, et la
position des éléments d'une diapositive. Ce qui ne passe pas (graphiques, suivi des modifications, champs, animations…) est signalé.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import zipfile

from lxml import etree as ET

from .documents import DocumentError

VERS = {".odt": ".docx", ".ods": ".xlsx", ".odp": ".pptx"}
DEPUIS = {v: k for k, v in VERS.items()}
MIME = {".odt": "application/vnd.oasis.opendocument.text", ".ods": "application/vnd.oasis.opendocument.spreadsheet",
        ".odp": "application/vnd.oasis.opendocument.presentation"}
_O = "urn:oasis:names:tc:opendocument:xmlns:"
NS = {"office": _O + "office:1.0", "style": _O + "style:1.0", "text": _O + "text:1.0", "table": _O + "table:1.0", "draw": _O + "drawing:1.0",
      "fo": _O + "xsl-fo-compatible:1.0", "svg": _O + "svg-compatible:1.0", "number": _O + "datastyle:1.0", "presentation": _O + "presentation:1.0",
      "manifest": _O + "manifest:1.0", "xlink": "http://www.w3.org/1999/xlink", "of": _O + "of:1.2", "dc": "http://purl.org/dc/elements/1.1/"}
ILLISIBLE = "Document illisible : le fichier est abîmé ou n'est pas un document {ext}."
MAX_XML, MAX_LIGNES, MAX_COLS, MAX_CASES = 120_000_000, 100_000, 1024, 2_000_000


def q(n: str) -> str:
    p, _, t = n.partition(":")
    return f"{{{NS[p]}}}{t}"


def _cm(v, defaut: float = 0.0) -> float:
    """Longueur ODF (« 2.5cm », « 12pt », « 1in »…) en centimètres."""
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(cm|mm|in|pt|pc|px)\s*", str(v or ""))
    return float(m[1]) * {"cm": 1, "mm": .1, "in": 2.54, "pt": 2.54 / 72, "pc": 2.54 / 6, "px": 2.54 / 96}[m[2]] if m else defaut


# ── Lecture ───────────────────────────────────────────────────────────────────
class Odf:
    """Fichier ouvert : contenu, images et styles (avec leur héritage)."""

    def __init__(self, data: bytes, ext: str):
        try:
            self.z = zipfile.ZipFile(io.BytesIO(data))
            if "META-INF/manifest.xml" in self.z.namelist() and b"encryption-data" in self._octets("META-INF/manifest.xml"):
                raise DocumentError("Ce document est protégé par un mot de passe : enlève-le, puis rouvre-le.")
            self.contenu = self._xml("content.xml")
            self.st = self._xml("styles.xml") if "styles.xml" in self.z.namelist() else ET.Element("x")
        except (zipfile.BadZipFile, KeyError, ET.XMLSyntaxError, ValueError, OSError) as e:
            if isinstance(e, DocumentError):
                raise
            raise DocumentError(ILLISIBLE.format(ext=ext)) from e
        self.corps = self.contenu.find(f"{q('office:body')}/*")
        if self.corps is None:
            raise DocumentError(ILLISIBLE.format(ext=ext))
        self.styles, self.listes, self.nombres, self.defauts, self.perdu = {}, {}, {}, {}, set()
        for r in (self.st, self.contenu):
            for s in r.iter(q("style:style")):
                self.styles[(s.get(q("style:family")), s.get(q("style:name")))] = s
            for s in r.iter(q("style:default-style")):
                self.defauts[s.get(q("style:family"))] = s
            for s in r.iter(q("text:list-style")):
                self.listes[s.get(q("style:name"))] = s
            for s in r.iter():
                if isinstance(s.tag, str) and s.tag.startswith("{" + NS["number"]) and s.get(q("style:name")):
                    self.nombres[s.get(q("style:name"))] = s

    def _octets(self, nom: str) -> bytes:
        if self.z.getinfo(nom).file_size > MAX_XML:
            raise ValueError("trop grand")
        return self.z.read(nom)

    def _xml(self, nom: str):
        return ET.fromstring(self._octets(nom), ET.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))

    def image(self, el) -> bytes | None:
        h = el.get(q("xlink:href")) or ""
        try:
            return self._octets(h.removeprefix("./")) if h and "://" not in h else None
        except (KeyError, ValueError):
            return None

    def props(self, famille: str, nom: str | None, defaut: bool = True) -> dict:
        """Propriétés d'un style et de ses parents, à plat : {"fo:font-weight": "bold", …}."""
        chaine, vu = [], set()
        while nom and nom not in vu and (s := self.styles.get((famille, nom))) is not None:
            chaine.append(s); vu.add(nom); nom = s.get(q("style:parent-style-name"))
        if defaut and famille in self.defauts:
            chaine.append(self.defauts[famille])
        out = {}
        for s in reversed(chaine):
            for p in s:
                if isinstance(p.tag, str) and p.tag.endswith("-properties"):
                    for k, v in p.attrib.items():
                        ns, _, t = k[1:].partition("}")
                        pre = next((a for a, b in NS.items() if b == ns), None)
                        if pre:
                            out[f"{pre}:{t}"] = v
            for a in ("data-style-name", "list-style-name", "master-page-name"):
                if s.get(q(f"style:{a}")):
                    out[a] = s.get(q(f"style:{a}"))
        return out


def _couleur(v) -> str | None:
    return v[1:].upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", str(v or "")) else None


def _car(p: dict) -> dict:
    """Mise en forme de caractères, format commun aux trois sortes de documents."""
    t = p.get("fo:font-size") or ""
    return {"b": p.get("fo:font-weight") in ("bold", "600", "700", "800", "900"), "i": p.get("fo:font-style") in ("italic", "oblique"),
            "u": p.get("style:text-underline-style", "none") != "none", "s": p.get("style:text-line-through-style", "none") != "none",
            "c": _couleur(p.get("fo:color")), "t": round(_cm(t) * 72 / 2.54, 1) if t and not t.endswith("%") else None,
            "f": (p.get("style:font-name") or p.get("fo:font-family") or "").strip("'\"") or None, "h": _couleur(p.get("fo:background-color")),
            "v": "sup" if str(p.get("style:text-position", "")).startswith(("super", "33%", "58%")) else "sub" if str(p.get("style:text-position", "")).startswith(("sub", "-")) else None}


_IGNORES = ("annotation", "annotation-end", "tracked-changes", "change", "change-start", "change-end", "bookmark", "bookmark-start", "bookmark-end", "soft-page-break")


def _morceaux(o: Odf, el, base: dict, lien: str | None = None) -> list[tuple]:
    """Contenu d'un paragraphe : [("t", texte, mise en forme, lien) | ("img", octets, largeur, hauteur) | ("br",)]."""
    out = []

    def dit(t, brut=False):
        if t:
            out.append(("t", t if brut else re.sub(r"[\t\r\n ]+", " ", t), _car(base), lien))
    dit(el.text)
    for x in el:
        if isinstance(x.tag, str):
            n = ET.QName(x).localname
            if n == "s":
                dit(" " * min(int(x.get(q("text:c"), "1") or 1), 200), True)
            elif n == "tab":
                dit("\t", True)
            elif n == "line-break":
                out.append(("br",))
            elif n == "span":
                out += _morceaux(o, x, {**base, **o.props("text", x.get(q("text:style-name")), False)}, lien)
            elif n == "a":
                h = x.get(q("xlink:href")) or ""
                out += _morceaux(o, x, base, h if h.startswith(("http://", "https://", "mailto:")) else None)
            elif n == "note":
                corps = " ".join("".join(p.itertext()).strip() for p in x.iter(q("text:p")))
                dit(f" [{corps}]", True); o.perdu.add("notes")
            elif n == "frame":
                im = x.find(q("draw:image"))
                d = o.image(im) if im is not None else None
                if d:
                    out.append(("img", d, _cm(x.get(q("svg:width"))), _cm(x.get(q("svg:height")))))
                elif (tb := x.find(q("draw:text-box"))) is not None:
                    for p in tb.iter(q("text:p"), q("text:h")):
                        out += [*_morceaux(o, p, base), ("br",)]
                else:
                    o.perdu.add("objets")
            elif n in _IGNORES:
                o.perdu.add("commentaires") if n == "annotation" else o.perdu.add("suivi") if n.startswith("change") else None
            else:
                out += _morceaux(o, x, base, lien)   # champ : sa valeur affichée
        dit(x.tail)
    return out


def _alignement(p: dict) -> str | None:
    return {"center": "center", "end": "right", "right": "right", "justify": "justify", "start": "left", "left": "left"}.get(p.get("fo:text-align", ""))


def _ordonnee(o: Odf, nom: str | None, niveau: int) -> bool:
    s = o.listes.get(nom or "")
    return s is not None and any(ET.QName(x).localname == "list-level-style-number" and x.get(q("text:level")) == str(niveau) for x in s)


def _image_lisible(d: bytes) -> bytes | None:
    """Image acceptée par Word et PowerPoint ; les autres sortes (SVG, WMF…) ne passent pas."""
    try:
        from PIL import Image
        with Image.open(io.BytesIO(d)) as im:
            if im.format in ("PNG", "JPEG", "GIF", "BMP", "TIFF"):
                return d
            s = io.BytesIO(); im.convert("RGBA").save(s, "PNG")
            return s.getvalue()
    except Exception:  # noqa: BLE001 - format inconnu de Pillow
        return None


# ── .odt → .docx ──
def _runs_word(par, L: list[tuple], o: Odf, sauf: dict | None = None) -> None:
    from docx.enum.text import WD_COLOR_INDEX  # noqa: F401 - charge les énumérations de python-docx
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    sauf = sauf or {}
    for m in L:
        if m[0] == "br":
            par.add_run().add_break(); continue
        r = par.add_run()
        if m[0] == "img":
            d = _image_lisible(m[1])
            if d:
                r.add_picture(io.BytesIO(d), width=Cm(min(m[2], 40)) if m[2] else None, height=Cm(min(m[3], 50)) if m[3] and m[2] else None)
            else:
                o.perdu.add("objets")
            continue
        _t, texte, c, lien = m
        r.text = texte
        f = r.font
        for a, k in (("bold", "b"), ("italic", "i"), ("strike", "s")):
            if c[k] != sauf.get(k, False):
                setattr(f, a, c[k])
        if c["u"] or lien:
            f.underline = True
        if c["t"] and c["t"] != sauf.get("t"):
            f.size = Pt(c["t"])
        if (c["c"] or ("0563C1" if lien else None)) and c["c"] != sauf.get("c"):
            f.color.rgb = RGBColor.from_string(c["c"] or "0563C1")
        if c["f"] and c["f"] != sauf.get("f"):
            f.name = c["f"]
        if c["v"]:
            setattr(f, "superscript" if c["v"] == "sup" else "subscript", True)
        if c["h"]:
            sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), c["h"]); r._r.get_or_add_rPr().append(sh)
        if lien:
            h = OxmlElement("w:hyperlink"); h.set(qn("r:id"), par.part.relate_to(lien, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True))
            r._r.addprevious(h); h.append(r._r)


def _odt_docx(o: Odf) -> bytes:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
    from docx.shared import Cm, Pt
    d = docx.Document()
    base = _car(o.props("paragraph", "Standard") | {})
    if base["t"]:
        d.styles["Normal"].font.size = Pt(base["t"])
    if base["f"]:
        d.styles["Normal"].font.name = base["f"]
    pl = next(o.st.iter(q("style:page-layout-properties")), None)
    s = d.sections[0]
    if pl is not None:
        for a, k in (("page_width", "fo:page-width"), ("page_height", "fo:page-height"), ("left_margin", "fo:margin-left"), ("right_margin", "fo:margin-right"),
                     ("top_margin", "fo:margin-top"), ("bottom_margin", "fo:margin-bottom")):
            v = _cm(pl.get(q(k)) or (pl.get(q("fo:margin")) if "margin" in k else None))
            if 0 < v < 200:
                setattr(s, a, Cm(v))
    al = {"center": AL.CENTER, "right": AL.RIGHT, "justify": AL.JUSTIFY}

    def paragraphe(el, dest, style=None, niveau=0):
        p = o.props("paragraph", el.get(q("text:style-name")))
        titre = ET.QName(el).localname == "h"
        if titre:
            style = f"Heading {min(max(int(el.get(q('text:outline-level'), '1') or 1), 1), 9)}"
        elif el.get(q("text:style-name")) in ("Title", "Subtitle") and style is None:
            style = el.get(q("text:style-name"))
        x = dest.add_paragraph(style=style)
        if p.get("fo:break-before") == "page":
            x.paragraph_format.page_break_before = True
        if _alignement(p) in al:
            x.alignment = al[_alignement(p)]
        if not style and (g := _cm(p.get("fo:margin-left"))) > 0:
            x.paragraph_format.left_indent = Cm(min(g, 20))
        c = _car(p)
        # titre : son apparence vient du style Word ; seul ce qui s'en écarte dans la ligne est repris
        _runs_word(x, _morceaux(o, el, p), o, c if style and (titre or style in ("Title", "Subtitle")) else {"t": base["t"], "f": base["f"], "c": base["c"]})
        return x

    def liste(el, dest, niveau, nom):
        nom = el.get(q("text:style-name")) or nom
        sorte = "List Number" if _ordonnee(o, nom, niveau) else "List Bullet"
        for it in el:
            if ET.QName(it).localname not in ("list-item", "list-header"):
                continue
            for x in it:
                n = ET.QName(x).localname
                if n == "list":
                    liste(x, dest, niveau + 1, nom)
                elif n in ("p", "h"):
                    paragraphe(x, dest, None if n == "h" else sorte if niveau == 1 else f"{sorte} {min(niveau, 3)}")

    def tableau(el, dest):
        lignes = [r for r in el.iter(q("table:table-row")) if next(a for a in r.iterancestors(q("table:table"))) is el][:2000]
        larg = min(max((sum(int(c.get(q("table:number-columns-repeated"), "1")) for c in r) for r in lignes), default=0), 63)
        if not larg:
            return
        t = dest.add_table(rows=len(lignes), cols=larg) if dest is d else dest.add_table(len(lignes), larg)
        t.style = d.styles["Table Grid"]
        for i, r in enumerate(lignes):
            j = 0
            for c in r:
                for _ in range(min(int(c.get(q("table:number-columns-repeated"), "1")), larg)):
                    if j >= larg:
                        break
                    if ET.QName(c).localname == "table-cell":
                        w = t.cell(i, j)
                        cs, rs = int(c.get(q("table:number-columns-spanned"), "1")), int(c.get(q("table:number-rows-spanned"), "1"))
                        if cs > 1 or rs > 1:
                            w = w.merge(t.cell(min(i + rs, len(lignes)) - 1, min(j + cs, larg) - 1))
                        avant = len(w.paragraphs)
                        blocs(c, w)
                        if len(w.paragraphs) > avant and not w.paragraphs[0].text:
                            w._tc.remove(w.paragraphs[0]._p)
                        if h := _couleur(o.props("table-cell", c.get(q("table:style-name"))).get("fo:background-color")):
                            from docx.oxml import OxmlElement
                            from docx.oxml.ns import qn
                            sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), h); w._tc.get_or_add_tcPr().append(sh)
                    j += 1

    def blocs(el, dest):
        for x in el:
            n = ET.QName(x).localname if isinstance(x.tag, str) else ""
            if n in ("p", "h"):
                paragraphe(x, dest)
            elif n == "list":
                liste(x, dest, 1, None)
            elif n == "table":
                tableau(x, dest)
            elif n == "frame":
                _runs_word(dest.add_paragraph(), _morceaux(o, _enveloppe(x), {}), o)
            elif n == "tracked-changes":
                o.perdu.add("suivi")
            elif n in ("section", "index-body", "table-of-content", "alphabetical-index", "illustration-index", "bibliography", "user-index", "index-title"):
                blocs(x, dest)
    blocs(o.corps, d)
    s = io.BytesIO(); d.save(s)
    return s.getvalue()


def _enveloppe(x):
    p = ET.Element(q("text:p")); p.append(ET.fromstring(ET.tostring(x)))
    return p


# ── .ods → .xlsx ──
_REF = re.compile(r"\[((?:\$?(?:'(?:[^']|'')+'|[^\].:'\[]+))?)\.(\$?[A-Z]{1,3}\$?\d+|\$?[A-Z]{1,3}|\$?\d+)(?::((?:\$?(?:'(?:[^']|'')+'|[^\].:'\[]+))?)\.(\$?[A-Z]{1,3}\$?\d+|\$?[A-Z]{1,3}|\$?\d+))?\]")
_XLFN = re.compile(r"\b(COM\.MICROSOFT\.)")


def formule_excel(f: str) -> str | None:
    """« of:=SUM([.A1:.B2];1) » → « =SUM(A1:B2,1) »."""
    f = re.sub(r"^(of|msoxl|oooc):", "", f)
    if not f.startswith("="):
        return None
    out = []
    for i, x in enumerate(re.split(r'("(?:[^"]|"")*")', f)):   # hors des textes entre guillemets
        if i % 2 == 0:
            def ref(m):
                fe = m[1].lstrip("$")
                return (fe + "!" if fe else "") + m[2] + (":" + m[4] if m[4] else "")
            x = _XLFN.sub("_xlfn.", _REF.sub(ref, x)).replace(";", ",")
            if "[" in x or "#REF!" in x:
                return None
        out.append(x)
    return "".join(out)


def _format_nombre(o: Odf, nom: str | None) -> str | None:
    s = o.nombres.get(nom or "")
    if s is None:
        return None
    out = ""
    for x in s:
        n = ET.QName(x).localname
        long_ = x.get(q("number:style")) == "long"
        if n in ("number", "scientific-number"):
            dec = min(int(x.get(q("number:decimal-places"), "0") or 0), 10)
            ent = max(int(x.get(q("number:min-integer-digits"), "1") or 0), 0)
            out += ("#,##0" if x.get(q("number:grouping")) == "true" else "0" * ent or "#") + ("." + "0" * dec if dec else "") + ("E+00" if n[0] == "s" else "")
        elif n == "text":
            t = x.text or ""
            out += t if re.fullmatch(r"[ %\-/:.,\u00a0\u202f]*", t) else f'"{t}"'
        elif n == "currency-symbol":
            out += f'"{x.text or "€"}"'
        elif n in ("year", "month", "day", "hours", "minutes", "seconds", "day-of-week", "am-pm"):
            texte = x.get(q("number:textual")) == "true"
            out += {"year": "yyyy" if long_ else "yy", "month": ("mmmm" if long_ else "mmm") if texte else "mm" if long_ else "m", "day": "dd" if long_ else "d", "hours": "hh" if long_ else "h",
                    "minutes": "mm" if long_ else "m", "seconds": "ss" if long_ else "s", "day-of-week": "dddd" if long_ else "ddd", "am-pm": "AM/PM"}[n]
    return out or None


def _ods_xlsx(o: Odf) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    cache, cases = {}, 0

    def style(nom):
        if nom not in cache:
            p = o.props("table-cell", nom); c = _car(p)
            cache[nom] = {"font": Font(bold=c["b"], italic=c["i"], underline="single" if c["u"] else None, strike=c["s"], color=c["c"], size=c["t"] or 11, name=c["f"] or "Calibri"),
                          "fill": PatternFill("solid", fgColor=c["h"]) if c["h"] else None,
                          "alignment": Alignment(horizontal=_alignement(p), wrap_text=p.get("fo:wrap-option") == "wrap" or None) if _alignement(p) or p.get("fo:wrap-option") == "wrap" else None,
                          "nf": _format_nombre(o, p.get("data-style-name"))}
        return cache[nom]
    for t in o.corps.iter(q("table:table")):
        if next(t.iterancestors(q("table:table")), None) is not None:
            continue
        ws = wb.create_sheet(re.sub(r"[\\/*?:\[\]]", "_", t.get(q("table:name")) or "Feuille")[:31])
        cols, j = [], 1
        for c in t.iter(q("table:table-column")):
            n = int(c.get(q("table:number-columns-repeated"), "1"))
            w = _cm(o.props("table-column", c.get(q("table:style-name"))).get("style:column-width"))
            for k in range(j, min(j + n, 200 if n > 100 else MAX_COLS)):
                cols.append(c.get(q("table:default-cell-style-name")))
                if w and n <= 100:
                    ws.column_dimensions[get_column_letter(k)].width = round(w * 5.1, 1)
            j += n
        i = 1
        for r in t.iter(q("table:table-row")):
            nr = int(r.get(q("table:number-rows-repeated"), "1"))
            plein = [c for c in r if c.get(q("office:value-type")) or c.get(q("table:formula")) or c.find(q("text:p")) is not None]
            fond = nr <= 200 and any(style(c.get(q("table:style-name")))["fill"] for c in r if c.get(q("table:style-name")))
            for ligne in range(i, i + nr) if plein or fond else ():
                if ligne > MAX_LIGNES or cases > MAX_CASES:
                    o.perdu.add("coupe"); break
                j = 1
                for c in r:
                    n = int(c.get(q("table:number-columns-repeated"), "1"))
                    nom = c.get(q("table:style-name")) or r.get(q("table:default-cell-style-name")) or (cols[j - 1] if j <= len(cols) else None)
                    v = _valeur_ods(c)
                    st = style(nom) if nom else None
                    if c.get(q("table:formula")) and v is not None:
                        v = formule_excel(c.get(q("table:formula"))) or v
                    if c.find(q("office:annotation")) is not None:
                        o.perdu.add("commentaires")
                    for k in range(j, min(j + n, MAX_COLS)) if (v is not None or (st and st["fill"] and n < 100)) else ():
                        x = ws.cell(ligne, k); cases += 1
                        if isinstance(v, str) and not (v.startswith("=") and c.get(q("table:formula"))):
                            x.value = v[:32767]; x.data_type = "s"
                        else:
                            x.value = v
                        if st:
                            x.font = st["font"]
                            if st["fill"]:
                                x.fill = st["fill"]
                            if st["alignment"]:
                                x.alignment = st["alignment"]
                            if st["nf"]:
                                x.number_format = st["nf"]
                    cs, rs = int(c.get(q("table:number-columns-spanned"), "1")), int(c.get(q("table:number-rows-spanned"), "1"))
                    if (cs > 1 or rs > 1) and nr == 1:
                        ws.merge_cells(start_row=ligne, start_column=j, end_row=ligne + rs - 1, end_column=j + cs - 1)
                    j += n
            i += nr
        if next(t.iter(q("draw:object"), q("draw:image")), None) is not None:
            o.perdu.add("objets")
    if not wb.worksheets:
        wb.create_sheet("Feuille 1")
    s = io.BytesIO(); wb.save(s)
    return s.getvalue()


def _valeur_ods(c):
    ty = c.get(q("office:value-type"))
    try:
        if ty in ("float", "percentage", "currency"):
            v = float(c.get(q("office:value")))
            return int(v) if v.is_integer() and abs(v) < 1e15 else v
        if ty == "date":
            v = c.get(q("office:date-value"))
            return dt.datetime.fromisoformat(v[:26]) if "T" in v else dt.date.fromisoformat(v)
        if ty == "time" and (m := re.fullmatch(r"PT(\d+)H(\d+)M(\d+)(?:[.,]\d+)?S", c.get(q("office:time-value")) or "")):
            return dt.timedelta(hours=int(m[1]), minutes=int(m[2]), seconds=int(m[3]))
        if ty == "boolean":
            return c.get(q("office:boolean-value")) == "true"
    except (TypeError, ValueError):
        pass
    t = "\n".join("".join(("\n" if ET.QName(x).localname == "line-break" else " " * int(x.get(q("text:c"), "1")) if ET.QName(x).localname == "s" else x.text or "") if e == "start" else x.tail or ""
                          for e, x in ET.iterwalk(p, events=("start", "end")) if not (e == "end" and x is p)) for p in c.findall(q("text:p")))
    return t if t or ty == "string" else None


# ── .odp → .pptx ──
def _odp_pptx(o: Odf) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Cm, Pt
    pr = Presentation()
    pl = next((x for x in o.st.iter(q("style:page-layout-properties")) if x.get(q("fo:page-width"))), None)
    pr.slide_width, pr.slide_height = Cm(_cm(pl.get(q("fo:page-width")), 28)) if pl is not None else Cm(28), Cm(_cm(pl.get(q("fo:page-height")), 15.75)) if pl is not None else Cm(15.75)
    al = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT, "justify": PP_ALIGN.JUSTIFY}

    def textes(tf, el, herite, defaut):
        premier = [True]

        def par(x, niveau, puce):
            p = tf.paragraphs[0] if premier[0] else tf.add_paragraph(); premier[0] = False
            pp = {**herite, **o.props("paragraph", x.get(q("text:style-name")), False)}
            if _alignement(pp) in al:
                p.alignment = al[_alignement(pp)]
            p.level = min(max(niveau - 1, 0), 8)
            if puce:
                _puce(p)
            for m in _morceaux(o, x, pp):
                if m[0] == "br":
                    p.add_line_break(); continue
                if m[0] != "t":
                    continue
                r = p.add_run(); r.text = m[1]; c = m[2]; f = r.font
                f.bold, f.italic, f.underline, f.size = c["b"] or None, c["i"] or None, c["u"] or None, Pt(c["t"] or defaut)
                if c["c"]:
                    f.color.rgb = RGBColor.from_string(c["c"])
                if c["f"]:
                    f.name = c["f"]

        def suite(e, niveau):
            for x in e:
                n = ET.QName(x).localname if isinstance(x.tag, str) else ""
                if n in ("p", "h"):
                    par(x, niveau, niveau > 0)
                elif n in ("list", "list-item", "list-header"):
                    suite(x, niveau + (n == "list"))
        suite(el, 0)

    def place(x):
        return Cm(_cm(x.get(q("svg:x")))), Cm(_cm(x.get(q("svg:y")))), Cm(_cm(x.get(q("svg:width")), 5)), Cm(_cm(x.get(q("svg:height")), 1.5))

    def formes(el, s):
        for x in el:
            n = ET.QName(x).localname if isinstance(x.tag, str) else ""
            g = {**o.props("graphic", x.get(q("draw:style-name"))), **o.props("presentation", x.get(q("presentation:style-name")))}
            if n == "g":
                formes(x, s)
            elif n == "frame":
                sorte = x.get(q("presentation:class"))
                if (tb := x.find(q("draw:text-box"))) is not None:
                    if x.get(q("presentation:placeholder")) == "true":
                        continue
                    titre = sorte == "title" and s.shapes.title is not None and not s.shapes.title.text_frame.text
                    f = s.shapes.title if titre else s.shapes.add_textbox(*place(x))
                    f.left, f.top, f.width, f.height = place(x)
                    f.text_frame.word_wrap = True
                    textes(f.text_frame, tb, g, 40 if sorte == "title" else 24 if sorte in ("outline", "subtitle") else 18)
                elif (tb := x.find(q("table:table"))) is not None:
                    L = [[c for c in r if ET.QName(c).localname in ("table-cell", "covered-table-cell")] for r in tb.iter(q("table:table-row"))]
                    if L and L[0]:
                        t = s.shapes.add_table(len(L), max(map(len, L)), *place(x)).table
                        for i, r in enumerate(L):
                            for j, c in enumerate(r):
                                textes(t.cell(i, j).text_frame, c, g, 16)
                elif (im := x.find(q("draw:image"))) is not None and (d := o.image(im)) and (d := _image_lisible(d)):
                    s.shapes.add_picture(io.BytesIO(d), *place(x))
                else:
                    o.perdu.add("objets")
            elif n in ("custom-shape", "rect", "ellipse", "circle"):
                from pptx.enum.shapes import MSO_SHAPE
                geo = x.find(q("draw:enhanced-geometry"))
                ty = geo.get(q("draw:type")) if geo is not None else n
                f = s.shapes.add_shape(MSO_SHAPE.OVAL if ty in ("ellipse", "circle") else MSO_SHAPE.ROUNDED_RECTANGLE if ty == "round-rectangle" else MSO_SHAPE.RECTANGLE, *place(x))
                if g.get("draw:fill", "solid") == "solid" and _couleur(g.get("draw:fill-color")):
                    f.fill.solid(); f.fill.fore_color.rgb = RGBColor.from_string(_couleur(g["draw:fill-color"]))
                else:
                    f.fill.background()
                f.line.fill.background() if g.get("draw:stroke", "none") == "none" else None
                textes(f.text_frame, x, {"fo:text-align": "center", **g}, 18)
            elif n not in ("notes", "forms", ""):
                o.perdu.add("objets")
    for page in o.corps.iter(q("draw:page")):
        a_titre = any(f.get(q("presentation:class")) == "title" and f.get(q("presentation:placeholder")) != "true" for f in page.iter(q("draw:frame")))
        s = pr.slides.add_slide(pr.slide_layouts[5 if a_titre else 6])
        fond = o.props("drawing-page", page.get(q("draw:style-name")))
        if fond.get("draw:fill") == "solid" and _couleur(fond.get("draw:fill-color")):
            s.background.fill.solid(); s.background.fill.fore_color.rgb = RGBColor.from_string(_couleur(fond["draw:fill-color"]))
        formes(page, s)
        no = page.find(q("presentation:notes"))
        t = "\n".join("".join(p.itertext()) for p in no.iter(q("text:p"))).strip() if no is not None else ""
        if t:
            s.notes_slide.notes_text_frame.text = t
    s = io.BytesIO(); pr.save(s)
    return s.getvalue()


def _puce(p) -> None:
    from pptx.oxml.ns import qn
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(285750 * (p.level + 1))); pPr.set("indent", "-285750")
    b = pPr.makeelement(qn("a:buChar"), {"char": "•"}); pPr.append(b)


def importer(ext: str, data: bytes) -> tuple[str, bytes, list[str]]:
    """(.docx | .xlsx | .pptx, contenu, ce qui n'est pas passé)."""
    o = Odf(data, ext)
    try:
        out = {".odt": _odt_docx, ".ods": _ods_xlsx, ".odp": _odp_pptx}[ext](o)
    except DocumentError:
        raise
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, OverflowError) as e:
        raise DocumentError(ILLISIBLE.format(ext=ext)) from e
    return VERS[ext], out, sorted(o.perdu)


# ── Écriture ──────────────────────────────────────────────────────────────────
class _Ecrit:
    """Fichier OpenDocument en construction : styles automatiques dédoublonnés, images, contenu."""

    def __init__(self, ext: str):
        self.ext, self.autos, self.images = ext, {}, {}
        self.racine = ET.Element(q("office:document-content"), {q("office:version"): "1.2"}, nsmap=NS)
        self.sty = ET.SubElement(self.racine, q("office:automatic-styles"))
        self.corps = ET.SubElement(ET.SubElement(self.racine, q("office:body")), q("office:" + {".odt": "text", ".ods": "spreadsheet", ".odp": "presentation"}[ext]))

    def style(self, famille: str, props: dict[str, dict], **attrs) -> str | None:
        """Nom du style automatique : props = {"text": {"fo:color": …}, "paragraph": {…}} (valeurs vides ignorées)."""
        props = {k: {a: str(b) for a, b in v.items() if b} for k, v in props.items()}
        cle = (famille, str(sorted((k, sorted(v.items())) for k, v in props.items() if v)), str(sorted(attrs.items())))
        if not any(props.values()) and not attrs:
            return None
        if cle not in self.autos:
            nom = self.autos[cle] = f"{famille[0].upper()}{len(self.autos) + 1}"
            s = ET.SubElement(self.sty, q("style:style"), {q("style:name"): nom, q("style:family"): famille, **{q("style:" + a.replace("_", "-")): v for a, v in attrs.items()}})
            for k in ("graphic", "drawing-page", "table", "table-column", "table-row", "table-cell", "paragraph", "text"):
                if props.get(k):
                    ET.SubElement(s, q(f"style:{k}-properties"), {q(a): b for a, b in props[k].items()})
        return self.autos[cle]

    def el(self, parent, nom: str, **a):
        return ET.SubElement(parent, q(nom), {q(k.replace("__", ":").replace("_", "-")): str(v) for k, v in a.items() if v is not None})

    def image(self, d: bytes, ext: str) -> str:
        import hashlib
        n = f"Pictures/{hashlib.sha1(d, usedforsecurity=False).hexdigest()}.{ext.lower()}"
        self.images[n] = d
        return n

    def texte(self, p, t: str) -> None:
        """Texte avec ses espaces, tabulations et retours, dans l'élément p (à la suite)."""
        t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", t)
        for x in re.findall(r"\t|\n| {2,}|(?:[^\t\n ]| (?! ))+| ", t):
            if x == "\t" or x == "\n":
                self.el(p, "text:tab" if x == "\t" else "text:line-break")
            elif x.startswith("  ") or (x[0] == " " and not (p.text or len(p))):
                self.el(p, "text:s", text__c=len(x))
            elif len(p):
                p[-1].tail = (p[-1].tail or "") + x
            else:
                p.text = (p.text or "") + x

    def run(self, p, t: str, c: dict, lien: str | None = None) -> None:
        if not t:
            return
        nom = self.style("text", {"text": _vers_odf(c)})
        cible = self.el(p, "text:a", xlink__type="simple", xlink__href=lien) if lien else p
        self.texte(self.el(cible, "text:span", text__style_name=nom) if nom or cible is p and len(p) else cible, t)

    def octets(self, styles: str) -> bytes:
        s = io.BytesIO()
        ns = " ".join(f'xmlns:{k}="{v}"' for k, v in NS.items() if k != "manifest")
        with zipfile.ZipFile(s, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(zipfile.ZipInfo("mimetype"), MIME[self.ext])      # en premier et sans compression : la norme l'exige
            z.writestr("content.xml", ET.tostring(self.racine, xml_declaration=True, encoding="UTF-8"))
            z.writestr("styles.xml", f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles {ns} office:version="1.2">{styles}</office:document-styles>')
            z.writestr("meta.xml", f'<?xml version="1.0" encoding="UTF-8"?><office:document-meta {ns} xmlns:meta="{_O}meta:1.0" office:version="1.2"><office:meta><meta:generator>Seydam AI</meta:generator></office:meta></office:document-meta>')
            for n, d in self.images.items():
                z.writestr(n, d)
            types = {"content.xml": "text/xml", "styles.xml": "text/xml", "meta.xml": "text/xml",
                     **{n: "image/" + {"jpg": "jpeg", "svg": "svg+xml"}.get(n.rsplit(".", 1)[1], n.rsplit(".", 1)[1]) for n in self.images}}
            z.writestr("META-INF/manifest.xml", f'<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="{NS["manifest"]}" manifest:version="1.2">'
                       f'<manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="{MIME[self.ext]}"/>'
                       + "".join(f'<manifest:file-entry manifest:full-path="{n}" manifest:media-type="{t}"/>' for n, t in types.items()) + "</manifest:manifest>")
        return s.getvalue()


def _vers_odf(c: dict) -> dict:
    f = c.get("f")
    return {"fo:font-weight": {True: "bold", False: "normal"}.get(c.get("b")), "fo:font-style": {True: "italic", False: "normal"}.get(c.get("i")),
            "style:text-underline-style": "solid" if c.get("u") else None, "style:text-line-through-style": "solid" if c.get("s") else None, "fo:color": f"#{c['c']}" if c.get("c") else None,
            "fo:font-size": f"{c['t']:g}pt" if c.get("t") else None, "fo:font-family": f"'{f}'" if f and "'" not in f else None, "fo:background-color": f"#{c['h']}" if c.get("h") else None,
            "style:text-position": {"sup": "super 58%", "sub": "sub 58%"}.get(c.get("v"))}


def _police(f) -> dict:
    """Mise en forme propre à un run Word ou PowerPoint (None : héritée)."""
    c = None
    try:
        c = str(f.color.rgb) if f.color is not None and f.color.type is not None and f.color.rgb is not None else None
    except (AttributeError, TypeError, ValueError):
        c = None
    return {"b": f.bold, "i": f.italic, "u": bool(f.underline), "c": c, "t": f.size.pt if f.size else None, "f": f.name if f.name and not f.name.startswith("+") else None}


_PAGE = ('<office:automatic-styles><style:page-layout style:name="pm1"><style:page-layout-properties {props}/></style:page-layout>{plus}</office:automatic-styles>'
         '<office:master-styles><style:master-page style:name="{nom}" style:page-layout-name="pm1"{attr}/></office:master-styles>')


def _docx_odt(data: bytes) -> bytes:
    import docx
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    from docx.text.run import Run
    d, e = docx.Document(io.BytesIO(data)), _Ecrit(".odt")
    num = {}
    try:
        n_ = d.part.numbering_part.element
        abst = {a.get(qn("w:abstractNumId")): {l.get(qn("w:ilvl")): (l.find(qn("w:numFmt")).get(qn("w:val")) if l.find(qn("w:numFmt")) is not None else "decimal") for l in a.findall(qn("w:lvl"))}
                for a in n_.findall(qn("w:abstractNum"))}
        num = {x.get(qn("w:numId")): abst.get(x.find(qn("w:abstractNumId")).get(qn("w:val")), {}) for x in n_.findall(qn("w:num"))}
    except (KeyError, NotImplementedError, AttributeError):
        pass

    def liste_de(p):
        """(ordonnée ?, niveau) d'un élément de liste, sinon None."""
        x, st = p._p.pPr.numPr if p._p.pPr is not None else None, p.style
        nid, niv = (x.numId.val if x is not None and x.numId is not None else None), (x.ilvl.val if x is not None and x.ilvl is not None else 0)
        while nid is None and st is not None:
            y = st.element.pPr.numPr if st.element.pPr is not None else None
            nid, st = (y.numId.val if y is not None and y.numId is not None else None), st.base_style
        nom = (p.style.name or "") if p.style is not None else ""
        if m := re.fullmatch(r"List (Bullet|Number)(?: (\d))?", nom):
            return m[1] == "Number", max(niv, int(m[2] or 1) - 1)
        if not nid or nom.startswith(("Heading", "Title")):
            return None
        return num.get(str(nid), {}).get(str(niv), "bullet") != "bullet", niv

    def runs(p, cible):
        for x in p._p.iter(qn("w:r")):
            if any(a.tag in (qn("w:del"), qn("w:txbxContent")) for a in x.iterancestors()):
                continue
            h = next(x.iterancestors(qn("w:hyperlink")), None)
            rid = h.get(qn("r:id")) if h is not None else None
            lien = p.part.rels[rid].target_ref if rid and rid in p.part.rels and p.part.rels[rid].is_external else None
            r = Run(x, p); c = {**_police(r.font), "s": bool(r.font.strike), "v": "sup" if r.font.superscript else "sub" if r.font.subscript else None}
            sh = x.rPr.find(qn("w:shd")) if x.rPr is not None else None
            c["h"] = sh.get(qn("w:fill")) if sh is not None and re.fullmatch(r"[0-9A-Fa-f]{6}", sh.get(qn("w:fill")) or "") else None
            t = "".join(y.text or "" if y.tag == qn("w:t") else "\t" if y.tag == qn("w:tab") else "\n" if y.tag == qn("w:br") and y.get(qn("w:type")) != "page" else "" for y in x)
            e.run(cible, t, c, lien)
            for b in x.iter(qn("a:blip")):
                rid = b.get(qn("r:embed"))
                if rid not in p.part.rels:
                    continue
                im, et = p.part.related_parts[rid], next(x.iter(qn("wp:extent")), None)
                w, ht = (int(et.get("cx")) / 360000, int(et.get("cy")) / 360000) if et is not None else (8, 6)
                fr = e.el(cible, "draw:frame", text__anchor_type="as-char", svg__width=f"{w:.2f}cm", svg__height=f"{ht:.2f}cm")
                e.el(fr, "draw:image", xlink__href=e.image(im.blob, im.partname.ext), xlink__type="simple", xlink__show="embed", xlink__actuate="onLoad")

    def paragraphe(p, dest):
        nom = p.style.name if p.style is not None else ""
        m = re.fullmatch(r"Heading (\d)", nom or "")
        fmt = p.paragraph_format
        saut = bool(fmt.page_break_before) or any(b.get(qn("w:type")) == "page" for b in p._p.iter(qn("w:br")))
        al = {0: "start", 1: "center", 2: "end", 3: "justify"}.get(p.alignment if p.alignment is not None else -1)
        ind = fmt.left_indent.cm if fmt.left_indent is not None and not m and fmt.left_indent > 0 else 0
        parent = f"Heading_20_{min(int(m[1]), 6)}" if m else nom if nom in ("Title", "Subtitle") else "Standard"
        st = e.style("paragraph", {"paragraph": {"fo:text-align": al, "fo:break-before": "page" if saut else None, "fo:margin-left": f"{ind:.2f}cm" if ind else None}}, parent_style_name=parent)
        x = e.el(dest, "text:h" if m else "text:p", text__style_name=st, **({"text__outline_level": min(int(m[1]), 6)} if m else {}))
        runs(p, x)

    def tableau(t, dest):
        x = e.el(dest, "table:table")
        nb = len(t._tbl.tblGrid.gridCol_lst) if t._tbl.tblGrid is not None else len(t.columns)
        larg = [g.w.cm if g.w else 0 for g in t._tbl.tblGrid.gridCol_lst] if t._tbl.tblGrid is not None else []
        if not larg or not all(larg):       # Word refuse une fusion de colonnes sans largeurs
            s0 = d.sections[0]
            larg = [max((s0.page_width - s0.left_margin - s0.right_margin) / 360000, 4) / max(nb, 1)] * max(nb, 1)
        x.set(q("table:style-name"), e.style("table", {"table": {"style:width": f"{sum(larg):.2f}cm", "table:align": "left"}}))
        for g in larg:
            e.el(x, "table:table-column", table__style_name=e.style("table-column", {"table-column": {"style:column-width": f"{g:.2f}cm"}}))
        lignes = t._tbl.tr_lst
        for i, tr in enumerate(lignes):
            r, col = e.el(x, "table:table-row"), 0
            for tc in tr.tc_lst:
                vm, span = tc.vMerge, tc.grid_span
                if vm == "continue":
                    for _ in range(span):
                        e.el(r, "table:covered-table-cell")
                else:
                    bas = 1
                    if vm == "restart":
                        for suite in lignes[i + 1:]:
                            c2 = next((y for y in suite.tc_lst if y.grid_offset == col), None)
                            if c2 is None or c2.vMerge != "continue":
                                break
                            bas += 1
                    sh = tc.tcPr.find(qn("w:shd")) if tc.tcPr is not None else None
                    fond = sh.get(qn("w:fill")) if sh is not None and re.fullmatch(r"[0-9A-Fa-f]{6}", sh.get(qn("w:fill")) or "") else None
                    st = e.style("table-cell", {"table-cell": {"fo:border": "0.5pt solid #A6A6A6", "fo:padding": "0.12cm", "fo:background-color": f"#{fond}" if fond else None}})
                    c = e.el(r, "table:table-cell", table__style_name=st, office__value_type="string", table__number_columns_spanned=span if span > 1 or bas > 1 else None,
                             table__number_rows_spanned=bas if span > 1 or bas > 1 else None)   # les deux ou aucun : Word refuse le fichier sinon
                    blocs(tc, c, t)
                    for _ in range(span - 1):
                        e.el(r, "table:covered-table-cell")
                col += span

    def blocs(el, dest, parent):
        ouvertes: list = []          # listes imbriquées en cours : [(élément, ordonnée)]
        for x in el:
            if x.tag == qn("w:sdt"):
                y = x.find(qn("w:sdtContent"))
                if y is not None:
                    ouvertes = []; blocs(y, dest, parent)
            elif x.tag == qn("w:tbl"):
                ouvertes = []; tableau(Table(x, parent), dest)
            elif x.tag == qn("w:p"):
                p = Paragraph(x, parent); li = liste_de(p)
                if li is None:
                    ouvertes = []; paragraphe(p, dest); continue
                ordre, niv = li[0], min(li[1], 8)
                ouvertes = ouvertes[:niv + 1]
                if ouvertes and len(ouvertes) == niv + 1 and ouvertes[-1][1] != ordre:
                    ouvertes.pop()
                while len(ouvertes) < niv + 1:
                    if ouvertes:
                        l0 = ouvertes[-1][0]; hote = l0[-1] if len(l0) else e.el(l0, "text:list-item")
                    else:
                        hote = dest
                    ouvertes.append((e.el(hote, "text:list", text__style_name="Numeros" if ordre else "Puces"), ordre))
                paragraphe(p, e.el(ouvertes[-1][0], "text:list-item"))
    blocs(d.element.body, e.corps, d)
    s, n = d.sections[0], d.styles["Normal"].font
    base = n.size.pt if n.size else 11

    def titre(nom, sty, taille, defaut):
        try:
            f = d.styles[sty].font
        except KeyError:
            f = None
        c = {**defaut, "t": taille, **({k: v for k, v in _police(f).items() if v is not None and v is not False} if f is not None else {})}
        attr = " ".join(f'{k}="{_xml(v)}"' for k, v in _vers_odf(c).items() if v)
        return (f'<style:style style:name="{nom}" style:display-name="{sty}" style:family="paragraph" style:parent-style-name="Standard" style:next-style-name="Standard">'
                f'<style:paragraph-properties fo:margin-top="0.42cm" fo:margin-bottom="0.2cm" fo:keep-with-next="always"/><style:text-properties {attr}/></style:style>')

    def niveaux(ordre):
        return "".join((f'<text:list-level-style-number text:level="{i}" style:num-suffix="." style:num-format="{"1a i"[(i - 1) % 3 * 1] if i < 3 else "i"}">' if ordre else
                        f'<text:list-level-style-bullet text:level="{i}" text:bullet-char="{"•◦▪"[(i - 1) % 3]}">') + '<style:list-level-properties text:list-level-position-and-space-mode="label-alignment">'
                       f'<style:list-level-label-alignment text:label-followed-by="listtab" fo:text-indent="-0.63cm" fo:margin-left="{0.63 + 0.64 * i:.2f}cm"/></style:list-level-properties>'
                       + ("</text:list-level-style-number>" if ordre else "</text:list-level-style-bullet>") for i in range(1, 11))
    police = f" fo:font-family=\"{_xml(chr(39) + n.name + chr(39))}\"" if n.name else ""
    styles = (f'<office:styles><style:default-style style:family="paragraph"><style:paragraph-properties style:tab-stop-distance="1.25cm"/><style:text-properties fo:font-size="{base:g}pt"{police}/></style:default-style>'
              '<style:style style:name="Standard" style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.25cm" fo:line-height="110%"/></style:style>'
              + titre("Title", "Title", 26, {}) + titre("Subtitle", "Subtitle", 14, {"i": True})
              + "".join(titre(f"Heading_20_{i}", f"Heading {i}", [20, 16, 14, 12, 11, 11][i - 1], {"b": True}) for i in range(1, 7))
              + f'<text:list-style style:name="Puces">{niveaux(False)}</text:list-style><text:list-style style:name="Numeros">{niveaux(True)}</text:list-style></office:styles>')
    page = " ".join(f'{k}="{v.cm:.2f}cm"' for k, v in (("fo:page-width", s.page_width), ("fo:page-height", s.page_height), ("fo:margin-left", s.left_margin), ("fo:margin-right", s.right_margin),
                                                       ("fo:margin-top", s.top_margin), ("fo:margin-bottom", s.bottom_margin)) if v)
    return e.octets(styles + _PAGE.format(props=page, plus="", nom="Standard", attr=""))


def _xml(t) -> str:
    from xml.sax.saxutils import quoteattr
    return quoteattr(str(t))[1:-1].replace('"', "&quot;")


def formule_odf(f: str) -> str:
    """« =SUM(A1:B2,1) » → « of:=SUM([.A1:.B2];1) »."""
    from openpyxl.formula import Tokenizer

    def ref(v):
        fe, _, z = v.rpartition("!")
        if not re.fullmatch(r"\$?[A-Z]{1,3}\$?\d+(:\$?[A-Z]{1,3}\$?\d+)?|\$?[A-Z]{1,3}:\$?[A-Z]{1,3}|\$?\d+:\$?\d+", z):
            return v          # nom défini, tableau…
        a, _, b = z.partition(":")
        return f"[{'$' + fe if fe else ''}.{a}{':.' + b if b else ''}]"
    out = []
    for t in Tokenizer(f).items:
        v = t.value
        if t.type == "OPERAND" and t.subtype == "RANGE":
            v = ref(v)
        elif t.type == "SEP":
            v = ";" if t.subtype == "ARG" else "|"
        elif t.type == "FUNC" and t.subtype == "OPEN":
            v = v.replace("_xlfn._xlws.", "").replace("_xlfn.", "")
        out.append(v)
    return "of:=" + "".join(out)


def _style_nombre(e: _Ecrit, nf: str, noms: dict) -> str | None:
    """Style de nombre ODF pour un format Excel courant (nombre, pourcentage, monnaie, date, heure)."""
    if nf in noms:
        return noms[nf]
    noms[nf] = None
    f = re.sub(r"\[[^\]]*\]|\\|_.|\*.", "", (nf or "").split(";")[0])
    litt = re.findall(r'"([^"]*)"', f); nu = re.sub(r'"[^"]*"', "", f)
    if nf in ("General", "@", "", None):
        return None
    nom = f"N{len(noms)}"
    if re.search(r"[ymdhs]", nu, re.I) and not re.search(r"[0#]", nu):
        s = e.el(e.sty, "number:date-style" if re.search(r"[ymd]", re.sub(r"h+:?m+|m+:s+", "", nu, flags=re.I), re.I) else "number:time-style", style__name=nom)
        avant = ""
        for x in re.findall(r'"[^"]*"|y+|m+|d+|h+|s+|AM/PM|[^ymdhs"]+', f, re.I):
            k = x[0].lower()
            if x.startswith('"') or k not in "ymdhsa":
                e.el(s, "number:text").text = x.strip('"')
                continue
            if x.upper() == "AM/PM":
                e.el(s, "number:am-pm"); continue
            minutes = k == "m" and (avant == "h" or re.search(re.escape(x) + r":s", f, re.I))
            t = "minutes" if minutes else {"y": "year", "m": "month", "d": "day", "h": "hours", "s": "seconds"}.get(k)
            if k == "d" and len(x) > 2:
                t = "day-of-week"
            if t:
                e.el(s, f"number:{t}", number__style="long" if len(x) in (2, 4) and not (k == "y" and len(x) == 2) else None, number__textual="true" if t == "month" and len(x) > 2 else None)
                avant = k
    elif m := re.search(r"[#0][#0,]*(?:\.(0+))?", nu):
        mon = next((x for x in litt + re.findall(r"[€$£¥]", nu) if x.strip()), None)
        s = e.el(e.sty, "number:percentage-style" if "%" in nu else "number:number-style", style__name=nom)
        i = f.find(m[0])
        if mon and f.find(mon) < i:
            e.el(s, "number:text").text = mon
        e.el(s, "number:number", number__decimal_places=len(m[1] or ""), number__min_integer_digits=1, number__grouping="true" if "," in m[0] else None)
        if "%" in nu:
            e.el(s, "number:text").text = " %" if " %" in nu or "\xa0%" in nu else "%"
        elif mon and f.find(mon) > i:
            e.el(s, "number:text").text = "\xa0" + mon.strip()
    else:
        return None
    noms[nf] = nom
    return nom


def _xlsx_ods(data: bytes) -> bytes:
    from openpyxl.utils import get_column_letter

    from .tableur import Xlsx
    w, e, noms, styles = Xlsx(data), _Ecrit(".ods"), {}, {}

    def style(ws, r, c):
        cel = ws._cells.get((r, c))
        if cel is None or not cel.has_style:
            return None
        if cel._style not in styles:
            f = cel.font; al = cel.alignment
            car = {"b": bool(f.b) or None, "i": bool(f.i) or None, "u": f.u and f.u != "none", "s": f.strike, "c": w.couleur(f.color), "t": f.sz, "f": f.name}
            car["c"] = (car["c"] or "").lstrip("#").upper() or None
            fond = w.couleur(cel.fill.fgColor) if cel.fill and cel.fill.fill_type == "solid" else None
            bord = {f"fo:border-{b}": "0.5pt solid #" + ((w.couleur(getattr(cel.border, a).color) or "#808080").lstrip("#")) for a, b in (("left", "left"), ("right", "right"), ("top", "top"), ("bottom", "bottom"))
                    if getattr(cel.border, a) is not None and getattr(cel.border, a).style}
            ds = _style_nombre(e, cel.number_format, noms)
            h = {"center": "center", "right": "end", "left": "start", "justify": "justify"}.get(al.horizontal)
            styles[cel._style] = e.style("table-cell", {"table-cell": {"fo:background-color": "#" + fond.lstrip("#") if fond else None, "fo:wrap-option": "wrap" if al.wrap_text else None,
                                                                       "style:text-align-source": "fix" if h else None, **bord}, "paragraph": {"fo:text-align": h}, "text": _vers_odf(car)},
                                         **({"data_style_name": ds} if ds else {}))
        return styles[cel._style]
    for ws in w.wb.worksheets:
        t = e.el(e.corps, "table:table", table__name=ws.title, **({"table__display": "false"} if False else {}))
        larg = w._largeurs(ws)
        mc, mr = min(ws.max_column, MAX_COLS), min(ws.max_row, MAX_LIGNES)
        for c in range(1, mc + 1):
            px = larg.get(c) or larg.get(get_column_letter(c))
            st = e.style("table-column", {"table-column": {"style:column-width": f"{px / 96 * 2.54:.2f}cm"}}) if isinstance(px, (int, float)) and px else None
            e.el(t, "table:table-column", table__style_name=st)
        fus = {(z.min_row, z.min_col): z for z in ws.merged_cells.ranges}
        couvert = {(r, c) for z in ws.merged_cells.ranges for r in range(z.min_row, z.max_row + 1) for c in range(z.min_col, z.max_col + 1)} - set(fus)
        for r in range(1, mr + 1):
            tr, vide = e.el(t, "table:table-row"), 0
            for c in range(1, mc + 1):
                cel = ws._cells.get((r, c)); st = style(ws, r, c)
                v = cel.value if cel is not None else None
                if v is None and st is None and (r, c) not in fus and (r, c) not in couvert:
                    vide += 1; continue
                if vide:
                    e.el(tr, "table:table-cell", table__number_columns_repeated=vide if vide > 1 else None); vide = 0
                if (r, c) in couvert:
                    e.el(tr, "table:covered-table-cell", table__style_name=st); continue
                z = fus.get((r, c))
                x = e.el(tr, "table:table-cell", table__style_name=st, table__number_columns_spanned=z.max_col - z.min_col + 1 if z else None, table__number_rows_spanned=z.max_row - z.min_row + 1 if z else None)
                f = v if isinstance(v, str) and cel.data_type == "f" else getattr(v, "text", None) if cel is not None and cel.data_type == "f" else None
                if f:
                    try:
                        x.set(q("table:formula"), formule_odf(f if f.startswith("=") else "=" + f))
                    except Exception:  # noqa: BLE001 - formule que l'analyseur ne lit pas : sa valeur reste
                        pass
                    v = w.calc.valeur(ws.title, r, c)
                _poser(e, x, v, cel.is_date if cel is not None else False)
            if not len(tr):
                e.el(tr, "table:table-cell")
        if ws.max_column < 1 or not mr:
            e.el(e.el(t, "table:table-row"), "table:table-cell")
    return e.octets('<office:styles><style:default-style style:family="table-cell"><style:text-properties fo:font-size="11pt" fo:font-family="Calibri"/></style:default-style>'
                    '<style:style style:name="Default" style:family="table-cell"/></office:styles>')


def _poser(e: _Ecrit, x, v, date: bool) -> None:
    """Valeur typée d'une case, et son texte."""
    if v is None:
        return
    a = lambda k, b: x.set(q("office:" + k), str(b))  # noqa: E731
    if isinstance(v, bool):
        a("value-type", "boolean"); a("boolean-value", str(v).lower()); t = "VRAI" if v else "FAUX"
    elif date and isinstance(v, (int, float)):
        from openpyxl.utils.datetime import from_excel
        try:
            return _poser(e, x, from_excel(v), False)
        except (ValueError, OverflowError, TypeError):
            a("value-type", "float"); a("value", v); t = f"{v:g}"
    elif isinstance(v, (int, float)):
        a("value-type", "float"); a("value", repr(v)); t = f"{v:.10g}"
    elif isinstance(v, (dt.datetime, dt.date)):
        h = isinstance(v, dt.datetime) and (v.hour or v.minute or v.second)
        a("value-type", "date"); a("date-value", v.isoformat(timespec="seconds") if h else v.isoformat()[:10]); t = v.strftime("%d/%m/%Y %H:%M" if h else "%d/%m/%Y")
    elif isinstance(v, (dt.time, dt.timedelta)):
        s = int(v.total_seconds()) if isinstance(v, dt.timedelta) else v.hour * 3600 + v.minute * 60 + v.second
        a("value-type", "time"); a("time-value", f"PT{s // 3600:02d}H{s // 60 % 60:02d}M{s % 60:02d}S"); t = f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"
    else:
        a("value-type", "string"); t = str(v)
    for l in t.split("\n"):
        e.texte(e.el(x, "text:p"), l)


def _pptx_odp(data: bytes) -> bytes:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE as T
    from pptx.oxml.ns import qn
    pr, e = Presentation(io.BytesIO(data)), _Ecrit(".odp")

    def fond(f):
        try:
            return str(f.fore_color.rgb) if f.type == 1 else None
        except (AttributeError, TypeError):
            return None

    def herite(sh, niv):
        """Taille et couleur du modèle de la diapositive, quand le texte ne les dit pas."""
        if not sh.is_placeholder:
            return 18, None
        ty = sh.placeholder_format.type
        titre = ty is not None and int(ty) in (1, 3)
        maitre = sh.part.slide.slide_layout.slide_master.element if hasattr(sh.part, "slide") else None
        ph = [x for x in (getattr(sh, "_base_placeholder", None),) if x is not None]
        for src in [p._element for p in ph] + ([maitre.find(".//" + qn("p:titleStyle" if titre else "p:bodyStyle"))] if maitre is not None else []):
            if src is not None and (l := src.find(".//" + qn(f"a:lvl{niv + 1}pPr"))) is not None and (r := l.find(qn("a:defRPr"))) is not None and r.get("sz"):
                return int(r.get("sz")) / 100, None
        return (40 if titre else 24), None

    def textes(tf, dest, sh):
        ouvertes: list = []
        for p in tf.paragraphs:
            niv = p.level or 0
            taille, _c = herite(sh, niv) if sh is not None else (16, None)
            pPr = p._p.pPr
            puce = pPr is not None and (pPr.find(qn("a:buChar")) is not None or pPr.find(qn("a:buAutoNum")) is not None)
            if sh is not None and sh.is_placeholder and int(sh.placeholder_format.type or 0) in (2, 7) and (pPr is None or pPr.find(qn("a:buNone")) is None):
                puce = True
            al = {1: "start", 2: "center", 3: "end", 4: "justify"}.get(int(p.alignment) if p.alignment else 0)
            if puce and p.text.strip():
                ouvertes = ouvertes[:niv + 1]
                while len(ouvertes) < niv + 1:
                    hote = dest if not ouvertes else (ouvertes[-1][-1] if len(ouvertes[-1]) else e.el(ouvertes[-1], "text:list-item"))
                    ouvertes.append(e.el(hote, "text:list", text__style_name="Puces"))
                hote = e.el(ouvertes[-1], "text:list-item")
            else:
                ouvertes, hote = [], dest
            x = e.el(hote, "text:p", text__style_name=e.style("paragraph", {"paragraph": {"fo:text-align": al}, "text": {"fo:font-size": f"{taille:g}pt"}}))
            for r in p._p:
                if r.tag == qn("a:br"):
                    e.el(x, "text:line-break")
                elif r.tag in (qn("a:r"), qn("a:fld")):
                    from pptx.text.text import Font
                    c = _police(Font(r.get_or_add_rPr())) if r.tag == qn("a:r") else {}
                    lien = None
                    hl = r.rPr.find(qn("a:hlinkClick")) if r.tag == qn("a:r") and r.rPr is not None else None
                    if hl is not None and (rid := hl.get(qn("r:id"))) and tf.part.rels[rid].is_external:
                        lien = tf.part.rels[rid].target_ref
                    e.run(x, r.findtext(qn("a:t")) or "", {**c, "t": c.get("t") or taille}, lien)

    def formes(shapes, page, dx=0.0, dy=0.0):
        for sh in shapes:
            try:
                pos = {"svg__x": f"{(sh.left or 0) / 360000 + dx:.2f}cm", "svg__y": f"{(sh.top or 0) / 360000 + dy:.2f}cm", "svg__width": f"{(sh.width or 0) / 360000:.2f}cm", "svg__height": f"{(sh.height or 0) / 360000:.2f}cm"}
            except (AttributeError, TypeError):
                continue
            if sh.shape_type == T.GROUP:
                formes(sh.shapes, page, dx, dy)
            elif getattr(sh, "has_table", False) and sh.has_table:
                t = e.el(e.el(page, "draw:frame", **pos), "table:table")
                for c in sh.table.columns:
                    e.el(t, "table:table-column", table__style_name=e.style("table-column", {"table-column": {"style:column-width": f"{c.width / 360000:.2f}cm"}}))
                for r in sh.table.rows:
                    tr = e.el(t, "table:table-row")
                    for c in r.cells:
                        st = e.style("table-cell", {"graphic": {"draw:fill": "solid" if fond(c.fill) else None, "draw:fill-color": f"#{fond(c.fill)}" if fond(c.fill) else None}, "paragraph": {"fo:border": "0.5pt solid #A6A6A6"}})
                        textes(c.text_frame, e.el(tr, "table:table-cell", table__style_name=st), None)
            elif hasattr(sh, "image") and sh.shape_type in (T.PICTURE, T.PLACEHOLDER):
                try:
                    im = sh.image
                except (ValueError, AttributeError):
                    continue
                e.el(e.el(page, "draw:frame", **pos), "draw:image", xlink__href=e.image(im.blob, im.ext), xlink__type="simple", xlink__show="embed", xlink__actuate="onLoad")
            elif sh.has_text_frame:
                couleur = fond(sh.fill) if hasattr(sh, "fill") else None
                titre = sh.is_placeholder and int(sh.placeholder_format.type or 0) in (1, 3)
                anc = {1: "top", 3: "middle", 4: "bottom"}.get(int(sh.text_frame.vertical_anchor) if sh.text_frame.vertical_anchor else 0, "middle" if titre else None)
                if not sh.text_frame.text.strip() and not couleur:
                    continue
                st = e.style("graphic", {"graphic": {"draw:fill": "solid" if couleur else "none", "draw:fill-color": f"#{couleur}" if couleur else None, "draw:stroke": "none", "draw:textarea-vertical-align": anc,
                                                     "draw:auto-grow-height": "false", "fo:wrap-option": "wrap"}})
                if couleur and sh.shape_type == T.AUTO_SHAPE:
                    x = e.el(page, "draw:custom-shape", draw__style_name=st, **pos); textes(sh.text_frame, x, sh)
                    ty = {9: "ellipse", 5: "round-rectangle"}.get(int(sh.auto_shape_type) if sh.auto_shape_type else 1, "rectangle")
                    chemin = "U 10800 10800 10800 10800 0 360 Z N" if ty == "ellipse" else "M 0 0 L 21600 0 21600 21600 0 21600 0 0 Z N"
                    e.el(x, "draw:enhanced-geometry", svg__viewBox="0 0 21600 21600", draw__type=ty, draw__enhanced_path=chemin)
                else:
                    fr = e.el(page, "draw:frame", draw__style_name=st, presentation__class="title" if titre else None, **pos)
                    textes(sh.text_frame, e.el(fr, "draw:text-box"), sh)
    for i, s in enumerate(pr.slides, 1):
        c = None
        for src in (s, s.slide_layout, s.slide_layout.slide_master):
            if src.element.cSld.find(qn("p:bg")) is not None:      # lire « background » la créerait
                c = fond(src.background.fill); break
        st = e.style("drawing-page", {"drawing-page": {"draw:fill": "solid" if c else "none", "draw:fill-color": f"#{c}" if c else None, "presentation:background-visible": "true"}})
        page = e.el(e.corps, "draw:page", draw__name=f"page{i}", draw__style_name=st, draw__master_page_name="Defaut")
        formes(s.shapes, page)
        if s.has_notes_slide and s.notes_slide.notes_text_frame is not None and (t := s.notes_slide.notes_text_frame.text.strip()):
            n = e.el(e.el(e.el(page, "presentation:notes"), "draw:frame", presentation__class="notes", svg__x="2cm", svg__y="14cm", svg__width="17cm", svg__height="12cm"), "draw:text-box")
            for l in t.split("\n"):
                e.texte(e.el(n, "text:p"), l)
    puces = "".join(f'<text:list-level-style-bullet text:level="{i}" text:bullet-char="•"><style:list-level-properties text:space-before="{0.6 * (i - 1):.1f}cm" text:min-label-width="0.6cm"/></text:list-level-style-bullet>' for i in range(1, 11))
    return e.octets(f'<office:styles><style:default-style style:family="graphic"><style:text-properties fo:font-size="18pt"/></style:default-style><text:list-style style:name="Puces">{puces}</text:list-style></office:styles>'
                    + _PAGE.format(props=f'fo:page-width="{pr.slide_width / 360000:.2f}cm" fo:page-height="{pr.slide_height / 360000:.2f}cm" fo:margin="0cm" style:print-orientation="landscape"',
                                   plus='<style:style style:name="dp1" style:family="drawing-page"/>', nom="Defaut", attr=' draw:style-name="dp1"'))


def exporter(ext: str, data: bytes) -> bytes:
    """Document Word, Excel ou PowerPoint → même contenu en OpenDocument."""
    return {".docx": _docx_odt, ".xlsx": _xlsx_ods, ".pptx": _pptx_odp}[ext](data)
