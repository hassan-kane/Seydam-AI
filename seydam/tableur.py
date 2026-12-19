"""Classeurs Excel (.xlsx) ouverts à côté de la conversation : lecture fidèle pour l'affichage, modification, recalcul.

openpyxl lit et écrit le fichier. Ce qu'il perdrait est remis en place à l'enregistrement : graphiques d'origine, sparklines et mises
en forme conditionnelles récentes (extLst), et valeurs calculées (calcul.py), pour qu'un aperçu ne montre pas des cases vides.
Un classeur qui contient autre chose (formes dessinées, segments, contrôles, macros) s'affiche mais ne se modifie pas : rien n'est perdu.
"""
from __future__ import annotations

import base64
import copy
import datetime as dt
import io
import math
import posixpath
import re
import zipfile
from difflib import SequenceMatcher

import openpyxl
from lxml import etree
from openpyxl.cell.cell import MergedCell
from openpyxl.formatting.formatting import ConditionalFormattingList
from openpyxl.formula.translate import Translator
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.cell import range_boundaries

from . import calcul
from .calcul import Erreur, serie
from .documents import DocumentError

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MAX_CASES, MAX_LIGNES, MAX_COLS = 120_000, 1_048_576, 16_384
DEC, GRP, MOIS, MOISC, JOUR, JOURC = "\ue000", "\ue001", "\ue002", "\ue003", "\ue004", "\ue005"     # remplacés par l'interface selon la langue


# ── Formats de nombre ─────────────────────────────────────────────────────────
_COULEURS = {"black": "000000", "blue": "0000FF", "cyan": "00FFFF", "green": "00B050", "magenta": "FF00FF", "red": "FF0000", "white": "FFFFFF", "yellow": "FFFF00"}


def _sections(f: str) -> list[str]:
    return re.split(r';(?=(?:[^"]*"[^"]*")*[^"]*$)', f)


def est_date(f: str) -> bool:
    return bool(re.search(r"[ymdhs]", re.sub(r'"[^"]*"|\\.|\[(?!h|m|s)[^\]]*\]|_.|\*.|General|Standard', "", f, flags=re.I), re.I))


def _date(v: float, f: str) -> str:
    if v < 0:
        return "#######"
    heure12 = bool(re.search(r"AM/PM|A/P", f, re.I))
    d = calcul.ORIGINE + dt.timedelta(seconds=round(v * 86400, 0 if not re.search(r"s[.,]0", f) else 3))
    js = re.findall(r'"[^"]*"|\\.|\[h+\]|\[m+\]|\[s+\]|\[[^\]]*\]|AM/PM|A/P|_.|\*.|[.,]0+|y+|m+|d+|h+|s+|.', f, flags=re.I)
    lettres = [j.lower().strip("[]") for j in js]
    out = []
    for i, j in enumerate(js):
        k = j.lower()
        if j[0] == '"':
            out.append(j[1:-1])
        elif j[0] == "\\":
            out.append(j[1:])
        elif k in ("[h]", "[hh]"):
            out.append(str(int(v * 24 + 1e-9)))
        elif k in ("[m]", "[mm]"):
            out.append(str(int(v * 1440 + 1e-9)))
        elif k in ("[s]", "[ss]"):
            out.append(str(int(v * 86400 + 1e-9)))
        elif j[0] == "[" or j[0] in "*_":
            out.append(" " if j[0] == "_" else "")
        elif k in ("am/pm", "a/p"):
            out.append(("AM" if d.hour < 12 else "PM")[:1 if k == "a/p" else 2])
        elif k[0] == "y":
            out.append(f"{d.year:04d}" if len(k) > 2 else f"{d.year % 100:02d}")
        elif k[0] == "d":
            out.append(str(d.day) if len(k) == 1 else f"{d.day:02d}" if len(k) == 2 else (JOURC if len(k) == 3 else JOUR) + chr(0xE100 + d.weekday()))
        elif k[0] == "h":
            h = (d.hour % 12 or 12) if heure12 else d.hour
            out.append(f"{h:02d}" if len(k) > 1 else str(h))
        elif k[0] == "s":
            out.append(f"{d.second:02d}" if len(k) > 1 else str(d.second))
        elif k[0] == "m":
            av = next((x for x in reversed(lettres[:i]) if x and x[0] in "ymdhs"), "")
            ap = next((x for x in lettres[i + 1:] if x and x[0] in "ymdhs"), "")
            if av[:1] == "h" or ap[:1] == "s":
                out.append(f"{d.minute:02d}" if len(k) > 1 else str(d.minute))
            else:
                out.append(str(d.month) if len(k) == 1 else f"{d.month:02d}" if len(k) == 2 else (MOISC if len(k) == 3 else MOIS) + chr(0xE100 + d.month))
        elif re.fullmatch(r"[.,]0+", j):
            out.append(DEC + f"{d.microsecond / 1e6:.{len(j) - 1}f}"[2:])
        else:
            out.append(j)
    return "".join(out)


def _general(v: float) -> str:
    if v == int(v) and abs(v) < 1e11:
        return str(int(v))
    if abs(v) >= 1e11 or abs(v) < 1e-9:
        m, e = f"{v:.5e}".split("e")
        return (m.rstrip("0").rstrip(".")).replace(".", DEC) + "E" + e[0] + e[1:].zfill(2)
    n = max(0, 10 - len(str(int(abs(v)))))
    return f"{v:.{n}f}".rstrip("0").rstrip(".").replace(".", DEC)


def _nombre(v: float, f: str) -> str:
    lit: list[str] = []

    def garder(m):
        s = m[0]
        if s[0] == "[":
            s = m[0][2:].split("-")[0].rstrip("]") if s.startswith("[$") else ""
        else:
            s = s[1:-1] if s[0] == '"' else s[1:] if s[0] == "\\" else " " if s[0] == "_" else ""
        lit.append(s)
        return chr(0xF000 + len(lit) - 1)
    g = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]|_.|\*.', garder, f)
    g = re.sub(r"General|Standard", lambda m: garder([f'"{_general(v)}"']), g, flags=re.I)
    m = re.search(r"[#0?][#0?,. \ue006]*(?:[eE][+-][#0?]+)?", g)
    if m:
        motif = m[0].rstrip(" ")
        fin = m.start() + len(motif)
        v *= 100 ** g.count("%")
        while motif.endswith(","):
            motif, v = motif[:-1], v / 1000
        if x := re.search(r"[eE]([+-])([#0?]+)$", motif):
            base = motif[:x.start()]
            n = len(base.partition(".")[2])
            mt, e = f"{v:.{n}e}".split("e")
            corps = mt.replace(".", DEC) + "E" + (e[0] if e[0] == "-" or x[1] == "+" else "") + str(abs(int(e))).zfill(len(x[2]))
        else:
            ent, _, dec = motif.partition(".")
            n = len(re.findall(r"[#0?]", dec))
            s = f"{_demi(abs(v), n):.{n}f}"
            e, _, d = s.partition(".")
            mini = ent.count("0")
            e = e.lstrip("0").rjust(mini, "0") if int(e or 0) == 0 else e.rjust(mini, "0")
            if "," in ent:
                e = re.sub(r"(?<=\d)(?=(\d{3})+$)", GRP, e)
            oblig = len(dec.rstrip("#"))
            while len(d) > oblig and d.endswith("0"):
                d = d[:-1]
            corps = ("-" if v < 0 and float(s) else "") + e + ((DEC + d) if d or "." in motif and oblig else "")
        g = g[:m.start()] + corps + g[fin:]
    return re.sub(r"[\uf000-\uf0ff]", lambda m: lit[ord(m[0]) - 0xF000], g)


def _demi(v: float, n: int) -> float:
    """Arrondi d'Excel : 2,5 → 3 et 1,005 → 1,01 (à la quinzième décimale significative)."""
    p = 10 ** n
    return math.floor(v * p * (1 + 1e-15) + 0.5) / p if v * p < 1e15 else v


def formater(v, f: str | None) -> str:
    """Texte d'une valeur selon son format Excel, avec les séparateurs neutres DEC et GRP."""
    f = f or "General"
    if v is None:
        return ""
    if isinstance(v, Erreur):
        return v.code
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    ss = _sections(f)
    if isinstance(v, str):
        s = ss[3] if len(ss) > 3 else ss[0] if "@" in ss[0] else "@"
        return re.sub(r'"([^"]*)"|\\(.)|\[[^\]]*\]|_.|\*.|(@)', lambda m: v if m[3] else (m[1] or m[2] or ""), s) if s != "@" else v
    s, cond = ss[0], [re.match(r"(?:\[[A-Za-z0-9 ]+\])*\[(<=|>=|<>|=|<|>)(-?[\d.]+)\]", x) for x in ss]
    if any(cond):
        s = next((x for x, c in zip(ss, cond) if c is None or {"<": v < float(c[2]), ">": v > float(c[2]), "<=": v <= float(c[2]), ">=": v >= float(c[2]), "=": v == float(c[2]), "<>": v != float(c[2])}[c[1]]), ss[-1])
    elif len(ss) > 1 and v < 0:
        s, v = ss[1], -v
    elif len(ss) > 2 and v == 0:
        s = ss[2]
    if not s:
        return ""
    if re.fullmatch(r"General|Standard", s, re.I):
        return _general(v)
    return _date(v, s) if est_date(s) else _nombre(v, s)


def couleur_format(v, f: str | None) -> str | None:
    """[Red] et compagnie : couleur imposée par le format du nombre."""
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not f or "[" not in f:
        return None
    ss = _sections(f)
    s = ss[1] if len(ss) > 1 and v < 0 else ss[2] if len(ss) > 2 and v == 0 else ss[0]
    m = re.search(r"\[(" + "|".join(_COULEURS) + r")\]", s, re.I)
    return _COULEURS[m[1].lower()] if m else None


def lisible(s: str) -> str:
    """Pour le modèle et les tests : séparateurs français."""
    M = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
    J = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()
    s = re.sub(f"[{MOIS}{MOISC}](.)", lambda m: M[ord(m[1]) - 0xE101], s)
    return re.sub(f"[{JOUR}{JOURC}](.)", lambda m: J[ord(m[1]) - 0xE100], s).replace(DEC, ",").replace(GRP, " ")


# ── Couleurs du thème ─────────────────────────────────────────────────────────
_OFFICE = ["FFFFFF", "000000", "E7E6E6", "44546A", "4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47", "0563C1", "954F72"]
_SCHEMA = ["lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"]


def theme(wb) -> list[str]:
    x = wb.loaded_theme
    if not x:
        return _OFFICE
    try:
        sc = etree.fromstring(x).find(".//{*}clrScheme")
        out = []
        for n, d in zip(_SCHEMA, _OFFICE):
            e = sc.find("{*}" + n)
            out.append((e[0].get("lastClr") or e[0].get("val") or d).upper() if e is not None and len(e) else d)
        return out
    except (etree.XMLSyntaxError, AttributeError):
        return _OFFICE


def _teinte(h: str, t: float) -> str:
    if not t:
        return h
    import colorsys
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    a, l, s = colorsys.rgb_to_hls(r, g, b)
    l = l * (1 + t) if t < 0 else l * (1 - t) + t
    return "".join(f"{round(max(0, min(1, x)) * 255):02X}" for x in colorsys.hls_to_rgb(a, l, s))


# ── Références dans les formules ──────────────────────────────────────────────
def _refs(f: str, fn) -> str:
    """Réécrit chaque référence d'une formule : fn(feuille ou None, référence) → texte complet, ou None pour ne rien changer."""
    out, i = [], 0
    while i < len(f):
        m = calcul._JETONS.match(f, i)
        if not m:
            out.append(f[i]); i += 1
            continue
        if m.lastgroup == "ref":
            s, _, r = m["ref"].rpartition("!")
            n = fn((s[1:-1].replace("''", "'") if s.startswith("'") else s) or None, r)
            out += [f[i:m.start("ref")], m["ref"] if n is None else n]
        else:
            out.append(m[0])
        i = m.end()
    return "".join(out)


def _citer(n: str) -> str:
    return n if re.fullmatch(r"[^\W\d]\w*", n) and not re.fullmatch(r"[A-Za-z]{1,3}\d+", n) else "'" + n.replace("'", "''") + "'"


def _glisse(a: int, b: int, pos: int, n: int) -> tuple[int, int] | None:
    """Intervalle [a, b] après insertion (n > 0) ou suppression (n < 0) de |n| lignes à partir de pos ; None s'il disparaît."""
    if n > 0:
        return (a + n if a >= pos else a), (b + n if b >= pos else b)
    k = -n
    x = a - k if a >= pos + k else min(a, pos) if a >= pos else a
    y = b - k if b >= pos + k else pos - 1 if b >= pos else b
    return (x, y) if y >= x else None


def _decale_ref(r: str, axe: str, pos: int, n: int) -> str:
    g = r.split(":")
    p = [re.fullmatch(r"(\$?)([A-Za-z]*)(\$?)(\d*)", x) for x in g]
    if axe == "l":
        if not p[0][4]:
            return r
        z = _glisse(int(p[0][4]), int(p[-1][4]), pos, n)
        return "#REF!" if not z or z[1] > MAX_LIGNES else ":".join(f"{m[1]}{m[2]}{m[3]}{v}" for m, v in zip(p, z))
    if not p[0][2]:
        return r
    z = _glisse(column_index_from_string(p[0][2]), column_index_from_string(p[-1][2]), pos, n)
    return "#REF!" if not z or z[1] > MAX_COLS else ":".join(f"{m[1]}{get_column_letter(v)}{m[3]}{m[4]}" for m, v in zip(p, z))


def _decale_zone(r: str, axe: str, pos: int, n: int) -> str | None:
    x = _decale_ref(r, axe, pos, n)
    return None if x == "#REF!" else x


# ── Saisie ────────────────────────────────────────────────────────────────────
_FR = dict(zip("SOMME MOYENNE NB NBVAL NB.VIDE NB.SI NB.SI.ENS SOMME.SI SOMME.SI.ENS MOYENNE.SI MOYENNE.SI.ENS SI SI.CONDITIONS SIERREUR SI.NON.DISP ET OU NON ARRONDI ARRONDI.SUP ARRONDI.INF ENT RECHERCHEV RECHERCHEH RECHERCHEX EQUIV CHOISIR SOMMEPROD PRODUIT AUJOURDHUI MAINTENANT DATE ANNEE ANNÉE MOIS JOUR JOURSEM FIN.MOIS MOIS.DECALER NB.JOURS.OUVRES SERIE.JOUR.OUVRE GAUCHE DROITE STXT NBCAR MAJUSCULE MINUSCULE NOMPROPRE SUPPRESPACE SUBSTITUE CONCATENER JOINDRE.TEXTE TEXTE CNUM CHERCHE TROUVE RACINE PUISSANCE GRANDE.VALEUR PETITE.VALEUR RANG MEDIANE ECARTYPE VPM VC VA TRI VAN ESTVIDE ESTNUM ESTTEXTE ESTERREUR LIGNE COLONNE VRAI FAUX MAX.SI MIN.SI SOUS.TOTAL".split(),
               "SUM AVERAGE COUNT COUNTA COUNTBLANK COUNTIF COUNTIFS SUMIF SUMIFS AVERAGEIF AVERAGEIFS IF IFS IFERROR IFNA AND OR NOT ROUND ROUNDUP ROUNDDOWN INT VLOOKUP HLOOKUP XLOOKUP MATCH CHOOSE SUMPRODUCT PRODUCT TODAY NOW DATE YEAR YEAR MONTH DAY WEEKDAY EOMONTH EDATE NETWORKDAYS WORKDAY LEFT RIGHT MID LEN UPPER LOWER PROPER TRIM SUBSTITUTE CONCATENATE TEXTJOIN TEXT VALUE SEARCH FIND SQRT POWER LARGE SMALL RANK MEDIAN STDEV PMT FV PV IRR NPV ISBLANK ISNUMBER ISTEXT ISERROR ROW COLUMN TRUE FALSE MAXIFS MINIFS SUBTOTAL".split()))
_RECENTES = {"XLOOKUP", "TEXTJOIN", "CONCAT", "IFS", "SWITCH", "MAXIFS", "MINIFS", "IFNA", "UNIQUE", "STDEV.S", "STDEV.P", "VAR.S", "VAR.P", "RANK.EQ", "PERCENTILE.INC", "QUARTILE.INC", "ISOWEEKNUM", "DAYS", "XOR", "CEILING.MATH", "FLOOR.MATH"}


def formule(s: str) -> str:
    """Formule tapée à la française (SOMME, points-virgules, virgule décimale) remise dans la forme du fichier."""
    txts = re.split(r'("(?:[^"]|"")*"|\'(?:[^\']|\'\')*\')', s)
    pv = any(";" in re.sub(r"\{[^}]*\}", "", t) for t in txts[::2])
    for k in range(0, len(txts), 2):
        t = txts[k]
        if pv:
            t = re.sub(r"(?<=\d),(?=\d)", ".", t).replace(";", ",")

        def nom(m):
            u = m[0].upper().replace("'", "")
            u = _FR.get(u, u)
            return ("_xlfn." if u in _RECENTES else "") + u
        txts[k] = re.sub(r"(?<![\w.])[^\W\d][\w.]*(?=\()", lambda m: m[0] if m[0].lower().startswith("_xl") else nom(m), t)
    return re.sub(r"(?i)AUJOURD'HUI\(", "TODAY(", "".join(txts))


def valeur_saisie(v):
    """(valeur, format de nombre ou None) de ce que la personne ou le modèle écrit dans une cellule."""
    if v is None or isinstance(v, (bool, int, float)):
        return v, None
    if not isinstance(v, str):
        raise DocumentError("une cellule contient un texte, un nombre ou une formule")
    s = v.strip()
    if not s:
        return None, None
    if s[0] == "'":
        return s[1:], "@"
    if s[0] == "=" and len(s) > 1:
        return formule(s), None
    t = re.sub(r"[\s\u00a0\u202f]", "", s)
    m = re.fullmatch(r"(-?)(€|\$|£)?(-?\d+|-?\d{1,3}(?:[.,]\d{3})+)([.,]\d+)?(%|€|\$|£)?", t)
    if m and re.fullmatch(r"-?[€$£]?-?(\d{1,3}([\s\u00a0\u202f]\d{3})+|[\d.,]+)([.,]\d+)?\s*[%€$£]?", s):
        ent, dec = m[3], m[4]
        if re.search(r"[.,]", ent) and not dec:            # 1,234 : milliers si plusieurs groupes, sinon décimale
            p = re.split(r"[.,]", ent)
            ent, dec = ("".join(p), None) if len(p) > 2 else (p[0], "." + p[1])
        elif dec and re.search(r"[.,]", ent) and dec[0] in ent:
            return v, None                                  # 1.234.5 : ce n'est pas un nombre
        ent = re.sub(r"[.,]", "", ent)
        if not (re.fullmatch(r"-?0\d+", ent) or len(ent.lstrip("-")) > 15):      # 0612345678 et n° de carte restent du texte
            n = float(ent + "." + dec[1:]) if dec else int(ent)
            n = -n if m[1] else n
            d = ".00" if dec else ""
            if m[5] == "%":
                return round(n / 100, 12), f"0{'.' + '0' * (len(dec) - 1) if dec else ''}%"
            if dev := m[2] or m[5]:
                return n, f'#,##0{d} "€"' if dev == "€" else f'"{dev}"#,##0{d}'
            return n, None
    for r, f in ((r"(\d{4})-(\d\d?)-(\d\d?)", 0), (r"(\d\d?)[/.](\d\d?)[/.](\d{4}|\d\d)", 1)):
        if m := re.fullmatch(r, s):
            a, mo, j = (int(x) for x in (m.groups() if not f else m.groups()[::-1]))
            try:
                return dt.datetime(a + (2000 if a < 100 else 0), mo, j), "dd/mm/yyyy"
            except ValueError:
                return v, None
    if m := re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?", s):
        return dt.time(int(m[1]), int(m[2]), int(m[3] or 0)), "hh:mm" + (":ss" if m[3] else "")
    if s.upper() in ("TRUE", "FALSE", "VRAI", "FAUX"):
        return s.upper() in ("TRUE", "VRAI"), None
    return v, None


FORMATS_NOM = {"general": "General", "integer": "#,##0", "number": "#,##0.00", "percent": "0.0%", "currency": '#,##0.00 "€"', "euro": '#,##0.00 "€"', "dollar": '"$"#,##0.00',
               "date": "dd/mm/yyyy", "datetime": "dd/mm/yyyy hh:mm", "time": "hh:mm", "text": "@", "scientific": "0.00E+00", "thousands": "#,##0"}


def _hexa(c) -> str | None:
    s = str(c).strip().lstrip("#").upper()
    if s in ("NONE", "TRANSPARENT", ""):
        return None
    noms = {"RED": "FF0000", "GREEN": "00B050", "BLUE": "0070C0", "YELLOW": "FFFF00", "ORANGE": "FFC000", "WHITE": "FFFFFF", "BLACK": "000000", "GRAY": "808080", "GREY": "808080", "PURPLE": "7030A0"}
    s = noms.get(s, "".join(x * 2 for x in s) if len(s) == 3 else s)
    if not re.fullmatch(r"[0-9A-F]{6}", s):
        raise DocumentError(f"couleur inconnue : {c}")
    return s


# ── Classeur ──────────────────────────────────────────────────────────────────
class Xlsx:
    ext = ".xlsx"

    def __init__(self, data: bytes):
        try:
            self.z = zipfile.ZipFile(io.BytesIO(data))
            self.wb = openpyxl.load_workbook(io.BytesIO(data), rich_text=True)
            vb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        except Exception as e:                              # openpyxl lève des erreurs très diverses sur un fichier abîmé
            raise DocumentError("Ce fichier Excel est illisible ou protégé par un mot de passe.") from e
        if not self.wb.worksheets:
            raise DocumentError("Ce classeur n'a aucune feuille de calcul.")
        self.avant = {(ws.title, r, c): x.value for ws in vb.worksheets for (r, c), x in ws._cells.items() if x.value is not None}
        self.neuf = not any(c.data_type == "f" and (ws.title, *k) in self.avant for ws in self.wb.worksheets for k, c in ws._cells.items())
        self._zip()
        self._calc = None
        self.theme = theme(self.wb)

    @classmethod
    def nouveau(cls, feuilles: list[dict] | None = None, charte: dict | None = None) -> bytes:
        from .office import _xlsx_build
        return cls(_xlsx_build({"sheets": feuilles or [{"name": "Feuille1"}]}, charte)).octets()

    # Contenu que openpyxl ne garde pas : relevé dans le fichier d'origine
    def _rels(self, p: str) -> dict[str, tuple[str, str]]:
        d, n = posixpath.split(p)
        try:
            x = etree.fromstring(self.z.read(f"{d}/_rels/{n}.rels"))
        except KeyError:
            return {}
        return {r.get("Id"): (r.get("Type", "").rsplit("/", 1)[-1], posixpath.normpath(posixpath.join(d, r.get("Target"))) if not r.get("Target", "").startswith("/") else r.get("Target")[1:]) for r in x if r.get("TargetMode") != "External"}

    def _zip(self) -> None:
        self.fige: list[str] = []
        self.ext_lst: dict = {}
        rw = self._rels("xl/workbook.xml")
        wx = etree.fromstring(self.z.read("xl/workbook.xml"))
        chemins = {s.get("name"): rw.get(s.get(R + "id"), ("", ""))[1] for s in wx.iter(f"{{{NS}}}sheet")}
        noms = self.z.namelist()
        fige = set()
        if any(n.startswith("xl/vbaProject") for n in noms):
            fige.add("macros")
        if any(re.match(r"xl/(ctrlProps|activeX|slicers|timelines)/", n) for n in noms):
            fige.add("controles")
        for ws in self.wb.worksheets:
            p = chemins.get(ws.title)
            if not p or p not in noms:
                continue
            if m := re.search(rb"<extLst>.*</extLst>\s*(?=</worksheet>)", self.z.read(p), re.S):
                # les préfixes utilisés dans ce morceau sont déclarés sur <worksheet> : on les relit avec l'arbre
                e = etree.fromstring(self.z.read(p)).find(f"{{{NS}}}extLst")
                if e is not None and m:
                    self.ext_lst[ws.title] = e
            origs = []
            for t, d in self._rels(p).values():
                if t != "drawing" or d not in noms:
                    continue
                x = etree.fromstring(self.z.read(d))
                if any(x.iter("{*}sp", "{*}cxnSp", "{*}grpSp")):
                    fige.add("formes")
                rd = self._rels(d)
                if any("chartex" in (k[0] + k[1]).lower() for k in rd.values()):
                    fige.add("graphiques")
                for g in x.iter(C + "chart"):
                    origs.append(rd.get(g.get(R + "id"), ("", ""))[1])
            if len(origs) == len(ws._charts):
                for ch, o in zip(ws._charts, origs):
                    if o in noms:
                        ch._seydam = self._graphe_origine(o)
            elif origs:
                fige.add("graphiques")
        self.fige = sorted(fige)

    def _graphe_origine(self, p: str):
        x = etree.fromstring(self.z.read(p))
        if any(k.endswith("}embed") for e in x.iter() if isinstance(e.tag, str) for k in e.attrib):
            return None
        for t in ("externalData", "userShapes"):
            for e in x.findall(C + t):
                x.remove(e)
        return x

    @property
    def calc(self) -> calcul.Classeur:
        if self._calc is None:
            self._calc = calcul.Classeur(self.wb, self.avant)
        return self._calc

    def alertes(self) -> list[str]:
        return self.fige

    def octets(self) -> bytes:
        wb = self.wb
        if wb.calculation:
            wb.calculation.fullCalcOnLoad = True
        graphes = [getattr(ch, "_seydam", None) for ws in wb.worksheets for ch in ws._charts]
        calc = self.calc
        vals = {i: {f"{get_column_letter(c)}{r}": calc.valeur(ws.title, r, c) for (r, c), x in ws._cells.items() if x.data_type == "f"} for i, ws in enumerate(wb.worksheets, 1)}
        titres = [ws.title for ws in wb.worksheets]
        buf = io.BytesIO()
        wb.save(buf)
        src, out = zipfile.ZipFile(buf), io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for it in src.infolist():
                d = src.read(it)
                if m := re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", it.filename):
                    i = int(m[1])
                    if vals.get(i) or titres[i - 1] in self.ext_lst:
                        d = self._completer(d, vals.get(i) or {}, self.ext_lst.get(titres[i - 1]))
                elif (m := re.fullmatch(r"xl/charts/chart(\d+)\.xml", it.filename)) and int(m[1]) <= len(graphes) and graphes[int(m[1]) - 1] is not None:
                    d = etree.tostring(graphes[int(m[1]) - 1], xml_declaration=True, encoding="UTF-8", standalone=True)
                z.writestr(it.filename, d)
        return out.getvalue()

    @staticmethod
    def _completer(d: bytes, vals: dict, ext) -> bytes:
        x = etree.fromstring(d)
        q = f"{{{NS}}}"
        if vals:
            for c in x.iter(q + "c"):
                f = c.find(q + "f")
                v = vals.get(c.get("r")) if f is not None else None
                if f is None or v is None:
                    continue
                for e in c.findall(q + "v"):
                    c.remove(e)
                t = "e" if isinstance(v, Erreur) else "b" if isinstance(v, bool) else "str" if isinstance(v, str) else None
                c.attrib.pop("t", None)
                if t:
                    c.set("t", t)
                etree.SubElement(c, q + "v").text = v.code if t == "e" else str(int(v)) if t == "b" else v if t else repr(v)
        if ext is not None:
            for e in x.findall(q + "extLst"):
                x.remove(e)
            x.append(copy.deepcopy(ext))
        return etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)

    # ── Affichage ──
    def blocs(self) -> list[dict]:
        return []

    def couleur(self, c, defaut=None) -> str | None:
        if c is None:
            return defaut
        if c.type == "rgb" and isinstance(c.rgb, str):
            return _teinte(c.rgb[-6:], c.tint or 0)
        if c.type == "theme" and c.theme < len(self.theme):
            return _teinte(self.theme[c.theme], c.tint or 0)
        if c.type == "indexed" and c.indexed < 64:
            return openpyxl.styles.colors.COLOR_INDEX[c.indexed][-6:]
        return defaut

    def _style(self, cel) -> dict:
        f, r, a, b = cel.font, cel.fill, cel.alignment, cel.border
        o: dict = {"pol": f.name or "Calibri", "t": f.sz or 11}
        for k, v in (("g", f.b), ("i", f.i), ("s", f.u not in (None, "none")), ("b", f.strike)):
            if v:
                o[k] = 1
        if (c := self.couleur(f.color)) and c != "000000":
            o["c"] = c
        if r.fill_type == "solid":
            o["f"] = self.couleur(r.fgColor, "FFFFFF")
        elif getattr(r, "stop", None):
            o["f"] = self.couleur(r.stop[0].color, None)
        elif r.fill_type:
            o["f"] = self.couleur(r.bgColor, None)
        for k, v, d in (("h", a.horizontal, "general"), ("v", a.vertical, "bottom"), ("r", a.wrap_text, None), ("n", a.indent, 0), ("a", a.textRotation, 0)):
            if v and v != d:
                o[k] = v if not isinstance(v, bool) else 1
        bd = {k: [s.style, self.couleur(s.color, "000000")] for k, s in (("h", b.top), ("d", b.right), ("b", b.bottom), ("g", b.left)) if s is not None and s.style}
        if bd:
            o["bd"] = bd
        return o

    def feuilles(self) -> list[dict]:
        return [self._feuille(ws) for ws in self.wb.worksheets if ws.sheet_state == "visible"]

    def _feuille(self, ws) -> dict:
        calc, styles, cle, reste = self.calc, [], {}, MAX_CASES
        case, auto = [], {}
        cond = self._cond(ws)
        tables = self._tables(ws)
        unies = {(m.min_row, m.min_col) for m in ws.merged_cells.ranges}
        dims = self._largeurs(ws)
        for (r, c), x in sorted(ws._cells.items()):
            v = calc.valeur(ws.title, r, c)
            sur = {**tables.get((r, c), {}), **cond.get((r, c), {})}
            if v is None and not x.has_style and not sur:
                continue
            reste -= 1
            if reste < 0:
                break
            nf = x.number_format
            coul = couleur_format(v, nf)
            k = (tuple(x._style), tuple(sorted((a, str(b)) for a, b in sur.items())), coul)
            if k not in cle:
                s = self._style(x)
                for a, b in sur.items():
                    if a in ("barre",) or a == "f" and "f" in s and (r, c) not in cond:
                        continue
                    s[a] = b
                if coul:
                    s["c"] = coul
                cle[k] = len(styles)
                styles.append(s)
            s = styles[cle[k]]
            t = formater(v, nf)
            e = [r, c, cle[k], t]
            g = "e" if isinstance(v, Erreur) else "b" if isinstance(v, bool) else "t" if isinstance(v, str) else "" if v is None else "n"
            plus = {}
            if x.data_type == "f":
                plus["f"] = x.value if isinstance(x.value, str) else "=" + str(getattr(x.value, "text", "") or "").lstrip("=")
                if (ws.title, r, c) in calc.inconnues:
                    plus["x"] = 1
            elif g == "n":
                plus["s"] = self._saisie(x)
            if g == "n":
                plus["v"] = v
            if "barre" in sur:
                plus["d"] = sur["barre"]
            if x.hyperlink and (x.hyperlink.target or "").startswith(("http://", "https://", "mailto:")):
                plus["l"] = x.hyperlink.target
            if x.comment:
                plus["n"] = x.comment.text[:2000]
            e += [g] + ([plus] if plus else [])
            case.append(e)
            if r not in auto or isinstance(v, str) or s["t"] > 11:         # hauteur automatique : taille du texte, retours à la ligne
                n = 1
                if isinstance(v, str) and (r, c) not in unies:
                    n = v.count("\n") + 1 if s.get("r") or "\n" in v else 1
                    if s.get("r"):
                        l = max(1, (dims.get(c, 64) - 6) / (s["t"] * 0.68))
                        n = sum(max(1, math.ceil(len(p) / l)) for p in v.split("\n"))
                auto[r] = max(auto.get(r, 0), round(n * s["t"] * 1.36 + 3))
        sf = ws.sheet_format
        hd = round((sf.defaultRowHeight or 15) * 4 / 3)
        haut = {}
        for r in set(auto) | set(ws.row_dimensions):
            d = ws.row_dimensions[r] if r in ws.row_dimensions else None
            h = 0 if d is not None and d.hidden else round(d.ht * 4 / 3) if d is not None and d.ht else max(hd, auto.get(r, 0))
            if h != hd:
                haut[r] = h
        mr = max((e[0] for e in case), default=0)
        mc = max((e[1] for e in case), default=0)
        fz = ws.freeze_panes
        g = None
        if fz:
            m = re.fullmatch(r"([A-Z]+)(\d+)", fz)
            g = [int(m[2]) - 1, column_index_from_string(m[1]) - 1]
        out = {"nom": ws.title, "cases": case, "styles": styles, "l": dims, "ld": self._defaut(ws), "h": haut, "hd": hd, "unies": [[m.min_row, m.min_col, m.max_row, m.max_col] for m in ws.merged_cells.ranges],
               "fige": g, "grille": ws.sheet_view.showGridLines is not False, "max": [mr, mc], "coupe": reste < 0, "graphes": [x for x in (self._graphe(ws, ch, i) for i, ch in enumerate(ws._charts)) if x],
               "images": [x for x in (self._image(i) for i in ws._images) if x]}
        if ws.sheet_properties.tabColor is not None:
            out["onglet"] = self.couleur(ws.sheet_properties.tabColor)
        if ws.sheet_view.rightToLeft:
            out["rtl"] = 1
        if ws.auto_filter.ref:
            out["filtre"] = list(_bornes(ws.auto_filter.ref))
        return out

    @staticmethod
    def _saisie(x) -> str:
        """Ce qu'on retape pour obtenir la même valeur : 0,05 au format % se montre 5 %."""
        v = x.value
        if isinstance(v, dt.datetime):
            return v.strftime("%d/%m/%Y") + (v.strftime(" %H:%M") if v.hour or v.minute else "")
        if isinstance(v, (dt.date, dt.time)):
            return v.strftime("%d/%m/%Y") if isinstance(v, dt.date) else v.strftime("%H:%M")
        if isinstance(v, dt.timedelta):
            v = serie(v)
        if "%" in (x.number_format or ""):
            return f"{round(v * 100, 10):.15g}".replace(".", DEC) + " %"
        return f"{v:.15g}".replace(".", DEC)

    @staticmethod
    def _defaut(ws) -> int:
        w = ws.sheet_format.defaultColWidth
        return round(w * 7 + (0 if w and w > 9 else 5)) if w else 64

    def _largeurs(self, ws) -> dict[int, int]:
        out = {}
        for k, d in ws.column_dimensions.items():
            a = d.min or column_index_from_string(k)
            b = min(d.max or a, max(a, ws.max_column + 30))
            if d.hidden:
                w = 0
            elif d.width and d.customWidth or d.width != 13:
                w = max(0, math.trunc(d.width * 7 + 0.5))
            else:
                continue
            for c in range(a, b + 1):
                out[c] = w
        return out

    def _tables(self, ws) -> dict:
        """Couleurs des tableaux Excel (style nommé) : en-tête et lignes alternées."""
        out = {}
        for t in ws.tables.values():
            st = t.tableStyleInfo
            m = re.fullmatch(r"TableStyle(Light|Medium|Dark)(\d+)", st.name) if st and st.name else None
            if not m:
                continue
            n, k = int(m[2]), (int(m[2]) - 1) % 7
            ac = self.theme[3 + k] if k else self.theme[1]
            if k == 0:
                ac = self.theme[1]
            clair, bande = m[1] == "Light", _teinte(ac, 0.8) if k else "D9D9D9"
            r1, c1, r2, c2 = _bornes(t.ref)
            tete = r1 + (1 if t.headerRowCount != 0 else 0)
            for r in range(r1, min(r2, r1 + 20000) + 1):
                for c in range(c1, c2 + 1):
                    if r < tete:
                        s = {"g": 1, "c": ac} if clair and n < 8 else {"g": 1, "c": "FFFFFF", "f": ac}
                    elif t.totalsRowCount and r == r2:
                        s = {"g": 1}
                    else:
                        s = {"f": bande} if st.showRowStripes and (r - tete) % 2 == 0 else {}
                    if s:
                        out[(r, c)] = s
        return out

    def _cond(self, ws) -> dict:
        """Mises en forme conditionnelles, évaluées : {(ligne, colonne): style en plus}."""
        out: dict = {}
        regles = sorted(((x.priority or 0, cf, x) for cf, rs in ws.conditional_formatting._cf_rules.items() for x in rs), key=lambda t: -t[0])
        for _, cf, x in regles:
            for zone in str(cf.sqref).split():
                r1, c1, r2, c2 = _bornes(zone)
                r2, c2 = min(r2, ws.max_row), min(c2, ws.max_column)
                if (r2 - r1 + 1) * (c2 - c1 + 1) > 50_000:
                    continue
                cases = [(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
                val = {k: self.calc.valeur(ws.title, *k) for k in cases}
                nb = [v for v in val.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
                try:
                    for k, s in self._regle(ws, x, zone, cases, val, nb):
                        out[k] = {**out.get(k, {}), **s}
                except (calcul.Inconnue, Erreur, TypeError, ValueError, AttributeError, IndexError, KeyError):
                    continue
        return out

    def _regle(self, ws, x, zone, cases, val, nb):
        if x.type in ("colorScale", "dataBar"):
            if not nb:
                return
            y = x.colorScale or x.dataBar
            tri = sorted(nb)

            def borne(o, defaut):
                if o.type in ("min", "max"):
                    return tri[0] if o.type == "min" else tri[-1]
                n = calcul.num(self._eval(ws, "=" + str(o.val), cases[0])) if o.val is not None else defaut
                return n if o.type in ("num", "formula") else tri[0] + (tri[-1] - tri[0]) * n / 100 if o.type == "percent" else calcul._centile(nb, n / 100)
            b = [borne(o, 0) for o in y.cfvo]
            for k, v in val.items():
                if not isinstance(v, (int, float)) or isinstance(v, bool):
                    continue
                if x.type == "dataBar":
                    lo = min(0, b[0]) if y.cfvo[0].type == "min" else b[0]
                    yield k, {"barre": [round(max(0, min(1, (v - lo) / ((b[1] - lo) or 1))), 3), self.couleur(y.color, "638EC6")]}
                    continue
                i = next((i for i in range(len(b) - 1) if v <= b[i + 1]), len(b) - 2)
                p = max(0, min(1, (v - b[i]) / ((b[i + 1] - b[i]) or 1)))
                ca, cb = (self.couleur(y.color[j], "FFFFFF") for j in (i, i + 1))
                yield k, {"f": "".join(f"{round(int(ca[j:j + 2], 16) * (1 - p) + int(cb[j:j + 2], 16) * p):02X}" for j in (0, 2, 4))}
            return
        d = x.dxf
        if d is None:
            return
        s: dict = {}
        if d.font:
            s.update({k: 1 for k, v in (("g", d.font.b), ("i", d.font.i), ("b", d.font.strike)) if v})
            if c := self.couleur(d.font.color):
                s["c"] = c
        if d.fill and (c := self.couleur(d.fill.bgColor if d.fill.bgColor is not None and d.fill.bgColor.rgb != "00000000" else d.fill.fgColor)):
            s["f"] = c
        if not s:
            return
        tri = sorted(nb, reverse=not x.bottom)
        seuil = tri[max(0, min(len(tri), (max(1, len(tri) * (x.rank or 10) // 100) if x.percent else x.rank or 10)) - 1)] if x.type == "top10" and tri else None
        moy = sum(nb) / len(nb) if nb else 0
        ens = [calcul._rang(v) for v in val.values() if v is not None and not isinstance(v, Erreur)] if x.type in ("duplicateValues", "uniqueValues") else []
        for k, v in val.items():
            n = v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
            if x.type == "cellIs":
                a = [self._eval(ws, "=" + f, k, zone) for f in x.formula]
                o = {"equal": "=", "notEqual": "<>", "greaterThan": ">", "lessThan": "<", "greaterThanOrEqual": ">=", "lessThanOrEqual": "<="}.get(x.operator)
                if v is None or isinstance(v, Erreur):
                    continue
                ok = calcul._comparer(o, v, a[0]) if o else (calcul._comparer(">=", v, a[0]) and calcul._comparer("<=", v, a[1])) == (x.operator == "between")
            elif x.type in ("expression", "containsText", "notContainsText", "beginsWith", "endsWith", "containsBlanks", "notContainsBlanks", "containsErrors", "notContainsErrors"):
                try:
                    ok = calcul.vrai(self._eval(ws, "=" + x.formula[0], k, zone))
                except Erreur:
                    ok = False
            elif x.type == "top10":
                ok = n is not None and (n <= seuil if x.bottom else n >= seuil)
            elif x.type == "aboveAverage":
                ok = n is not None and (n > moy if x.aboveAverage is not False else n < moy)
            elif ens:
                ok = v is not None and not isinstance(v, Erreur) and (ens.count(calcul._rang(v)) > 1) == (x.type == "duplicateValues")
            else:
                return
            if ok:
                yield k, s

    def _eval(self, ws, f: str, k, zone: str | None = None):
        if zone:
            r1, c1, *_ = _bornes(zone)
            if (r1, c1) != k:
                f = Translator(f, f"{get_column_letter(c1)}{r1}").translate_formula(f"{get_column_letter(k[1])}{k[0]}")
        return calcul.un(calcul._Lecteur(self.calc, ws.title, f[1:], k).tout()())

    def _ancre(self, a) -> dict | None:
        d = getattr(a, "_from", None)
        if d is None:
            return None
        o = {"de": [d.row + 1, d.col + 1, round((d.rowOff or 0) / 9525), round((d.colOff or 0) / 9525)]}
        if getattr(a, "to", None) is not None:
            o["a"] = [a.to.row + 1, a.to.col + 1, round((a.to.rowOff or 0) / 9525), round((a.to.colOff or 0) / 9525)]
        elif a.ext is not None:
            o["taille"] = [round(a.ext.width / 9525), round(a.ext.height / 9525)]
        return o

    def _image(self, i) -> dict | None:
        try:
            d, o = i._data(), self._ancre(i.anchor)
        except (ValueError, OSError, AttributeError, KeyError):
            return None
        if not o or len(d) > 1_500_000:
            return o and {**o, "vide": 1}
        return {**o, "src": f"data:image/{(i.format or 'png').lower()};base64,{base64.b64encode(d).decode()}"}

    def _plage(self, ws, f: str | None) -> list:
        if not f:
            return []
        try:
            p = calcul._Lecteur(self.calc, ws.title, f.strip("()"), (1, 1)).tout()()
            return [x for l in p.lignes() for x in l] if isinstance(p, calcul.Plage) else []
        except (Erreur, calcul.Inconnue):
            return []

    def _format_plage(self, ws, f: str | None) -> str:
        m = re.match(r"(?:(.+)!)?\$?([A-Z]+)\$?(\d+)", f or "")
        s = self.wb[m[1].strip("'").replace("''", "'")] if m and m[1] and m[1].strip("'").replace("''", "'") in self.wb.sheetnames else ws
        return s[f"{m[2]}{m[3]}"].number_format if m else "General"

    def _graphe(self, ws, ch, i: int) -> dict | None:
        o = {}
        try:
            o = self._ancre(ch.anchor) if not isinstance(ch.anchor, str) else None
            if not o:
                m = re.fullmatch(r"([A-Z]+)(\d+)", str(ch.anchor))
                o = {"de": [int(m[2]), column_index_from_string(m[1]), 0, 0], "taille": [round(ch.width * 96 / 2.54), round(ch.height * 96 / 2.54)]}
            o.update(n=i + 1, titre=_texte_riche(ch.title), series=[], legende=ch.legend.position if ch.legend is not None else None)
            for g in getattr(ch, "_charts", None) or [ch]:
                t = type(g).__name__.removesuffix("Chart").removesuffix("3D").lower()
                t = {"bar": "column" if getattr(g, "type", "col") == "col" else "bar"}.get(t, t)
                for s in g.series:
                    val, cat = getattr(s, "yVal", None) or s.val, getattr(s, "xVal", None) or s.cat
                    rf = lambda y: next((r.f for k in ("numRef", "strRef", "multiLvlStrRef") if (r := getattr(y, k, None)) is not None), None) if y is not None else None
                    nf, nc = self._format_plage(ws, rf(val)), self._format_plage(ws, rf(cat))
                    y = [v if isinstance(v, (int, float)) and not isinstance(v, bool) else None for v in self._plage(ws, rf(val))]
                    x = [v if t == "scatter" else formater(v, nc) for v in self._plage(ws, rf(cat))]
                    nom = next((formater(v, None) for v in self._plage(ws, s.tx.strRef.f)), "") if s.tx is not None and s.tx.strRef is not None else (s.tx.v if s.tx is not None else "") or ""
                    gp = s.graphicalProperties
                    sf = (gp.ln.solidFill if t in ("line", "scatter") and gp.ln is not None else gp.solidFill) if gp is not None else None
                    coul = getattr(getattr(sf, "srgbClr", None), "val", None) or (self.theme[_SCHEMA.index(sf.schemeClr.val)] if sf is not None and getattr(sf, "schemeClr", None) is not None and sf.schemeClr.val in _SCHEMA else None)
                    o["series"].append({"t": t, "nom": nom, "x": x[:2000], "y": y[:2000], "e": [formater(v, nf) for v in y[:2000]], "c": coul,
                                        **({"cp": {str(p.idx): p.graphicalProperties.solidFill.srgbClr.val for p in s.dPt if p.graphicalProperties is not None and getattr(p.graphicalProperties.solidFill, "srgbClr", None) is not None}} if s.dPt else {}),
                                        **({"pile": g.grouping} if getattr(g, "grouping", None) in ("stacked", "percentStacked") else {})})
            o["nf"] = self._format_plage(ws, None if not o["series"] else rf(val))
            o["theme"] = self.theme[4:10]
            return o
        except (AttributeError, TypeError, ValueError, KeyError):
            return {**o, "n": i + 1, "series": []} if o.get("de") else None

    # ── Modifications ──
    def _ws(self, o: dict):
        n = o.get("sheet")
        if n is None or n == "":
            return next((ws for ws in self.wb.worksheets if ws.sheet_state == "visible"), self.wb.worksheets[0]) if len(self.wb.worksheets) == 1 or o.get("_defaut") is None else self.wb[o["_defaut"]]
        if isinstance(n, int) and 1 <= n <= len(self.wb.worksheets):
            return self.wb.worksheets[n - 1]
        for ws in self.wb.worksheets:
            if ws.title.casefold() == str(n).strip().casefold():
                return ws
        raise DocumentError(f"la feuille « {n} » n'existe pas (feuilles : {', '.join(self.wb.sheetnames)})")

    def _zone(self, o: dict, cle: str = "range") -> tuple:
        """(feuille, l1, c1, l2, c2) d'une opération ; « Feuille!A1:B3 » est accepté."""
        z = str(o.get(cle) or o.get("range") or o.get("cell") or "").replace("$", "").strip()
        if "!" in z:
            s, z = z.rsplit("!", 1)
            o = {**o, "sheet": s.strip("'")}
        ws = self._ws(o)
        if not z:
            raise DocumentError("donne la plage de cellules (range), par exemple A1:C10")
        try:
            r1, c1, r2, c2 = _bornes(z)
        except (ValueError, TypeError) as e:
            raise DocumentError(f"plage « {z} » incomprise : écris par exemple B2 ou A1:C10") from e
        if r1 > MAX_LIGNES or c2 > MAX_COLS:
            raise DocumentError(f"plage « {z} » hors de la feuille")
        return ws, r1, c1, min(r2, max(ws.max_row, r1)) if re.fullmatch(r"[A-Za-z]+(:[A-Za-z]+)?", z) else r2, min(c2, max(ws.max_column, c1)) if re.fullmatch(r"\d+(:\d+)?", z) else c2

    def appliquer(self, ops: list[dict]) -> int:
        if self.fige:
            raise DocumentError("Ce classeur contient des éléments que Seydam ne saurait pas garder : il s'affiche, mais se modifie dans Excel.")
        n, defaut = 0, None
        for o in ops:
            f = getattr(self, "_op_" + str(o.get("op") or ""), None)
            if not f:
                raise DocumentError(f"opération inconnue : {o.get('op')}")
            defaut = o.get("sheet") or defaut                # la feuille citée une fois vaut pour les opérations suivantes
            n += f({**o, "_defaut": self._ws({"sheet": defaut}).title} if defaut and not o.get("sheet") and o["op"] not in ("add_sheet",) else o)
            self._calc = None
        if sum(len(ws._cells) for ws in self.wb.worksheets) > 400_000:
            raise DocumentError("classeur trop volumineux pour être modifié ici")
        return n

    def _ecrire(self, ws, r: int, c: int, v, nf: bool = True) -> None:
        x = ws.cell(r, c)
        if isinstance(x, MergedCell):
            m = next(m for m in ws.merged_cells.ranges if x.coordinate in m)
            x = ws.cell(m.min_row, m.min_col)
        v, f = valeur_saisie(v)
        ancien = x.number_format
        x.value = v
        if isinstance(v, str) and v.startswith("=") and f == "@":
            x.data_type = "s"
        garde = ancien not in (None, "General")
        x.number_format = f if f and (not garde or (est_date(ancien) != est_date(f)) and f != "@") and nf else ancien if garde else f or ("General" if not isinstance(v, (dt.date, dt.time)) else x.number_format)
        for t in ws.tables.values():                        # l'en-tête d'un tableau Excel doit rester identique à sa colonne
            r1, c1, r2, c2 = _bornes(t.ref)
            if t.headerRowCount != 0 and r == r1 and c1 <= c <= c2:
                x.value = t.tableColumns[c - c1].name = str(v if v is not None else f"Colonne{c - c1 + 1}")
            elif r == r2 + 1 and c1 <= c <= c2 and v is not None and not t.totalsRowCount:
                t.ref = f"{get_column_letter(c1)}{r1}:{get_column_letter(c2)}{r}"
                if t.autoFilter is not None:
                    t.autoFilter.ref = t.ref

    def _op_set(self, o: dict) -> int:
        ws, r1, c1, r2, c2 = self._zone(o, "cell")
        v = o.get("values", o.get("rows"))
        if v is None:
            if "value" not in o and "text" not in o:
                raise DocumentError("dis quoi écrire : value, ou values (liste de lignes)")
            v = o.get("value", o.get("text"))
            if (r2 - r1 + 1) * (c2 - c1 + 1) > 100_000:
                raise DocumentError("plage trop grande")
            f = formule(v.strip()) if isinstance(v, str) and v.strip().startswith("=") else None
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 1):                 # une formule posée sur une plage s'adapte à chaque ligne, comme en la tirant
                    self._ecrire(ws, r, c, Translator(f, f"{get_column_letter(c1)}{r1}").translate_formula(f"{get_column_letter(c)}{r}") if f else v)
            return (r2 - r1 + 1) * (c2 - c1 + 1)
        if not isinstance(v, list):
            raise DocumentError("values est une liste de lignes")
        v = [l if isinstance(l, list) else [l] for l in v]
        if r1 == r2 and c2 > c1 and len(v) == c2 - c1 + 1 and all(len(l) == 1 for l in v):
            v = [[l[0] for l in v]]                         # une ligne donnée comme une liste simple
        for i, l in enumerate(v):
            for j, x in enumerate(l):
                self._ecrire(ws, r1 + i, c1 + j, x)
        return sum(len(l) for l in v)

    def _op_append(self, o: dict) -> int:
        """Lignes ajoutées sous les données, avec la mise en forme et les formules de la dernière ligne."""
        ws, v = self._ws(o), [l if isinstance(l, list) else [l] for l in o.get("values") or o.get("rows") or []]
        if not v:
            raise DocumentError("donne les lignes à ajouter (values)")
        pleines = sorted({r for (r, _), x in ws._cells.items() if x.value is not None})
        der = pleines[-1] if pleines else 0
        c1 = min((c for (r, c), x in ws._cells.items() if r == der and x.value is not None), default=1)
        for i, l in enumerate(v):
            r = der + 1 + i
            for j, x in enumerate(l):
                self._ecrire(ws, r, c1 + j, x)
            if der > 1:
                for (a, c) in [k for k in ws._cells if k[0] == der]:
                    s, d = ws.cell(der, c), ws.cell(r, c)
                    if s.has_style and not isinstance(d, MergedCell):
                        d._style = copy.copy(s._style)
                    if s.data_type == "f" and d.value is None and isinstance(s.value, str):
                        d.value = Translator(s.value, s.coordinate).translate_formula(d.coordinate)
        return len(v)

    def _op_copy(self, o: dict) -> int:
        """Copie (ou déplace, cut) une plage : valeurs, formules adaptées et mise en forme. La cible plus grande est remplie par répétition."""
        src, r1, c1, r2, c2 = self._zone(o, "from")
        ws, a1, b1, a2, b2 = self._zone({k: v for k, v in o.items() if k != "from"}, "to")
        h, l = r2 - r1 + 1, c2 - c1 + 1
        H, L = (a2 - a1 + 1, b2 - b1 + 1) if (a2 - a1 + 1) % h == 0 and (b2 - b1 + 1) % l == 0 else (h, l)
        if H * L > 100_000:
            raise DocumentError("plage trop grande")
        pris = {}
        for r in range(h):
            for c in range(l):
                x = src._cells.get((r1 + r, c1 + c))
                if x is not None and not isinstance(x, MergedCell):
                    pris[(r, c)] = (x.value, copy.copy(x._style), x.coordinate, x.data_type)
        if o.get("cut"):
            for r in range(h):
                for c in range(l):
                    x = src._cells.get((r1 + r, c1 + c))
                    if x is not None and not isinstance(x, MergedCell):
                        x.value = None
                        x.style = "Normal"
        for r in range(H):
            for c in range(L):
                v, s, org, t = pris.get((r % h, c % l), (None, None, "", "n"))
                y = ws.cell(a1 + r, b1 + c)
                if isinstance(y, MergedCell):
                    continue
                y.value = Translator(v, org).translate_formula(y.coordinate) if t == "f" and isinstance(v, str) and not o.get("cut") else v
                if s is not None:
                    y._style = copy.copy(s)
        return H * L

    def _op_fill(self, o: dict) -> int:
        """Poignée de recopie : prolonge une plage vers le bas ou la droite (suites de nombres et de dates, formules, textes)."""
        ws, r1, c1, r2, c2 = self._zone(o)
        _, a1, b1, a2, b2 = self._zone({**o, "range": None}, "to")
        bas = a2 > r2
        n = (a2 - r2) if bas else (b2 - c2)
        if n < 1 or (a1, b1) != (r1, c1) or n * max(r2 - r1 + 1, c2 - c1 + 1) > 100_000:
            raise DocumentError("plage trop grande" if n >= 1 else "donne une plage plus grande (to)")
        for k in range(c1, c2 + 1) if bas else range(r1, r2 + 1):
            src = [ws.cell(r, k) for r in range(r1, r2 + 1)] if bas else [ws.cell(k, c) for c in range(c1, c2 + 1)]
            nb = [x.value for x in src if isinstance(x.value, (int, float)) and not isinstance(x.value, bool)]
            dates = [x.value for x in src if isinstance(x.value, (dt.date, dt.datetime))]
            pas = None
            if len(nb) == len(src) > 1 and all(abs(nb[i + 1] - nb[i] - nb[1] + nb[0]) < 1e-9 for i in range(len(nb) - 1)):
                pas = nb[1] - nb[0]
            elif len(dates) == len(src):
                pas = dates[1] - dates[0] if len(dates) > 1 else dt.timedelta(1)
            for i in range(1, n + 1):
                s = src[(i - 1) % len(src)]
                y = ws.cell(r2 + i, k) if bas else ws.cell(k, c2 + i)
                if isinstance(y, MergedCell) or isinstance(s, MergedCell):
                    continue
                m = re.fullmatch(r"(.*?)(\d+)", s.value) if isinstance(s.value, str) and s.data_type != "f" and len(src) == 1 else None
                y.value = (src[-1].value + pas * i if pas is not None else Translator(s.value, s.coordinate).translate_formula(y.coordinate) if s.data_type == "f" and isinstance(s.value, str)
                           else f"{m[1]}{int(m[2]) + i:0{len(m[2])}d}" if m else s.value)
                y._style = copy.copy(s._style)
        return n

    def _op_clear(self, o: dict) -> int:
        ws, r1, c1, r2, c2 = self._zone(o)
        ks = [k for k in ws._cells if r1 <= k[0] <= r2 and c1 <= k[1] <= c2 and not isinstance(ws._cells[k], MergedCell)]
        for k in ks:
            if ws._cells[k].value is not None:
                self._ecrire(ws, *k, None)
        return len(ks) or 1

    def _op_format(self, o: dict) -> int:
        if o.get("all"):
            ws = self._ws(o)
            zone = (ws, 1, 1, ws.max_row, ws.max_column)
        else:
            zone = self._zone(o)
        ws, r1, c1, r2, c2 = zone
        if (r2 - r1 + 1) * (c2 - c1 + 1) > 60_000:
            raise DocumentError("plage trop grande")
        pol = {k: v for k, v in (("name", o.get("font")), ("sz", o.get("size")), ("b", o.get("bold")), ("i", o.get("italic")), ("strike", o.get("strike"))) if v is not None}
        if "sz" in pol:
            pol["sz"] = float(str(pol["sz"]).replace("pt", "").replace(",", "."))
            if not 1 <= pol["sz"] <= 400:
                raise DocumentError("taille de texte hors limites")
        if o.get("underline") is not None:
            pol["u"] = "single" if o["underline"] else None
        if o.get("color") is not None:
            pol["color"] = _hexa(o["color"]) or "000000"
        ali = {}
        if a := o.get("align"):
            if a not in ("left", "center", "right", "justify", "general"):
                raise DocumentError("align : left, center, right ou justify")
            ali["horizontal"] = a
        if a := o.get("valign"):
            ali["vertical"] = {"middle": "center"}.get(a, a)
            if ali["vertical"] not in ("top", "center", "bottom"):
                raise DocumentError("valign : top, center ou bottom")
        if o.get("wrap") is not None:
            ali["wrap_text"] = bool(o["wrap"])
        if o.get("indent") is not None:
            ali["indent"] = int(o["indent"])
        nf = o.get("number")
        nf = FORMATS_NOM.get(str(nf).lower(), str(nf)) if nf else None
        if nf and (len(nf) > 200 or nf.count('"') % 2):
            raise DocumentError("format de nombre incompris")
        bord = str(o["border"]).lower() if o.get("border") is not None else None
        if bord and bord not in ("all", "outline", "bottom", "top", "none"):
            raise DocumentError("border : all, outline, top, bottom ou none")
        trait = Side(style=str(o.get("border_style") or "thin"), color=_hexa(o.get("border_color") or "#BFBFBF")) if bord else None
        fond = PatternFill("solid", fgColor=_hexa(o["fill"])) if o.get("fill") and _hexa(o["fill"]) else PatternFill() if o.get("fill") is not None else None
        if not (pol or ali or nf or bord or fond or o.get("clear")):
            raise DocumentError("dis quelle mise en forme appliquer")
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                x = ws.cell(r, c)
                if o.get("clear"):
                    x.style = "Normal"
                if pol:
                    f = copy.copy(x.font)
                    x.font = Font(**{"name": f.name, "sz": f.sz, "b": f.b, "i": f.i, "u": f.u, "strike": f.strike, "color": f.color, "vertAlign": f.vertAlign, **pol})
                if ali:
                    a = x.alignment
                    x.alignment = Alignment(**{"horizontal": a.horizontal, "vertical": a.vertical, "wrap_text": a.wrap_text, "indent": a.indent, "textRotation": a.textRotation, "shrink_to_fit": a.shrink_to_fit, **ali})
                if nf:
                    x.number_format = nf
                if fond is not None:
                    x.fill = fond
                if bord:
                    b, v = x.border, Side()
                    x.border = Border(left=trait if bord == "all" or bord == "outline" and c == c1 else v if bord == "none" else b.left, right=trait if bord == "all" or bord == "outline" and c == c2 else v if bord == "none" else b.right,
                                      top=trait if bord == "all" or bord in ("outline", "top") and r == r1 else v if bord == "none" else b.top, bottom=trait if bord == "all" or bord in ("outline", "bottom") and r == r2 else v if bord == "none" else b.bottom)
        return (r2 - r1 + 1) * (c2 - c1 + 1)

    # Lignes et colonnes : openpyxl ne déplace que les cellules ; tout ce qui les désigne suit ici
    def _op_insert_rows(self, o): return self._glisser(o, "l", 1)
    def _op_delete_rows(self, o): return self._glisser(o, "l", -1)
    def _op_insert_cols(self, o): return self._glisser(o, "c", 1)
    def _op_delete_cols(self, o): return self._glisser(o, "c", -1)

    def _glisser(self, o: dict, axe: str, sens: int) -> int:
        ws, v = self._ws(o), o.get("row" if axe == "l" else "col", o.get("at"))
        nb = int(o.get("count") or 1)
        if isinstance(v, str) and ":" in v:
            a, b = v.split(":")
            lire = int if axe == "l" else column_index_from_string
            v, nb = lire(a), lire(b) - lire(a) + 1
        try:
            pos = int(v) if str(v).isdigit() else column_index_from_string(str(v))
        except (ValueError, TypeError) as e:
            raise DocumentError("dis à quelle ligne (row) ou colonne (col)") from e
        if not 1 <= nb <= 10_000 or pos < 1:
            raise DocumentError("nombre de lignes ou de colonnes hors limites")
        n = nb * sens
        for t in list(ws.tables.values()):
            r1, c1, r2, c2 = _bornes(t.ref)
            if axe == "c" and (pos > c1 or sens < 0) and pos <= c2 and (sens > 0 or pos + nb > c1):
                cols = list(t.tableColumns)
                if sens > 0:
                    noms = {c.name for c in cols}
                    for k in range(nb):
                        i = next(i for i in range(1, 10_000) if f"Colonne{i}" not in noms)
                        noms.add(f"Colonne{i}")
                        cols.insert(pos - c1 + k, openpyxl.worksheet.table.TableColumn(id=0, name=f"Colonne{i}"))
                else:
                    cols = [c for k, c in enumerate(cols, c1) if not pos <= k < pos + nb]
                if not cols:
                    del ws.tables[t.displayName]
                    continue
                for k, c in enumerate(cols, 1):
                    c.id = k
                t.tableColumns = cols
            elif axe == "l" and sens < 0 and pos <= r1 < pos + nb:
                del ws.tables[t.displayName]                # l'en-tête part : il ne reste que des cellules ordinaires
        zones = [(m.min_row, m.min_col, m.max_row, m.max_col) for m in ws.merged_cells.ranges]
        styles = {k: copy.copy(x._style) for k, x in ws._cells.items() if isinstance(x, MergedCell)}
        for a, b, c, d in zones:
            ws.unmerge_cells(start_row=a, start_column=b, end_row=c, end_column=d)
        {("l", 1): ws.insert_rows, ("l", -1): ws.delete_rows, ("c", 1): ws.insert_cols, ("c", -1): ws.delete_cols}[(axe, sens)](pos, nb)
        for (r, c), s in styles.items():
            z = _glisse(*((r, r) if axe == "l" else (c, c)), pos, n)
            if z:
                ws.cell(*((z[0], c) if axe == "l" else (r, z[0])))._style = s
        for a, b, c, d in zones:
            z = _glisse(*((a, c) if axe == "l" else (b, d)), pos, n)
            if z:
                q = (z[0], b, z[1], d) if axe == "l" else (a, z[0], c, z[1])
                if q[0] != q[2] or q[1] != q[3]:
                    ws.merge_cells(start_row=q[0], start_column=q[1], end_row=q[2], end_column=q[3])
        # hauteurs et largeurs
        if axe == "l":
            h = {r: (d.ht, d.hidden) for r, d in ws.row_dimensions.items() if d.ht or d.hidden}
            ws.row_dimensions.clear()
            for r, (ht, cache) in h.items():
                if z := _glisse(r, r, pos, n):
                    ws.row_dimensions[z[0]].height, ws.row_dimensions[z[0]].hidden = ht, cache
        else:
            l = {}
            for k, d in ws.column_dimensions.items():
                a = d.min or column_index_from_string(k)
                for c in range(a, min(d.max or a, 2000) + 1):
                    l[c] = (d.width, d.hidden)
            ws.column_dimensions.clear()
            for c, (w, cache) in l.items():
                if z := _glisse(c, c, pos, n):
                    ws.column_dimensions[get_column_letter(z[0])].width, ws.column_dimensions[get_column_letter(z[0])].hidden = w, cache
        if sens > 0 and pos > 1:                            # la nouvelle ligne prend l'aspect de sa voisine
            for (r, c), x in [(k, x) for k, x in ws._cells.items() if k[0 if axe == "l" else 1] == pos - 1 and x.has_style and not isinstance(x, MergedCell)]:
                for k in range(nb):
                    y = ws.cell(*((pos + k, c) if axe == "l" else (r, pos + k)))
                    if not isinstance(y, MergedCell):
                        y._style = copy.copy(x._style)
            if axe == "c" and get_column_letter(pos - 1) in ws.column_dimensions:
                for k in range(nb):
                    ws.column_dimensions[get_column_letter(pos + k)].width = ws.column_dimensions[get_column_letter(pos - 1)].width
        for t in ws.tables.values():
            t.ref = _decale_zone(t.ref, axe, pos, n) or t.ref
            if t.autoFilter is not None and t.autoFilter.ref:
                t.autoFilter.ref = _decale_zone(t.autoFilter.ref, axe, pos, n) or t.ref
            if t.headerRowCount != 0:
                r1, c1, *_ = _bornes(t.ref)
                for k, col in enumerate(t.tableColumns):
                    ws.cell(r1, c1 + k).value = col.name
        if ws.auto_filter.ref:
            ws.auto_filter.ref = _decale_zone(ws.auto_filter.ref, axe, pos, n)
        sq = lambda s: " ".join(x for x in (_decale_zone(z, axe, pos, n) for z in str(s).split()) if x)
        cf = ConditionalFormattingList()
        for z, rs in ws.conditional_formatting._cf_rules.items():
            if s := sq(z.sqref):
                for x in rs:
                    x.formula = [self._suivre(f, ws.title, ws.title, axe, pos, n) for f in x.formula]
                    cf.add(s, x)
        ws.conditional_formatting = cf
        for d in list(ws.data_validations.dataValidation):
            s = sq(d.sqref)
            if not s:
                ws.data_validations.dataValidation.remove(d)
                continue
            d.sqref = openpyxl.worksheet.cell_range.MultiCellRange(s)
        for i in (*ws._charts, *ws._images):                # un graphique garde sa taille et suit sa cellule
            a = i.anchor
            if isinstance(a, str) or getattr(a, "_from", None) is None:
                continue
            for p in (a._from, getattr(a, "to", None)):
                if p is not None:
                    q = p.row if axe == "l" else p.col
                    if q + 1 >= pos:
                        q = max(pos - 1, q + n)
                        if axe == "l":
                            p.row = q
                        else:
                            p.col = q
        self._partout(lambda f, chez: self._suivre(f, chez, ws.title, axe, pos, n))
        if (e := self.ext_lst.get(ws.title)) is not None:
            for x in e.iter("{*}sqref"):
                x.text = sq(x.text or "") or x.text
        self.avant = {}
        return nb

    @staticmethod
    def _suivre(f: str, chez: str, cible: str, axe: str, pos: int, n: int) -> str:
        def fn(s, r):
            if (s or chez).casefold() != cible.casefold():
                return None
            x = _decale_ref(r, axe, pos, n)
            return x if x == "#REF!" or not s else f"{_citer(s)}!{x}"
        return _refs(f, fn)

    def _partout(self, fn) -> None:
        """Applique fn(formule, feuille) à toutes les formules : cellules, noms, listes, graphiques, sparklines."""
        wb = self.wb
        for ws in wb.worksheets:
            for x in ws._cells.values():
                if x.data_type == "f":
                    if isinstance(x.value, str):
                        x.value = "=" + fn(x.value[1:], ws.title)
                    elif getattr(x.value, "text", None):
                        x.value.text = "=" + fn(x.value.text.lstrip("="), ws.title)
            for d in ws.data_validations.dataValidation:
                for k in ("formula1", "formula2"):
                    if (f := getattr(d, k)) and not f.startswith('"'):
                        setattr(d, k, fn(f, ws.title))
            for nom in ws.defined_names.values():
                nom.attr_text = fn(nom.attr_text or "", ws.title)
            for ch in ws._charts:
                for g in getattr(ch, "_charts", None) or [ch]:
                    for s in g.series:
                        for y in (getattr(s, k, None) for k in ("val", "cat", "xVal", "yVal", "tx")):
                            for k in ("numRef", "strRef", "multiLvlStrRef"):
                                if getattr(y, k, None) is not None:
                                    getattr(y, k).f = fn(getattr(y, k).f, ws.title)
                if getattr(ch, "_seydam", None) is not None:
                    for e in ch._seydam.iter(C + "f"):
                        e.text = fn(e.text or "", ws.title)
            if (e := self.ext_lst.get(ws.title)) is not None:
                for x in e.iter("{*}f"):
                    if x.text:
                        x.text = fn(x.text, ws.title)
        for nom in wb.defined_names.values():
            nom.attr_text = fn(nom.attr_text or "", wb.worksheets[0].title)

    def _op_merge(self, o: dict) -> int:
        ws, *z = self._zone(o)
        if z[0] == z[2] and z[1] == z[3]:
            raise DocumentError("choisis plusieurs cellules à fusionner")
        for m in list(ws.merged_cells.ranges):
            if not (m.max_row < z[0] or m.min_row > z[2] or m.max_col < z[1] or m.min_col > z[3]):
                ws.unmerge_cells(str(m))
        ws.merge_cells(start_row=z[0], start_column=z[1], end_row=z[2], end_column=z[3])
        return 1

    def _op_unmerge(self, o: dict) -> int:
        ws, *z = self._zone(o)
        l = [m for m in ws.merged_cells.ranges if not (m.max_row < z[0] or m.min_row > z[2] or m.max_col < z[1] or m.min_col > z[3])]
        for m in l:
            ws.unmerge_cells(str(m))
        return len(l)

    def _op_width(self, o: dict) -> int:
        ws, p = self._ws(o), str(o.get("cols") or o.get("col") or "").replace("$", "").upper()
        if not re.fullmatch(r"[A-Z]{1,3}(:[A-Z]{1,3})?", p):
            raise DocumentError("donne les colonnes (cols), par exemple B ou A:C")
        a, b = (column_index_from_string(x) for x in (p.split(":") * 2)[:2])
        w = o.get("width")
        for k, d in list(ws.column_dimensions.items()):       # les colonnes groupées sont séparées avant d'en changer une
            m, x = d.min or column_index_from_string(k), d.max or d.min or column_index_from_string(k)
            if x > m and m <= b and x >= a:
                del ws.column_dimensions[k]
                for c in range(m, min(x, 2000) + 1):
                    e = ws.column_dimensions[get_column_letter(c)]
                    e.width, e.hidden = d.width, d.hidden
        for c in range(a, b + 1):
            d = ws.column_dimensions[get_column_letter(c)]
            if w in (None, "auto"):
                l = [len(lisible(formater(self.calc.valeur(ws.title, r, k), x.number_format)).split("\n")[0]) * (x.font.sz or 11) / 11 * (1.1 if x.font.b else 1) for (r, k), x in ws._cells.items() if k == c and x.value is not None]
                d.width = min(60, max(8, *l, 0) + 2)
            else:
                d.width = max(0, min(255, float(w)))
            d.hidden = False
        return b - a + 1

    def _op_height(self, o: dict) -> int:
        ws, p = self._ws(o), re.fullmatch(r"(\d+)(?::(\d+))?", str(o.get("rows") or o.get("row") or ""))
        if not p:
            raise DocumentError("donne les lignes (row), par exemple 3 ou 2:10")
        for r in range(int(p[1]), min(int(p[2] or p[1]), int(p[1]) + 5000) + 1):
            ws.row_dimensions[r].height = max(1, min(409, float(o["height"]))) if o.get("height") not in (None, "auto") else None
        return 1

    def _op_freeze(self, o: dict) -> int:
        ws, c = self._ws(o), str(o.get("cell") or "").upper()
        if c and not re.fullmatch(r"[A-Z]{1,3}\d+", c):
            raise DocumentError("cellule incomprise")
        ws.freeze_panes = c if c not in ("", "A1") else None
        return 1

    def _op_sort(self, o: dict) -> int:
        ws, r1, c1, r2, c2 = self._zone(o)
        by = str(o.get("by") or "").strip()
        if o.get("entier"):                                # demandé par le modèle : une ligne du tableau se déplace en entier
            plein = lambda c: any(self.calc.valeur(ws.title, r, c) is not None for r in range(r1, r2 + 1))
            while c1 > 1 and plein(c1 - 1):
                c1 -= 1
            while c2 < ws.max_column and plein(c2 + 1):
                c2 += 1
        tete = o.get("header")
        if tete is None:                                    # en-têtes : une première ligne de textes au-dessus d'autre chose
            t = [self.calc.valeur(ws.title, r1, c) for c in range(c1, c2 + 1)]
            s = [self.calc.valeur(ws.title, r1 + 1, c) for c in range(c1, c2 + 1)]
            tete = r2 > r1 and all(isinstance(x, str) for x in t) and (any(not isinstance(x, str) for x in s) or ws.cell(r1, c1).font.b and not ws.cell(r1 + 1, c1).font.b)
        col = next((c for c in range(c1, c2 + 1) if str(self.calc.valeur(ws.title, r1, c) or "").casefold() == by.casefold()), None) if by else c1
        if col is None and by and r1 > 1:                  # plage donnée sans sa ligne d'en-têtes
            col = next((c for c in range(c1, c2 + 1) if str(self.calc.valeur(ws.title, r1 - 1, c) or "").casefold() == by.casefold()), None)
        if col is None and re.fullmatch(r"[A-Za-z]{1,3}", by):
            col = column_index_from_string(by)
        if col is None or not c1 <= col <= c2:
            raise DocumentError("donne la colonne de tri (by) : sa lettre ou son titre")
        r1 += 1 if tete else 0
        if any(m.min_row <= r2 and m.max_row >= r1 and m.min_col <= c2 and m.max_col >= c1 for m in ws.merged_cells.ranges):
            raise DocumentError("la plage contient des cellules fusionnées : le tri est impossible")
        lignes = []
        for r in range(r1, r2 + 1):
            v = self.calc.valeur(ws.title, r, col)
            lignes.append((v, r, [(x.value, copy.copy(x._style), x.coordinate) for x in (ws.cell(r, c) for c in range(c1, c2 + 1))]))
        pleines, vides = [l for l in lignes if l[0] is not None and not isinstance(l[0], Erreur)], [l for l in lignes if l[0] is None or isinstance(l[0], Erreur)]
        pleines.sort(key=lambda l: calcul._rang(l[0]), reverse=bool(o.get("desc")))
        for r, (_, _, cs) in enumerate(pleines + vides, r1):
            for c, (v, s, org) in enumerate(cs, c1):
                x = ws.cell(r, c)
                x.value = Translator(v, org).translate_formula(x.coordinate) if isinstance(v, str) and v.startswith("=") else v
                x._style = s
        return len(lignes)

    def _op_find_replace(self, o: dict) -> int:
        q, p, n = str(o.get("find") or ""), str(o.get("replace") or ""), 0
        if not q:
            raise DocumentError("find est vide")
        for ws in [self._ws(o)] if o.get("sheet") else self.wb.worksheets:
            for k, x in list(ws._cells.items()):
                if isinstance(x.value, str) and x.data_type != "f" and q in x.value:
                    self._ecrire(ws, *k, x.value.replace(q, p)); n += 1
                elif isinstance(x.value, (int, float)) and not isinstance(x.value, bool) and str(x.value) == q.replace(",", "."):
                    self._ecrire(ws, *k, p); n += 1
        return n

    # Feuilles
    def _titre(self, n, sauf=None) -> str:
        n = re.sub(r"[\[\]:*?/\\]", "_", str(n or "").strip().strip("'"))[:31] or "Feuille"
        pris, b, k = {s.casefold() for s in self.wb.sheetnames if s != sauf}, n, 2
        while n.casefold() in pris:
            n = f"{b[:27]} ({k})"; k += 1
        return n

    def _op_add_sheet(self, o: dict) -> int:
        from . import office
        ws = self.wb.create_sheet(self._titre(o.get("name") or f"Feuille{len(self.wb.sheetnames) + 1}"), int(o["after"]) if str(o.get("after") or "").isdigit() else None)
        if o.get("headers") or o.get("rows"):
            office.remplir(ws, o, o.get("_charte"))
        return 1

    def _op_rename_sheet(self, o: dict) -> int:
        ws = self._ws(o)
        a, b = ws.title, self._titre(o.get("name"), ws.title)
        if a == b:
            return 1
        self._partout(lambda f, chez: _refs(f, lambda s, r: f"{_citer(b)}!{r}" if s and s.casefold() == a.casefold() else None))
        ws.title = b
        if a in self.ext_lst:
            self.ext_lst[b] = self.ext_lst.pop(a)
        self.avant = {(b if k[0] == a else k[0], *k[1:]): v for k, v in self.avant.items()}
        return 1

    def _op_delete_sheet(self, o: dict) -> int:
        if not o.get("sheet") or len([w for w in self.wb.worksheets if w.sheet_state == "visible"]) < 2:
            raise DocumentError("un classeur garde au moins une feuille" if o.get("sheet") else "dis quelle feuille supprimer (sheet)")
        ws = self._ws(o)
        self._partout(lambda f, chez: _refs(f, lambda s, r: "#REF!" if s and s.casefold() == ws.title.casefold() else None))
        self.wb.remove(ws)
        self.ext_lst.pop(ws.title, None)
        self.wb.active = 0
        return 1

    def _op_move_sheet(self, o: dict) -> int:
        ws = self._ws(o)
        self.wb.move_sheet(ws, max(0, min(len(self.wb.worksheets) - 1, int(o.get("to") or 1) - 1)) - self.wb.index(ws))
        return 1

    def _op_duplicate_sheet(self, o: dict) -> int:
        ws = self._ws(o)
        if ws._charts or ws.tables or ws._images:
            raise DocumentError("cette feuille contient un graphique, une image ou un tableau Excel : elle se duplique dans Excel")
        n = self.wb.copy_worksheet(ws)
        n.title = self._titre(o.get("name") or ws.title)
        n.freeze_panes = ws.freeze_panes
        n.sheet_view.showGridLines = ws.sheet_view.showGridLines
        self.wb.move_sheet(n, self.wb.index(ws) + 1 - self.wb.index(n))
        return 1

    # Graphiques
    def _op_chart(self, o: dict) -> int:
        ws, r1, c1, r2, c2 = self._zone(o)
        cible = self._ws({**o, "sheet": o["to_sheet"]}) if o.get("to_sheet") else ws
        t = str(o.get("type") or "column").lower()
        ajouter_graphe(cible, ws, (r1, c1, r2, c2), t, str(o.get("title") or ""), str(o.get("cell") or "") if not o.get("range") or o.get("cell") != o.get("range") else "", self.theme, self.calc)
        return 1

    def _op_delete_chart(self, o: dict) -> int:
        ws, n = self._ws(o), int(o.get("n") or o.get("id") or 0)
        if not 1 <= n <= len(ws._charts):
            raise DocumentError("ce graphique n'existe pas")
        del ws._charts[n - 1]
        return 1

    def _op_move_chart(self, o: dict) -> int:
        ws, n = self._ws(o), int(o.get("n") or 0)
        if not 1 <= n <= len(ws._charts):
            raise DocumentError("ce graphique n'existe pas")
        from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
        from openpyxl.drawing.xdr import XDRPositiveSize2D
        ch, E = ws._charts[n - 1], 9525
        r, c, dy, dx = (max(0, int(x)) for x in o["at"])
        w, h = (max(40, min(4000, int(x))) for x in o["size"])
        ch.anchor = OneCellAnchor(_from=AnchorMarker(col=max(0, c - 1), colOff=dx * E, row=max(0, r - 1), rowOff=dy * E), ext=XDRPositiveSize2D(w * E, h * E))
        return 1

    def _op_charte(self, o: dict) -> int:
        """Couleurs et polices de la charte : thème du classeur, puis en-têtes de chaque feuille."""
        from . import charte
        ch = charte.exiger()
        co, n = ch["couleurs"], 0
        for ws in self.wb.worksheets:
            tete = next((r for r in range(1, min(ws.max_row, 20) + 1) if sum(1 for c in range(1, ws.max_column + 1) if isinstance(ws.cell(r, c).value, str)) >= 2), None)
            for (r, c), x in list(ws._cells.items()):
                if x.value is None and not x.has_style:
                    continue
                f = x.font
                d = {"name": ch["textes"], "sz": f.sz, "b": f.b, "i": f.i, "u": f.u, "strike": f.strike, "color": f.color}
                if r == tete and x.value is not None:
                    x.fill = PatternFill("solid", fgColor=co["accent1"])
                    d |= {"b": True, "color": charte.texte_sur(co["accent1"])}
                x.font = Font(**d); n += 1
        return n


def _bornes(z: str) -> tuple[int, int, int, int]:
    c1, r1, c2, r2 = range_boundaries(z.replace("$", "").upper())
    c1, r1, c2, r2 = c1 or 1, r1 or 1, c2 or MAX_COLS, r2 or MAX_LIGNES
    return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


def _texte_riche(t) -> str:
    rich = getattr(getattr(t, "tx", None), "rich", None)
    return "\n".join("".join(r.t or "" for r in p.r or []) for p in rich.p) if rich is not None else ""


def ajouter_graphe(cible, ws, zone, t: str, titre: str, cellule: str, couleurs: list[str], calc) -> None:
    from openpyxl.chart import AreaChart, BarChart, DoughnutChart, LineChart, PieChart, Reference, ScatterChart, Series
    r1, c1, r2, c2 = zone
    cl = {"column": BarChart, "bar": BarChart, "line": LineChart, "pie": PieChart, "doughnut": DoughnutChart, "area": AreaChart, "scatter": ScatterChart}.get(t)
    if not cl:
        raise DocumentError("type de graphique : column, bar, line, pie, doughnut, area ou scatter")
    if c2 == c1 and r2 == r1:
        raise DocumentError("donne la plage des données du graphique (range), en-têtes compris")
    v = lambda r, c: calc.valeur(ws.title, r, c)
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    tete = r2 > r1 and any(isinstance(v(r1, c), str) for c in range(c1 + (c2 > c1), c2 + 1))
    if not tete and r1 > 1 and all(isinstance(v(r1 - 1, c), str) for c in range(c1 + (c2 > c1), c2 + 1)):
        r1, tete = r1 - 1, True                            # les en-têtes sont juste au-dessus de la plage donnée
    cat = c2 > c1 and (t == "scatter" or not all(num(v(r, c1)) for r in range(r1 + tete, r2 + 1)) or ws.cell(r1 + tete, c1).is_date or not (tete and num(v(r1 + 1, c1 + 1)) and str(v(r1, c1) or "") and t not in ("pie", "doughnut")))
    ch = cl()
    if t in ("column", "bar"):
        ch.type = "col" if t == "column" else "bar"
        ch.gapWidth = 80
    debut = r1 + tete
    noms = c1 if cat else None
    if not cat and t != "scatter":                         # une colonne de nombres seule : les noms viennent du début du tableau
        g = c1
        while g > 1 and any(v(r, g - 1) is not None for r in range(debut, r2 + 1)):
            g -= 1
        if g < c1 and not any(num(v(r, g)) and not ws.cell(r, g).is_date for r in range(debut, r2 + 1)):
            noms = g
    x = Reference(ws, min_col=noms, min_row=debut, max_row=r2) if noms else None
    cols = [c for c in range(c1 + bool(cat), c2 + 1) if any(num(v(r, c)) for r in range(debut, r2 + 1))]
    if not cols:
        raise DocumentError("cette plage ne contient aucun nombre à tracer")
    for k, c in enumerate(cols[:1] if t in ("pie", "doughnut") else cols[:12]):
        y = Reference(ws, min_col=c, min_row=r1, max_row=r2)
        if t == "scatter":
            s = Series(Reference(ws, min_col=c, min_row=debut, max_row=r2), x, title=str(v(r1, c)) if tete else None)
            s.marker.symbol = "circle"
            s.graphicalProperties.line.noFill = True
            ch.series.append(s)
        else:
            ch.add_data(y, titles_from_data=bool(tete))
            s = ch.series[-1]
        h = couleurs[4 + k % 6]
        if t == "line":
            s.graphicalProperties.line.solidFill, s.graphicalProperties.line.width, s.smooth = h, 28575, False
        elif t == "scatter":
            s.marker.graphicalProperties = openpyxl.chart.shapes.GraphicalProperties(solidFill=h)
        elif t in ("pie", "doughnut"):
            from openpyxl.chart.series import DataPoint
            for i in range(r2 - debut + 1):
                p = DataPoint(idx=i)
                p.graphicalProperties.solidFill = couleurs[4 + i % 6] if i < 6 else _teinte(couleurs[4 + i % 6], 0.4)
                s.dPt.append(p)
        else:
            s.graphicalProperties.solidFill = h
    if x is not None and t != "scatter":
        ch.set_categories(x)
    if titre:
        ch.title = titre
        ch.title.overlay = False
    if len(cols) == 1 and t not in ("pie", "doughnut"):
        ch.legend = None
    elif ch.legend is not None:
        ch.legend.position = "r" if t in ("pie", "doughnut") else "b"
    for a in ("x_axis", "y_axis"):                          # sans cela, Excel récent cache les axes écrits par openpyxl
        if hasattr(ch, a):
            getattr(ch, a).delete = False
    ch.roundedCorners = False
    if hasattr(ch, "y_axis"):
        ch.y_axis.majorGridlines.spPr = openpyxl.chart.shapes.GraphicalProperties(ln=openpyxl.drawing.line.LineProperties(solidFill="D9D9D9"))
    ch.width, ch.height = 16, 8.5
    c = cellule.replace("$", "").upper()
    cible.add_chart(ch, c if re.fullmatch(r"[A-Z]{1,3}\d+", c) else f"{get_column_letter(max([c2 if cible is ws else 0, *(k[1] for k, x in cible._cells.items() if x.value is not None)]) + 2)}{r1 if cible is ws else 2}")


# ── Comparaison, conversion, modèle ───────────────────────────────────────────
def comparer(a: Xlsx, b: Xlsx) -> dict:
    """Ce qui a changé, feuille par feuille : {feuille: {"A1": "valeur d'avant" ou None (mise en forme)}} ; nouvelles feuilles : True."""
    out = {}
    for ws in b.wb.worksheets:
        if ws.title not in a.wb.sheetnames:
            out[ws.title] = True
            continue
        av = a.wb[ws.title]

        def lignes(w, x):
            d: dict = {}
            for (r, c), cel in x._cells.items():
                if cel.value is not None or cel.has_style:
                    d.setdefault(r, {})[c] = (str(cel.value) if cel.value is not None else "", lisible(formater(w.calc.valeur(x.title, r, c), cel.number_format)), str(w._style(cel)) + str(cel.number_format))
            return [d.get(r, {}) for r in range(1, max(d, default=0) + 1)]
        la, lb = lignes(a, av), lignes(b, ws)
        ca, cb = ([tuple(sorted((c, v[1]) for c, v in l.items() if v[1])) for l in x] for x in (la, lb))
        d = {}
        paires = []
        for op, i1, i2, j1, j2 in SequenceMatcher(None, ca, cb, autojunk=False).get_opcodes() if len(ca) < 3000 and len(ca) != len(cb) else [("replace", 0, len(la), 0, len(lb))]:
            for k in range(j2 - j1):
                paires.append((j1 + k, la[i1 + k] if i1 + k < i2 else {}))
        for j, l in paires:
            for c, v in lb[j].items():
                x = l.get(c)
                if x != v and (x or v[0] or l):
                    k = f"{get_column_letter(c)}{j + 1}"
                    if not x or x[1] != v[1] or x[0] != v[0] and not v[0].startswith("="):
                        d[k] = x[1] if x else ""
                    elif x[2] != v[2]:
                        d[k] = None
            for c, x in l.items():
                if c not in lb[j] and x[1]:
                    d[f"{get_column_letter(c)}{j + 1}"] = x[1]
        if d:
            out[ws.title] = d
    return out


def plan(w: Xlsx) -> list[dict]:
    """Les feuilles en titres et tableaux, pour les convertir en Word ou en Markdown."""
    out = []
    for ws in w.wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        out.append({"type": "heading", "level": 1, "text": ws.title})
        g = [[lisible(formater(w.calc.valeur(ws.title, r, c), ws.cell(r, c).number_format if (r, c) in ws._cells else None)) for c in range(1, min(ws.max_column, 40) + 1)] for r in range(1, min(ws.max_row, 2000) + 1)]
        bloc: list = []
        for l in g + [[]]:                                  # un tableau par groupe de lignes remplies
            if any(l):
                bloc.append(l)
            elif bloc:
                u = [c for c in range(len(bloc[0])) if any(x[c] for x in bloc)]
                if len(bloc) == 1 and len(u) == 1:
                    out.append({"type": "paragraph", "text": bloc[0][u[0]]})
                else:
                    out.append({"type": "table", "rows": [[x[c] for c in range(u[0], u[-1] + 1)] for x in bloc]})
                bloc = []
    return out


def csv(w: Xlsx, feuille: str | None = None) -> bytes:
    import csv as _csv
    ws = w._ws({"sheet": feuille})
    s = io.StringIO()
    e = _csv.writer(s, delimiter=";")
    for r in range(1, ws.max_row + 1):
        e.writerow([lisible(formater(w.calc.valeur(ws.title, r, c), ws.cell(r, c).number_format if (r, c) in ws._cells else None)).replace("\xa0", " ") for c in range(1, ws.max_column + 1)])
    return s.getvalue().encode("utf-8-sig")


def pour_modele(w: Xlsx, nom: str, cur: int, debut: int = 1, fin: int | None = None, limite: int = 24000) -> str:
    vis = w.wb.worksheets
    out = [f"Classeur Excel ouvert « {nom} » (version {cur}, {len(vis)} feuille{'s' if len(vis) > 1 else ''}) :"]
    if w.fige:
        out.append("(lecture seule : ce classeur contient des éléments qui ne se modifient que dans Excel)")
    taille, part = 0, max(1500, limite // len(vis))
    for ws in vis:
        t = [f"\n### Feuille « {ws.title} » ({ws.max_row} lignes, colonnes A à {get_column_letter(ws.max_column)})" + (" masquée" if ws.sheet_state != "visible" else "")]
        n = 0
        par = {}
        for (r, c), x in ws._cells.items():
            if x.value is not None and r >= debut and (not fin or r <= fin):
                par.setdefault(r, []).append((c, x))
        for r in sorted(par):
            m = []
            for c, x in sorted(par[r], key=lambda y: y[0]):
                v = lisible(formater(w.calc.valeur(ws.title, r, c), x.number_format)).replace("\n", " ")
                m.append(f"{get_column_letter(c)}{r}: {v}" + (f" [{x.value}]" if x.data_type == "f" and isinstance(x.value, str) else ""))
            l = " | ".join(m)
            if n + len(l) > part:
                t.append(f"(… lignes {r} à {ws.max_row} non montrées : appelle read_document avec from={r})")
                break
            t.append(l); n += len(l) + 1
        for i, ch in enumerate(ws._charts, 1):
            t.append(f"Graphique {i} : « {_texte_riche(ch.title) or 'sans titre'} » ({type(ch).__name__.removesuffix('Chart').lower()})")
        out += t; taille += n
    return "\n".join(out)


AIDE = ("Modifie le classeur Excel ouvert à côté de la conversation (le reste est conservé, les formules se recalculent). ops = liste d'opérations, sur une feuille (sheet) : "
        "{\"op\":\"set\",\"sheet\":\"Ventes\",\"cell\":\"B2\",\"value\":12.5} une cellule ; {\"op\":\"set\",\"cell\":\"A1\",\"values\":[[\"Mois\",\"CA\"],[\"Janvier\",1200]]} un bloc à partir d'une cellule ; "
        "{\"op\":\"set\",\"range\":\"D2:D20\",\"value\":\"=B2*C2\"} une formule sur toute une plage, elle s'adapte à chaque ligne ; "
        "{\"op\":\"append\",\"values\":[[…]]} des lignes sous les données, avec le même aspect ; {\"op\":\"clear\",\"range\":\"A5:C5\"} ; "
        "{\"op\":\"format\",\"range\":\"A1:D1\",\"fill\":\"#1F5C8B\",\"color\":\"#FFFFFF\",\"bold\":true} mise en forme ; {\"op\":\"format\",\"range\":\"B2:B20\",\"number\":\"currency\"} "
        "(number : integer, number, percent, currency, date, text ou un code Excel comme 0.00 ; border : all, outline, top, bottom, none) ; "
        "{\"op\":\"insert_rows\",\"row\":3,\"count\":2}, delete_rows, {\"op\":\"insert_cols\",\"col\":\"C\"}, delete_cols ; {\"op\":\"sort\",\"range\":\"A1:D20\",\"by\":\"CA\",\"desc\":true} ; "
        "{\"op\":\"chart\",\"range\":\"A1:B13\",\"type\":\"column\",\"title\":\"Ventes\",\"cell\":\"F2\"} graphique (column, bar, line, pie, doughnut, area, scatter ; range comprend les titres), delete_chart (n) ; "
        "{\"op\":\"width\",\"cols\":\"A:C\",\"width\":18} (ou \"auto\") ; merge, unmerge (range) ; {\"op\":\"freeze\",\"cell\":\"A2\"} ; find_replace (find, replace) ; "
        "{\"op\":\"add_sheet\",\"name\":\"Bilan\",\"headers\":[…],\"rows\":[[…]]}, rename_sheet (sheet, name), delete_sheet (sheet), duplicate_sheet ; {\"op\":\"charte\"} charte graphique de l'entreprise. "
        "Calcule avec des formules Excel en anglais (=SUM(B2:B13)), jamais un total tapé à la main. Les nombres s'écrivent sans unité ni espace ; l'unité vient du format.")
_V = {"type": ["string", "number", "boolean", "null"]}
OUTIL_OPS = {"type": "object", "properties": {
    # même ordre que les exemples : le moteur fait écrire ces champs dans cet ordre
    "op": {"type": "string", "enum": ["set", "append", "clear", "format", "insert_rows", "delete_rows", "insert_cols", "delete_cols", "sort", "chart", "delete_chart", "width", "height", "merge", "unmerge", "freeze",
                                      "find_replace", "add_sheet", "rename_sheet", "delete_sheet", "duplicate_sheet", "charte"]},
    "sheet": {"type": "string", "description": "nom de la feuille ; sans lui, la première"},
    "range": {"type": "string"}, "type": {"type": "string"}, "title": {"type": "string"}, "cell": {"type": "string"}, "value": _V,
    "values": {"type": "array", "items": {"type": "array", "items": _V}},
    "row": {"type": "integer"}, "col": {"type": "string"}, "count": {"type": "integer"}, "n": {"type": "integer"}, "by": {"type": "string"}, "desc": {"type": "boolean"},
    "find": {"type": "string"}, "replace": {"type": "string"}, "name": {"type": "string"}, "headers": {"type": "array", "items": {"type": "string"}}, "rows": {"type": "array", "items": {"type": "array", "items": _V}},
    "cols": {"type": "string"}, "width": {"type": ["number", "string"]}, "height": {"type": "number"},
    "font": {"type": "string"}, "size": {"type": "number"}, "fill": {"type": "string"}, "color": {"type": "string"}, "bold": {"type": "boolean"}, "italic": {"type": "boolean"}, "underline": {"type": "boolean"}, "strike": {"type": "boolean"},
    "align": {"type": "string"}, "valign": {"type": "string"}, "wrap": {"type": "boolean"}, "number": {"type": "string"}, "border": {"type": "string"}, "clear": {"type": "boolean"}}, "required": ["op"]}


A_VERIFIER = (" Avant de répondre, relis les valeurs calculées ci-dessous : chaque formule vise-t-elle les bonnes cellules, et le résultat est-il logique "
              "(un bénéfice ne dépasse pas les recettes, un total égale la somme de ses lignes) ? Si une formule est fausse, corrige-la tout de suite avec edit_document.\n\n")


def du_modele(ops: list[dict]) -> tuple[list[dict], str]:
    """Demandes d'un modèle remises d'aplomb ; renvoie aussi les mises en forme vraiment appliquées."""
    out, dit = [], []
    cles = ("font", "size", "fill", "color", "bold", "italic", "underline", "strike", "align", "valign", "wrap", "number", "border", "clear")
    for o in ops:
        if not isinstance(o, dict):
            out.append(o)
            continue
        o = {k: v for k, v in o.items() if v not in ("", None, []) or k == "value"}
        if o.get("op") == "replace" and o.get("find") is None:
            o["op"] = "set"
        if o.get("op") == "set" and "values" in o and o.get("value") is None:
            o.pop("value", None)
        if o.get("op") not in ("format", "set"):
            out.append({**o, "entier": True} if o.get("op") == "sort" else o)
            continue
        faux = [k for k in ("bold", "italic", "underline", "strike", "wrap", "clear") if o.get(k) is False]
        if len(faux) > 1 or faux and any(o.get(k) for k in cles):
            o = {k: v for k, v in o.items() if k not in faux}
        regl = {k: o[k] for k in cles if k in o and not (k == "size" and not o[k])}
        if o["op"] == "set":
            out.append({k: v for k, v in o.items() if k not in regl})
            if not regl:
                continue
            z = o.get("range") or o.get("cell")             # valeur et mise en forme demandées ensemble
            if isinstance(o.get("values"), list) and o["values"] and re.fullmatch(r"\$?[A-Za-z]+\$?\d+", str(z or "")):
                r, c, *_ = _bornes(z)
                z = f"{get_column_letter(c)}{r}:{get_column_letter(c + max(len(l) if isinstance(l, list) else 1 for l in o['values']) - 1)}{r + len(o['values']) - 1}"
            o = {"op": "format", "range": z, **({"sheet": o["sheet"]} if o.get("sheet") else {}), **regl}
        out.append(o)
        dit.append(f"{o.get('sheet', '')} {o.get('range') or o.get('cell') or 'toute la feuille'} : " + ", ".join(f"{k}={v}" for k, v in regl.items()))
    return out, " ; ".join(dit)[:900]
