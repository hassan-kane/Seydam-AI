"""Texte d'une page PDF : lettres avec leur place, regroupées en lignes puis en blocs, et réécriture d'un bloc sur place.

Un PDF ne contient ni paragraphe ni mot : des ordres de dessin posent des lettres à des coordonnées. On rejoue ces ordres
pour retrouver chaque lettre (police, taille, couleur, position). Modifier un bloc, c'est retirer ses lettres des ordres
d'origine (l'avance est gardée, donc le reste ne bouge pas) et dessiner les nouvelles au même endroit, avec la police
d'origine si elle contient les lettres voulues, sinon avec une police proche incorporée au fichier.
"""
from __future__ import annotations

import io
import math
import os
import re
import sys
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from pypdf.generic import (ArrayObject, ByteStringObject, ContentStream, DecodedStreamObject, DictionaryObject, FloatObject, IndirectObject, NameObject,
                           NumberObject, TextStringObject)

from .documents import DocumentError

N = NameObject


def obj(x):
    return x.get_object() if hasattr(x, "get_object") else x


def mult(a, b):
    """a puis b (matrices PDF [a b c d e f])."""
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


def inverse(m):
    d = m[0] * m[3] - m[1] * m[2]
    if abs(d) < 1e-12:
        return None
    return (m[3] / d, -m[1] / d, -m[2] / d, m[0] / d, (m[2] * m[5] - m[3] * m[4]) / d, (m[1] * m[4] - m[0] * m[5]) / d)


def point(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


# ── Polices du fichier ────────────────────────────────────────────────────────
def _agl(nom: str) -> str:
    from fontTools.agl import toUnicode
    return toUnicode(nom.split(".")[0]) if nom != ".notdef" else ""


@lru_cache(maxsize=4)
def _codage(nom: str) -> dict[int, str]:
    if nom == "/StandardEncoding":
        from fontTools.encodings.StandardEncoding import StandardEncoding
        return {i: _agl(g) for i, g in enumerate(StandardEncoding) if g != ".notdef"}
    cp = "mac_roman" if nom == "/MacRomanEncoding" else "cp1252"
    out = {}
    for i in range(32, 256):
        try:
            out[i] = bytes([i]).decode(cp)
        except UnicodeDecodeError:
            out[i] = "•"
    return out


def _cmap(data: bytes) -> dict[int, str]:
    """Table ToUnicode : code → texte."""
    s, out = data.decode("latin-1"), {}
    uni = lambda h: bytes.fromhex(h if len(h) % 4 == 0 else h.zfill(4 * ((len(h) + 3) // 4))).decode("utf-16-be", "replace")
    for bloc in re.findall(r"beginbfchar(.*?)endbfchar", s, re.S):
        for a, b in re.findall(r"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]*)>", bloc):
            out[int(re.sub(r"\s", "", a), 16)] = uni(re.sub(r"\s", "", b))
    for bloc in re.findall(r"beginbfrange(.*?)endbfrange", s, re.S):
        for a, b, c, l in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f\s]+)>|\[(.*?)\])", bloc, re.S):
            a, b = int(a, 16), int(b, 16)
            if b - a > 70000:
                continue
            if l:
                for i, h in enumerate(re.findall(r"<([0-9A-Fa-f\s]*)>", l)):
                    out[a + i] = uni(re.sub(r"\s", "", h))
            else:
                t = uni(re.sub(r"\s", "", c))
                for i in range(b - a + 1):
                    out[a + i] = t[:-1] + chr(ord(t[-1]) + i) if t and ord(t[-1]) + i < 0x110000 else t
    return out


def _style(nom: str) -> tuple[str, bool, bool]:
    """« /ABCDEF+Calibri-BoldItalic » → (Calibri, gras, italique)."""
    n = re.sub(r"^/?([A-Z]{6}\+)?", "", nom)
    g, i = bool(re.search(r"bold|black|heavy|semibold|demi", n, re.I)), bool(re.search(r"ital|obli", n, re.I))
    fam = re.split(r"[-,]", n)[0]
    fam = re.sub(r"(PSMT|PS|MT)$", "", re.sub(r"(Bold|Italic|Regular|Oblique|BoldItalic)+$", "", fam)) or fam
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", fam), g, i


class Police:
    """Police d'une page : découpe des codes, largeurs, texte, et chemin inverse pour réécrire."""

    def __init__(self, nom: str, d: DictionaryObject):
        self.nom, self.d, base = nom, d, str(obj(d.get("/BaseFont")) or "/Helvetica")
        self.base, self.famille, (self.sous) = base, _style(base)[0], bool(re.match(r"/?[A-Z]{6}\+", base))
        _, self.gras, self.italique = _style(base)
        self.double, self.larg, self.lisible, self.defaut = obj(d.get("/Subtype")) == "/Type0", {}, True, 0.5
        tu = obj(d.get("/ToUnicode"))
        self.uni: dict[int, str] = {}
        if hasattr(tu, "get_data"):
            try:
                self.uni = _cmap(tu.get_data())
            except Exception:
                self.uni = {}
        prouves = set(self.uni)
        (self._double if self.double else self._simple)(d)
        fd = obj(d.get("/FontDescriptor")) or {}
        self.italique = self.italique or bool(int(obj(fd.get("/Flags")) or 0) & 64)
        self.type3 = obj(d.get("/Subtype")) == "/Type3"
        # lettres sûres : celles que la table du fichier cite ; pour une police complète, tout son codage
        self.codes = {}
        if not self.type3:
            for c in sorted(self.uni, reverse=True):
                t = self.uni[c]
                if len(t) == 1 and (c in prouves and self.sous or not self.sous and (not self.larg or self.larg.get(c, 0) > 0 or t == " ")):
                    self.codes[t] = c
        if not self.double and "\u00a0" in self.codes and " " not in self.codes:
            self.codes[" "] = self.codes["\u00a0"]

    def _simple(self, d):
        e = obj(d.get("/Encoding"))
        nb = str(obj(e.get("/BaseEncoding")) or "") if isinstance(e, DictionaryObject) else str(e or "")
        symb = any(x in self.base for x in ("Symbol", "Wingdings", "ZapfDingbats", "Webdings"))
        tab = {} if symb and not nb else dict(_codage(nb if nb in ("/WinAnsiEncoding", "/MacRomanEncoding") else "/StandardEncoding" if obj(d.get("/Subtype")) == "/Type1" else "/WinAnsiEncoding"))
        if isinstance(e, DictionaryObject) and obj(e.get("/Differences")):
            c = 0
            for x in obj(e["/Differences"]):
                x = obj(x)
                if isinstance(x, (int, float)):
                    c = int(x)
                else:
                    tab[c] = _agl(str(x)[1:]) or ("\ufffd" if str(x) != "/.notdef" else "")
                    c += 1
        self.uni = {**tab, **{k: v for k, v in self.uni.items() if v}}
        w, p = obj(d.get("/Widths")), int(obj(d.get("/FirstChar")) or 0)
        ech = 0.001
        if obj(d.get("/Subtype")) == "/Type3" and obj(d.get("/FontMatrix")):
            ech = abs(float(obj(d["/FontMatrix"])[0])) or 0.001
        if w:
            self.larg = {p + i: float(obj(x) or 0) * ech for i, x in enumerate(w)}
            fd = obj(d.get("/FontDescriptor")) or {}
            self.defaut = float(obj(fd.get("/MissingWidth")) or 0) / 1000
        else:
            mes = Standard(self.famille, self.gras, self.italique)
            self.larg = {c: mes.largeur(t) for c, t in self.uni.items() if len(t) == 1}

    def _double(self, d):
        e = obj(d.get("/Encoding"))
        self.lisible = str(e) == "/Identity-H" and bool(self.uni)
        f = obj(obj(d.get("/DescendantFonts"))[0])
        self.defaut = float(obj(f.get("/DW")) if f.get("/DW") is not None else 1000) / 1000
        w, i = obj(f.get("/W")) or [], 0
        w = [obj(x) for x in w]
        while i < len(w) - 1:
            a = int(w[i])
            if isinstance(w[i + 1], ArrayObject):
                for k, x in enumerate(w[i + 1]):
                    self.larg[a + k] = float(obj(x)) / 1000
                i += 2
            elif i + 2 < len(w):
                for k in range(a, min(int(w[i + 1]), a + 70000) + 1):
                    self.larg[k] = float(w[i + 2]) / 1000
                i += 3
            else:
                break

    def decouper(self, b: bytes) -> list[int]:
        return [int.from_bytes(b[i:i + 2], "big") for i in range(0, len(b) - 1, 2)] if self.double else list(b)

    def largeur_code(self, c: int) -> float:
        return self.larg.get(c, self.defaut)

    def texte(self, c: int) -> str:
        return self.uni.get(c, "\ufffd")

    # pour réécrire
    def sait(self, t: str) -> bool:
        return t in self.codes

    def largeur(self, t: str) -> float:
        return self.largeur_code(self.codes[t])

    def coder(self, t: str) -> bytes:
        return self.codes[t].to_bytes(2 if self.double else 1, "big")


# ── Polices de remplacement ───────────────────────────────────────────────────
# fichiers connus par famille : normal, gras, italique, gras italique (dossiers de polices du système, rien d'autre n'est lu)
FICHIERS = {
    "arial": ("arial.ttf|LiberationSans-Regular.ttf|Arial.ttf", "arialbd.ttf|LiberationSans-Bold.ttf|Arial Bold.ttf", "ariali.ttf|LiberationSans-Italic.ttf|Arial Italic.ttf", "arialbi.ttf|LiberationSans-BoldItalic.ttf|Arial Bold Italic.ttf"),
    "calibri": ("calibri.ttf|Carlito-Regular.ttf", "calibrib.ttf|Carlito-Bold.ttf", "calibrii.ttf|Carlito-Italic.ttf", "calibriz.ttf|Carlito-BoldItalic.ttf"),
    "aptos": ("aptos.ttf|calibri.ttf", "aptos-bold.ttf|calibrib.ttf", "aptos-italic.ttf|calibrii.ttf", "aptos-bold-italic.ttf|calibriz.ttf"),
    "times new roman": ("times.ttf|LiberationSerif-Regular.ttf|Times New Roman.ttf", "timesbd.ttf|LiberationSerif-Bold.ttf|Times New Roman Bold.ttf", "timesi.ttf|LiberationSerif-Italic.ttf|Times New Roman Italic.ttf", "timesbi.ttf|LiberationSerif-BoldItalic.ttf|Times New Roman Bold Italic.ttf"),
    "courier new": ("cour.ttf|LiberationMono-Regular.ttf|Courier New.ttf", "courbd.ttf|LiberationMono-Bold.ttf|Courier New Bold.ttf", "couri.ttf|LiberationMono-Italic.ttf|Courier New Italic.ttf", "courbi.ttf|LiberationMono-BoldItalic.ttf|Courier New Bold Italic.ttf"),
    "verdana": ("verdana.ttf|DejaVuSans.ttf|Verdana.ttf", "verdanab.ttf|DejaVuSans-Bold.ttf|Verdana Bold.ttf", "verdanai.ttf|DejaVuSans-Oblique.ttf|Verdana Italic.ttf", "verdanaz.ttf|DejaVuSans-BoldOblique.ttf|Verdana Bold Italic.ttf"),
    "georgia": ("georgia.ttf|DejaVuSerif.ttf|Georgia.ttf", "georgiab.ttf|DejaVuSerif-Bold.ttf|Georgia Bold.ttf", "georgiai.ttf|Georgia Italic.ttf", "georgiaz.ttf|Georgia Bold Italic.ttf"),
    "tahoma": ("tahoma.ttf|Tahoma.ttf", "tahomabd.ttf|Tahoma Bold.ttf"),
    "trebuchet ms": ("trebuc.ttf|Trebuchet MS.ttf", "trebucbd.ttf|Trebuchet MS Bold.ttf", "trebucit.ttf|Trebuchet MS Italic.ttf", "trebucbi.ttf|Trebuchet MS Bold Italic.ttf"),
    "segoe ui": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"), "consolas": ("consola.ttf", "consolab.ttf", "consolai.ttf", "consolaz.ttf"),
    "candara": ("Candara.ttf", "Candarab.ttf", "Candarai.ttf", "Candaraz.ttf"), "corbel": ("corbel.ttf", "corbelb.ttf", "corbeli.ttf", "corbelz.ttf"),
    "palatino linotype": ("pala.ttf", "palab.ttf", "palai.ttf", "palabi.ttf"), "garamond": ("GARA.TTF", "GARABD.TTF", "GARAIT.TTF"), "century gothic": ("GOTHIC.TTF", "GOTHICB.TTF", "GOTHICI.TTF", "GOTHICBI.TTF"),
}
SECOURS = ("segoe ui", "arial", "verdana")          # pour une lettre absente de la police voulue
AUTRES = "DejaVuSans.ttf|NotoSans-Regular.ttf|Arial Unicode.ttf|NotoSansArabic-Regular.ttf|simhei.ttf|malgun.ttf|YuGothR.ttc|msyh.ttc|meiryo.ttc"


@lru_cache(maxsize=1)
def _dossiers() -> list[Path]:
    if sys.platform == "win32":
        return [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
    if sys.platform == "darwin":
        return [Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"), Path("/System/Library/Fonts")]
    r = [Path("/usr/share/fonts/truetype"), Path("/usr/share/fonts/TTF"), Path("/usr/share/fonts")]
    return [p for b in r if b.is_dir() for p in (b, *(x for x in sorted(b.iterdir()) if x.is_dir()))]


@lru_cache(maxsize=64)
def _fichier(noms: str) -> Path | None:
    return next((d / n for n in noms.split("|") for d in _dossiers() if (d / n).is_file()), None)


@lru_cache(maxsize=24)
def _ouvrir_police(p: Path):
    from fontTools.ttLib import TTFont
    t = TTFont(p, fontNumber=0, lazy=True)
    if "glyf" not in t or "OS/2" in t and t["OS/2"].fsType & 0x0002:          # incorporation interdite par la police
        return None
    return t, t.getBestCmap(), t["hmtx"], t["head"].unitsPerEm


class Systeme:
    """Police du système, incorporée au PDF avec les seules lettres utilisées."""

    def __init__(self, p: Path):
        self.p, (self.t, self.cmap, self.hmtx, self.em) = p, _ouvrir_police(p)
        self.vus: set[str] = set()

    def sait(self, t: str) -> bool:
        return ord(t) in self.cmap

    def largeur(self, t: str) -> float:
        return self.hmtx[self.cmap[ord(t)]][0] / self.em

    def coder(self, t: str) -> bytes:
        self.vus.add(t)
        return self.t.getGlyphID(self.cmap[ord(t)]).to_bytes(2, "big")

    def incorporer(self, writer) -> IndirectObject:
        import logging

        from fontTools import subset
        logging.getLogger("fontTools").setLevel(logging.ERROR)      # tables facultatives laissées de côté : sans effet ici
        from fontTools.ttLib import TTFont
        o = subset.Options(retain_gids=True, notdef_outline=True, hinting=False, layout_features=[], name_IDs=[], drop_tables=["DSIG", "GSUB", "GPOS", "GDEF", "kern", "meta", "PCLT"])
        s = subset.Subsetter(o)
        s.populate(text="".join(self.vus) or " ")
        t = TTFont(self.p, fontNumber=0)
        s.subset(t)
        b = io.BytesIO()
        t.save(b)
        ff = DecodedStreamObject()
        ff.set_data(b.getvalue())
        ff[N("/Length1")] = NumberObject(len(b.getvalue()))
        ff = ff.flate_encode()
        n = "/SEYDAM+" + (self.t["name"].getDebugName(6) or self.p.stem).replace(" ", "")
        h, g = self.t["hhea"], {c: self.t.getGlyphID(self.cmap[ord(c)]) for c in self.vus}
        e = 1000 / self.em
        fd = DictionaryObject({N("/Type"): N("/FontDescriptor"), N("/FontName"): N(n), N("/Flags"): NumberObject(4), N("/ItalicAngle"): NumberObject(0), N("/StemV"): NumberObject(80),
                               N("/FontBBox"): ArrayObject(NumberObject(round(getattr(self.t["head"], k) * e)) for k in ("xMin", "yMin", "xMax", "yMax")),
                               N("/Ascent"): NumberObject(round(h.ascent * e)), N("/Descent"): NumberObject(round(h.descent * e)), N("/CapHeight"): NumberObject(700), N("/FontFile2"): writer._add_object(ff)})
        w = ArrayObject(x for c, i in sorted(g.items(), key=lambda q: q[1]) for x in (NumberObject(i), ArrayObject([NumberObject(round(self.largeur(c) * 1000))])))
        cid = DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/CIDFontType2"), N("/BaseFont"): N(n), N("/CIDToGIDMap"): N("/Identity"), N("/DW"): NumberObject(1000), N("/W"): w,
                                N("/CIDSystemInfo"): DictionaryObject({N("/Registry"): TextStringObject("Adobe"), N("/Ordering"): TextStringObject("Identity"), N("/Supplement"): NumberObject(0)}),
                                N("/FontDescriptor"): writer._add_object(fd)})
        l = [f"<{i:04X}> <{c.encode('utf-16-be').hex().upper()}>" for c, i in g.items()]
        tu = DecodedStreamObject()
        tu.set_data(("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Seydam def /CMapType 2 def 1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
                     + "".join(f"{len(l[k:k + 100])} beginbfchar\n" + "\n".join(l[k:k + 100]) + "\nendbfchar\n" for k in range(0, len(l), 100)) + "endcmap end end").encode())
        return writer._add_object(DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/Type0"), N("/BaseFont"): N(n), N("/Encoding"): N("/Identity-H"),
                                                    N("/DescendantFonts"): ArrayObject([writer._add_object(cid)]), N("/ToUnicode"): writer._add_object(tu.flate_encode())}))


# largeurs des polices de base quand aucune police du système ne peut servir de mesure (Helvetica, codes 32 à 126)
_HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667,
         611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]


class Standard:
    """Une des polices que tout lecteur PDF possède (Helvetica, Times, Courier)."""

    def __init__(self, famille: str, gras: bool, italique: bool):
        f = famille.lower()
        self.g = "courier" if re.search(r"cour|mono|consol", f) else "times" if re.search(r"times|serif|roman|georgia|garamond|palat|cambria|book|minion", f) and "sans" not in f else "helvetica"
        s = ("Bold" if gras else "") + (("Italic" if self.g == "times" else "Oblique") if italique else "")
        self.base = {"courier": "/Courier", "times": "/Times", "helvetica": "/Helvetica"}[self.g] + ("-" + s if s else "-Roman" if self.g == "times" else "")
        x = {"courier": "courier new", "times": "times new roman", "helvetica": "arial"}[self.g]
        self.mesure = _systeme(x, gras, italique)

    def sait(self, t: str) -> bool:
        try:
            return t.encode("cp1252") >= b" "
        except UnicodeEncodeError:
            return False

    def largeur(self, t: str) -> float:
        if self.g == "courier":
            return 0.6
        if self.mesure and self.mesure.sait(t):
            return self.mesure.largeur(t)
        return (_HELV[ord(t) - 32] if 32 <= ord(t) < 127 else 556) / 1000 * (0.9 if self.g == "times" else 1)

    def coder(self, t: str) -> bytes:
        return t.encode("cp1252")

    def incorporer(self, writer) -> IndirectObject:
        return writer._add_object(DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/Type1"), N("/BaseFont"): N(self.base), N("/Encoding"): N("/WinAnsiEncoding")}))


def _systeme(famille: str, gras: bool, italique: bool) -> Systeme | None:
    l = FICHIERS.get(famille.lower())
    if not l:
        return None
    for i in dict.fromkeys((gras + 2 * italique, int(gras), 0)):
        p = _fichier(l[i]) if i < len(l) else None
        if p and _ouvrir_police(p):
            return Systeme(p)
    return None


class Trousse:
    """Choisit une police pour chaque lettre d'un texte, puis incorpore celles qui ont servi."""

    def __init__(self):
        self.cache: dict = {}

    def pour(self, t: str, famille: str, gras: bool, italique: bool):
        k = (famille.lower(), gras, italique)
        if k not in self.cache:
            f = re.sub(r"\s+", " ", famille.lower())
            f = {"helvetica": "arial", "liberation sans": "arial", "arimo": "arial", "times": "times new roman", "liberation serif": "times new roman", "courier": "courier new", "carlito": "calibri"}.get(f, f)
            base = Standard(famille, gras, italique)
            proche = {"courier": "courier new", "times": "times new roman", "helvetica": "arial"}[base.g]
            self.cache[k] = [x for x in (_systeme(f, gras, italique), _systeme(proche, gras, italique), base) if x]
        for p in self.cache[k]:
            if p.sait(t):
                return p
        for s in SECOURS:
            q = self.cache.setdefault(("", s, gras), _systeme(s, gras, False))
            if q and q.sait(t):
                return q
        for n in AUTRES.split("|"):
            if ("", n) not in self.cache:
                p = _fichier(n)
                self.cache[("", n)] = Systeme(p) if p and _ouvrir_police(p) else None
            q = self.cache[("", n)]
            if q and q.sait(t):
                return q
        return None


# ── Lecture d'une page ────────────────────────────────────────────────────────
class Lettre:
    __slots__ = ("op", "i", "t", "x", "y", "x2", "y2", "taille", "angle", "police", "coul", "cache", "avance", "code", "u", "v", "u2")

    def __init__(self, **k):
        for a, b in k.items():
            setattr(self, a, b)
        c, s = math.cos(self.angle), math.sin(self.angle)
        self.u, self.v, self.u2 = self.x * c + self.y * s, -self.x * s + self.y * c, self.x2 * c + self.y2 * s


def _hex(c, defaut="000000") -> str:
    try:
        c = [min(1.0, max(0.0, float(x))) for x in c]
    except (TypeError, ValueError):
        return defaut
    if len(c) == 1:
        c = c * 3
    elif len(c) == 4:
        c = [(1 - x) * (1 - c[3]) for x in c[:3]]
    return "".join(f"{round(x * 255):02X}" for x in c) if len(c) == 3 else defaut


class Page:
    """Contenu d'une page : ordres de dessin, lettres, images et sous-dessins posés."""

    def __init__(self, page, doc):
        self.page, self.doc = page, doc
        c = page.get("/Contents")
        self.flux = ContentStream(obj(c), doc) if c is not None else None
        self.ordres = list(self.flux.operations) if self.flux is not None else []
        self.polices: dict[str, Police] = {}
        self.lettres: list[Lettre] = []
        self.poses: list[dict] = []             # images et dessins : {op, rect, image}
        self.etats: dict[int, tuple] = {}       # repère (CTM) à la fin de chaque bloc de texte
        self.fins: dict[int, int] = {}          # ordre de texte → fin de son bloc
        self._lire()
        for x in self.lettres:                  # une lettre déjà dessinée sur la page peut l'être encore
            if len(x.t) == 1 and x.t != "\ufffd" and not x.police.type3:
                x.police.codes.setdefault(x.t, x.code)

    def police(self, nom: str) -> Police | None:
        if nom not in self.polices:
            r = obj(self.page.get("/Resources")) or {}
            d = obj((obj(r.get("/Font")) or {}).get(nom))
            try:
                self.polices[nom] = Police(nom, d) if d else None
            except (KeyError, TypeError, ValueError, IndexError, AttributeError):
                self.polices[nom] = None
        return self.polices[nom]

    def _lire(self):
        ctm, pile = (1, 0, 0, 1, 0, 0), []
        e = {"f": None, "t": 1.0, "tc": 0.0, "tw": 0.0, "th": 1.0, "tl": 0.0, "ts": 0.0, "tr": 0, "c": "000000"}
        tm = tlm = (1, 0, 0, 1, 0, 0)
        ouverts: list[int] = []
        f = lambda x: float(x)
        for k, (o, op) in enumerate(self.ordres):
            try:
                if op == b"q":
                    pile.append((ctm, dict(e)))
                elif op == b"Q":
                    if pile:
                        ctm, e = pile.pop()
                elif op == b"cm":
                    ctm = mult(tuple(map(f, o)), ctm)
                elif op == b"BT":
                    tm = tlm = (1, 0, 0, 1, 0, 0)
                    ouverts = []
                elif op == b"ET":
                    self.etats[k] = ctm
                    for x in ouverts:
                        self.fins[x] = k
                elif op == b"Tf":
                    e["f"], e["t"] = self.police(str(o[0])), f(o[1])
                elif op == b"Tc":
                    e["tc"] = f(o[0])
                elif op == b"Tw":
                    e["tw"] = f(o[0])
                elif op == b"Tz":
                    e["th"] = f(o[0]) / 100
                elif op == b"TL":
                    e["tl"] = f(o[0])
                elif op == b"Ts":
                    e["ts"] = f(o[0])
                elif op == b"Tr":
                    e["tr"] = int(o[0])
                elif op in (b"Td", b"TD"):
                    if op == b"TD":
                        e["tl"] = -f(o[1])
                    tm = tlm = mult((1, 0, 0, 1, f(o[0]), f(o[1])), tlm)
                elif op == b"Tm":
                    tm = tlm = tuple(map(f, o))
                elif op == b"T*":
                    tm = tlm = mult((1, 0, 0, 1, 0, -e["tl"]), tlm)
                elif op in (b"Tj", b"TJ", b"'", b'"'):
                    if op in (b"'", b'"'):
                        tm = tlm = mult((1, 0, 0, 1, 0, -e["tl"]), tlm)
                        if op == b'"':
                            e["tw"], e["tc"] = f(o[0]), f(o[1])
                    ouverts.append(k)
                    tm = self._montrer(k, o[-1] if op != b"TJ" else o[0], e, tm, ctm)
                elif op in (b"rg", b"g", b"k", b"sc", b"scn"):
                    e["c"] = _hex(o) if o and not isinstance(o[-1], NameObject) else "000000"
                elif op == b"cs":
                    e["c"] = "000000"
                elif op == b"Do":
                    self._poser(k, str(o[0]), ctm)
                elif op == b"INLINE IMAGE":
                    self.poses.append({"op": k, "image": True, "rect": _cadre(ctm, (0, 0, 1, 1))})
                elif op == b"gs":
                    g = obj((obj((obj(self.page.get("/Resources")) or {}).get("/ExtGState")) or {}).get(str(o[0]))) or {}
                    if g.get("/Font"):
                        l = obj(g["/Font"])
                        e["f"], e["t"] = Police("", obj(l[0])), f(obj(l[1]))
            except (TypeError, ValueError, IndexError, KeyError):
                continue

    def _poser(self, k, nom, ctm):
        x = obj((obj((obj(self.page.get("/Resources")) or {}).get("/XObject")) or {}).get(nom))
        if x is None:
            return
        if obj(x.get("/Subtype")) == "/Image":
            self.poses.append({"op": k, "image": True, "rect": _cadre(ctm, (0, 0, 1, 1))})
        else:
            m = tuple(float(obj(v)) for v in obj(x.get("/Matrix")) or (1, 0, 0, 1, 0, 0))
            self.poses.append({"op": k, "image": False, "rect": _cadre(mult(m, ctm), tuple(float(obj(v)) for v in obj(x["/BBox"])))})

    def _montrer(self, k, x, e, tm, ctm):
        p, t, th = e["f"], e["t"], e["th"]
        if p is None:
            return tm
        i = 0
        for y in x if isinstance(x, (list, ArrayObject)) else [x]:
            if isinstance(y, (int, float)):
                tm = mult((1, 0, 0, 1, -float(y) / 1000 * t * th, 0), tm)
                i += 1
                continue
            m = mult(tm, ctm)
            angle, ech = math.atan2(m[1], m[0]), math.hypot(m[2], m[3])
            if t < 0:
                angle += math.pi
            for c in p.decouper(octets_de(y)):
                w = (p.largeur_code(c) * t + e["tc"] + (e["tw"] if c == 32 and not p.double else 0)) * th
                x0, y0 = point(m, 0, e["ts"])
                larg = (p.largeur_code(c) * t) * th
                x1, y1 = point(m, larg, e["ts"])
                s = p.texte(c)
                self.lettres.append(Lettre(op=k, i=i, t=s, x=x0, y=y0, x2=x1, y2=y1, taille=abs(t) * ech, angle=round(angle, 3), police=p, coul=e["c"], cache=e["tr"] in (3, 7), avance=w, code=c))
                tm = mult((1, 0, 0, 1, w, 0), tm)
                m = mult(tm, ctm)
                i += 1
        return tm

    # ── écriture ──
    def retirer(self, lettres: list[Lettre]) -> int | None:
        """Retire ces lettres des ordres de dessin ; la place qu'elles prenaient est gardée. Renvoie l'ordre après lequel redessiner."""
        par: dict[int, set[int]] = {}
        for l in lettres:
            par.setdefault(l.op, set()).add(l.i)
        etat = {l.op: l for l in self.lettres}
        avances = {(l.op, l.i): l.avance for l in lettres}
        for k, parts in par.items():
            o, op = self.ordres[k]
            src = o[0] if op == b"TJ" else [o[-1]]
            out, i, p = ArrayObject(), 0, etat[k].police
            unite = self._unite(k)
            taille = 2 if p.double else 1
            for y in src:
                if isinstance(y, (int, float)):
                    out.append(y)
                    i += 1
                    continue
                b, garde = octets_de(y), b""
                for j in range(0, len(b) - taille + 1, taille):
                    if i in parts:
                        if garde:
                            out.append(ByteStringObject(garde))
                            garde = b""
                        out.append(FloatObject(round(-avances[(k, i)] / unite * 1000, 3)) if unite else NumberObject(0))
                    else:
                        garde += b[j:j + taille]
                    i += 1
                if garde:
                    out.append(ByteStringObject(garde))
            if op in (b"'", b'"'):              # ces ordres changent aussi de ligne : on garde cet effet
                avant = [([], b"T*")] if op == b"'" else [([o[0]], b"Tw"), ([o[1]], b"Tc"), ([], b"T*")]
                self.ordres[k] = (avant, out)
            else:
                self.ordres[k] = ([out], b"TJ")
        return min((self.fins.get(k, k) for k in par), default=None)

    def _unite(self, k) -> float:
        """Taille × étirement horizontal en vigueur à l'ordre k (unité des décalages d'un TJ)."""
        t, th, pile = 1.0, 1.0, []
        for o, op in self.ordres[:k]:
            if op == b"q":
                pile.append((t, th))
            elif op == b"Q" and pile:
                t, th = pile.pop()
            elif op == b"Tf":
                t = float(o[1])
            elif op == b"Tz":
                th = float(o[0]) / 100
        return t * th

    def inserer(self, k: int | None, dessin: list) -> None:
        """Ajoute des ordres après l'ordre k, dans le repère de la page."""
        if k is None or k not in self.etats or inverse(self.etats[k]) is None:
            self.ordres = [([], b"q"), *self.ordres, ([], b"Q"), ([], b"q"), *dessin, ([], b"Q")]
            return
        o, op = self.ordres[k]
        m = inverse(self.etats[k])
        self.ordres[k] = ("suite", [(o, op), ([], b"q"), (nombres(m), b"cm"), *dessin, ([], b"Q")])

    def ranger(self) -> None:
        """Écrit les ordres changés dans la page."""
        plat = []
        for o, op in self.ordres:
            if o == "suite":
                plat += op
            elif isinstance(o, list) and o and isinstance(o[0], tuple):
                plat += [*o, ([op], b"TJ")]
            else:
                plat.append((o, op))
        c = ContentStream(None, self.doc)
        c.operations = plat
        s = DecodedStreamObject()
        s.set_data(c.get_data())
        self.page[N("/Contents")] = self.doc._add_object(s.flate_encode())


def octets_de(x) -> bytes:
    return bytes(x) if isinstance(x, (bytes, bytearray)) else x.original_bytes if isinstance(x, TextStringObject) else str(x).encode("latin-1", "replace")


def nombres(l) -> list:
    return [FloatObject(round(float(x), 5)) for x in l]


def _cadre(m, r) -> list[float]:
    pts = [point(m, x, y) for x in (r[0], r[2]) for y in (r[1], r[3])]
    return [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]


# ── Lignes et blocs ───────────────────────────────────────────────────────────
PUCE = re.compile(r"^\s*(?:[•●○◦▪■□–—\-*·\uf0b7\uf0a7]|\(?\d{1,3}[.)]|[a-zA-Z][.)])\s")
NOMBRE = re.compile(r"^[-+(]?\s*[\d\s\u00a0\u202f.,]+\s*[)%€$£]?\s*(?:€|EUR|USD|HT|TTC)?$")


class Ligne:
    def __init__(self, l: list[Lettre]):
        self.l = l
        self.u, self.u2, self.v = min(x.u for x in l), max(x.u2 for x in l if x.t.strip() or len(l) == 1), l[0].v
        self.taille, self.angle = max(x.taille for x in l), l[0].angle

    def texte(self) -> str:
        out, avant = [], None
        for x in self.l:
            if avant is not None and x.u - avant.u2 > 0.17 * x.taille and not avant.t.endswith(" ") and not x.t.startswith(" "):
                out.append(" ")
            out.append(x.t)
            avant = x
        return "".join(out)


def lignes(lettres: list[Lettre]) -> list[Ligne]:
    """Lettres d'une même ligne de base, sans grand trou (une colonne ou une cellule voisine fait une autre ligne)."""
    out: list[list[Lettre]] = []
    for x in lettres:
        if x.taille < 0.5 or not x.t or x.t in "\r\n":
            continue
        for l in reversed(out[-12:]):
            d = l[-1]
            if d.angle == x.angle and d.cache == x.cache and abs(d.v - x.v) < 0.32 * max(d.taille, x.taille) and -0.6 * x.taille < x.u - d.u2 < (1.1 if " " in (d.t, x.t) else 0.9) * max(d.taille, x.taille):
                l.append(x)
                break
        else:
            out.append([x])
    r = []
    for l in out:
        while len(l) > 1 and not l[-1].t.strip():
            l = l[:-1]
        while len(l) > 1 and not l[0].t.strip():
            l = l[1:]
        if any(x.t.strip() for x in l):
            r.append(Ligne(l))
    return r


class Bloc:
    """Paragraphe, titre ou cellule : des lignes qui se suivent."""

    def __init__(self, l: list[Ligne]):
        self.l = l
        self.angle, self.taille = l[0].angle, max(x.taille for x in l)
        self.u, self.u2 = min(x.u for x in l), max(x.u2 for x in l)
        self.pas = (l[0].v - l[-1].v) / (len(l) - 1) if len(l) > 1 else 1.2 * self.taille
        self.id = 0

    def texte(self) -> str:
        out = ""
        for i, l in enumerate(self.l):
            t = l.texte().strip()
            out += t if not i else t if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]$", out) else (" " + t)
        return out

    def alignement(self, gauche: float, droite: float) -> str:
        g, d, t = [x.u for x in self.l], [x.u2 for x in self.l], 0.25 * self.taille
        if len(self.l) > 1:
            if max(g[1:]) - min(g[1:]) <= t:
                return "justify" if len(self.l) > 2 and max(d[:-1]) - min(d[:-1]) <= t else "left"
            c = [(a + b) / 2 for a, b in zip(g, d)]
            return "center" if max(c) - min(c) <= 2 * t else "right" if max(d) - min(d) <= t else "left"
        if NOMBRE.match(self.texte()) and g[0] > gauche + 60:
            return "right"
        return "center" if abs((g[0] + d[0]) / 2 - (gauche + droite) / 2) < 2 and g[0] > gauche + 40 else "left"

    def cadre(self) -> list[float]:
        c, s = math.cos(self.angle), math.sin(self.angle)
        v1, v2 = self.l[-1].v - 0.24 * self.taille, self.l[0].v + 0.86 * self.l[0].taille
        p = [(u * c - v * s, u * s + v * c) for u in (self.u, self.u2) for v in (v1, v2)]
        return [round(f(q[i] for q in p), 2) for f, i in ((min, 0), (min, 1), (max, 0), (max, 1))]


def blocs(ls: list[Ligne]) -> list[Bloc]:
    piles: list[list[Ligne]] = []
    for l in ls:
        for p in reversed(piles[-10:]):
            d = p[-1]
            pas = d.v - l.v
            if (d.angle == l.angle and abs(d.taille - l.taille) < 0.08 * l.taille and 0.75 * l.taille < pas < 1.95 * l.taille and min(d.u2, l.u2) - max(d.u, l.u) > 0
                    and (len(p) < 2 or abs(pas - (p[-2].v - d.v)) < 0.22 * l.taille) and d.l[0].cache == l.l[0].cache):
                p.append(l)
                break
        else:
            piles.append([l])
    def voisin(l):
        return any(x is not l and x.angle == l.angle and abs(x.v - l.v) < 0.5 * l.taille for x in ls)
    out = []
    for p in piles:                       # une ligne courte suivie d'un mot qui y aurait tenu : le paragraphe s'arrête là
        droite, cur = max(x.u2 for x in p), [p[0]]
        cellules = droite - min(x.u for x in p) < 14 * p[0].taille and all(voisin(x) for x in p)      # colonne étroite d'un tableau : une cellule par ligne
        for a, b in zip(p, p[1:]):
            mot = re.match(r"\S*", b.texte().strip())[0]
            larg = sum(x.u2 - x.u for x in b.l[:len(mot)])
            centre = abs((a.u + a.u2) / 2 - (b.u + b.u2) / 2) < 0.2 * a.taille and abs(a.u - b.u) > 0.5 * a.taille
            gras = [x.l[0].police.gras and all(y.police.gras for y in x.l) for x in (a, b)]
            if cellules or PUCE.match(b.texte()) or gras[0] != gras[1] or not centre and (droite - a.u2 > larg + 0.35 * a.taille or b.u - a.u > 1.2 * a.taille and not PUCE.match(a.texte())):
                out.append(Bloc(cur))
                cur = [b]
            else:
                cur.append(b)
        out.append(Bloc(cur))
    return out


# ── Réécrire ──────────────────────────────────────────────────────────────────
class Style:
    __slots__ = ("police", "famille", "gras", "italique", "taille", "coul")

    def __init__(self, police, famille, gras, italique, taille, coul):
        self.police, self.famille, self.gras, self.italique, self.taille, self.coul = police, famille, gras, italique, taille, coul

    def avec(self, **k):
        s = Style(self.police, self.famille, self.gras, self.italique, self.taille, self.coul)
        for a, b in k.items():
            setattr(s, a, b)
        if {"famille", "gras", "italique"} & set(k) and any(getattr(self, a) != b for a, b in k.items() if a in ("famille", "gras", "italique")):
            s.police = None
        return s


def style_de(x: Lettre) -> Style:
    p = x.police
    return Style(p, p.famille, p.gras, p.italique, x.taille, x.coul)


ESPACES = {"\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2011": "-", "\t": " ", "\u2019": "'", "'": "\u2019"}


def choisir_police(t: str, s: Style, tr: Trousse):
    """(lettre à écrire, police) : police d'origine, sinon une proche."""
    for c in (t, ESPACES.get(t)):
        if c and s.police is not None and s.police.sait(c):
            return c, s.police
    for c in (t, ESPACES.get(t)):
        p = tr.pour(c, s.famille, s.gras, s.italique) if c else None
        if p:
            return c, p
    raise DocumentError(f"aucune police de cet ordinateur ne contient « {t} »")


def styler(bloc: Bloc, texte: str) -> list[tuple[str, Style]]:
    """Chaque lettre gardée conserve son aspect ; une lettre nouvelle prend celui de sa voisine."""
    src: list[tuple[str, Style]] = []
    for i, l in enumerate(bloc.l):
        if i and src and src[-1][0] != " " and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]$", src[-1][0]):
            src.append((" ", src[-1][1]))
        avant = None
        for x in l.l:
            s = style_de(x)
            if avant is not None and x.u - avant.u2 > 0.17 * x.taille and not avant.t.endswith(" ") and not x.t.startswith(" "):
                src.append((" ", s))
            src += [(c, s) for c in x.t]
            avant = x
    a, out = "".join(c for c, _ in src), []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, texte, autojunk=False).get_opcodes():
        if op == "equal":
            out += src[i1:i2]
        elif op != "delete":
            s = src[i1][1] if op == "replace" else src[max(0, i1 - 1)][1]
            out += [(c, s) for c in texte[j1:j2]]
    return out


def composer(lettres: list[tuple[str, Style]], largeur: float, tr: Trousse, ech: float = 1.0) -> list[list[tuple]]:
    """Découpe en lignes. Une lettre composée : (texte, police, taille, couleur, largeur)."""
    out, ligne, mot, w, wm = [], [], [], 0.0, 0.0

    def poser():
        nonlocal ligne, mot, w, wm
        if mot and ligne and w + wm > largeur + 0.5:
            out.append(ligne)
            ligne, w = [], 0.0
        ligne += mot
        w += wm
        mot, wm = [], 0.0
    for t, s in lettres:
        if t == "\n":
            poser()
            out.append(ligne)
            ligne, w = [], 0.0
            continue
        c, p = choisir_police(t, s, tr)
        x = (c, p, s.taille * ech, s.coul, p.largeur(c) * s.taille * ech)
        if t.isspace() and t not in "\u00a0\u202f":
            poser()
            ligne.append(x)
            w += x[4]
            continue
        if wm + x[4] > largeur and mot:           # mot plus long que la ligne
            poser()
        mot.append(x)
        wm += x[4]
        if t in "-/" or "\u3040" <= t <= "\u9fff":
            poser()
    poser()
    out.append(ligne)
    for l in out:
        while l and l[-1][0].isspace():
            l.pop()
    return out


def dessiner(ligne: list[tuple], u: float, v: float, angle: float, noms: dict, etire: float = 0.0) -> list:
    """Ordres de dessin d'une ligne composée ; noms : police → nom dans les ressources ; etire : espace ajouté entre les mots."""
    if not ligne:
        return []
    c, s = math.cos(angle), math.sin(angle)
    out, i, w = [([], b"BT")], 0, 0.0
    while i < len(ligne):
        j, (_, p, t, k, _) = i, ligne[i]
        arr, b = ArrayObject(), b""
        x = u + w
        while j < len(ligne) and ligne[j][1] is p and ligne[j][2] == t and ligne[j][3] == k:
            b += p.coder(ligne[j][0])
            w += ligne[j][4]
            if etire and ligne[j][0].isspace():
                arr.append(ByteStringObject(b))
                arr.append(FloatObject(round(-etire / t * 1000, 3)))
                b = b""
                w += etire
            j += 1
        if b:
            arr.append(ByteStringObject(b))
        noms.setdefault(p, None)
        out += [([p, FloatObject(round(t, 4))], b"Tf"), (nombres(int(k[q:q + 2], 16) / 255 for q in (0, 2, 4)), b"rg"), (nombres((c, s, -s, c, x * c - v * s, x * s + v * c)), b"Tm"), ([arr], b"TJ")]
        i = j
    # l'état du texte autour ne doit pas jouer sur nos lettres
    return [([], b"q"), *[([NumberObject(0)], o) for o in (b"Tc", b"Tw", b"Ts", b"Tr")], ([NumberObject(100)], b"Tz"), *out, ([], b"ET"), ([], b"Q")]


def nommer(dessin: list, noms: dict, ressources: DictionaryObject, writer) -> list:
    """Remplace les polices par leur nom dans les ressources, en incorporant les nouvelles."""
    fonts = obj(ressources.get("/Font"))
    if fonts is None:
        fonts = DictionaryObject()
        ressources[N("/Font")] = fonts
    for p in list(noms):
        if isinstance(p, Police) and p.nom and p.nom in fonts and obj(fonts.get(p.nom)) is p.d:
            noms[p] = p.nom
        elif noms[p] is None:
            k = 1
            while f"/Sy{k}" in fonts:
                k += 1
            fonts[N(f"/Sy{k}")] = p.incorporer(writer) if not isinstance(p, Police) else writer._add_object(p.d)
            noms[p] = f"/Sy{k}"
    return [([N(noms[o[0]]), o[1]], op) if op == b"Tf" else (o, op) for o, op in dessin]
