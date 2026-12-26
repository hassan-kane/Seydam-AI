"""Espace Design du Studio : toile vectorielle enregistrée en JSON dans le projet, validée par un schéma strict.

Contenu :
  - schéma du document (cadres, formes, texte, images, icônes, groupes, styles, composants) et validation ;
  - mesure et coupure du texte (table de largeurs partagée avec l'interface : même rendu à l'écran et à l'export) ;
  - conversions : toile → SVG (export), toile → HTML/CSS responsive (« Transformer en code »),
    SVG → éléments et HTML → éléments (sortie du modèle, « Importer depuis le code » sans navigateur) ;
  - design par l'IA : consigne → toile, retouche de la toile ou de la sélection, lecture robuste de la sortie du modèle.
Aucune dépendance externe : bibliothèque standard uniquement.
"""
from __future__ import annotations

import base64
import copy
import html as _html
import json
import math
import re
import time
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

VERSION = 1
FONT_DIR = Path(__file__).parent / "ui" / "fonts"


class DesignError(ValueError):
    """Document ou sortie du modèle invalide."""


# ── Formats de cadres ─────────────────────────────────────────────────────────
PRESETS = [
    {"id": "web", "label": "Écran web", "w": 1440, "h": 1024, "cat": "Écrans"},
    {"id": "web-long", "label": "Page web complète", "w": 1440, "h": 2400, "cat": "Écrans"},
    {"id": "mobile", "label": "Mobile", "w": 390, "h": 844, "cat": "Écrans"},
    {"id": "tablette", "label": "Tablette", "w": 834, "h": 1194, "cat": "Écrans"},
    {"id": "diapo", "label": "Diapositive 16:9", "w": 1920, "h": 1080, "cat": "Présentation"},
    {"id": "affiche", "label": "Affiche A4", "w": 794, "h": 1123, "cat": "Impression"},
    {"id": "affiche-a3", "label": "Affiche A3", "w": 1123, "h": 1587, "cat": "Impression"},
    {"id": "carte", "label": "Carte de visite", "w": 1050, "h": 600, "cat": "Impression"},
    {"id": "post", "label": "Publication carrée", "w": 1080, "h": 1080, "cat": "Réseaux sociaux"},
    {"id": "portrait", "label": "Publication portrait 4:5", "w": 1080, "h": 1350, "cat": "Réseaux sociaux"},
    {"id": "story", "label": "Story (vertical 9:16)", "w": 1080, "h": 1920, "cat": "Réseaux sociaux"},
    {"id": "banniere", "label": "Bannière de lien partagé", "w": 1200, "h": 630, "cat": "Réseaux sociaux"},
    {"id": "logo", "label": "Logo", "w": 800, "h": 800, "cat": "Identité"},
]
PRESET = {p["id"]: p for p in PRESETS}
AUTO = "auto"   # format laissé à Seydam : choisi d'après la première demande, le cadre a la taille d'un écran web en attendant

# famille → (pile CSS, facteur de largeur par rapport à Arial)
FONTS = {
    "Inter": ("Inter, 'Segoe UI', system-ui, -apple-system, Roboto, Arial, sans-serif", 1.04),
    "Poppins": ("Poppins, 'Segoe UI', Arial, sans-serif", 1.12),
    "Segoe UI": ("'Segoe UI', system-ui, Arial, sans-serif", 1.0),
    "Arial": ("Arial, Helvetica, sans-serif", 1.0),
    "Verdana": ("Verdana, Geneva, sans-serif", 1.18),
    "Trebuchet MS": ("'Trebuchet MS', Arial, sans-serif", 0.98),
    "Georgia": ("Georgia, 'Times New Roman', serif", 1.06),
    "Times New Roman": ("'Times New Roman', Times, serif", 0.9),
    "Courier New": ("'Courier New', Courier, monospace", 1.0),
    "Impact": ("Impact, 'Arial Narrow', sans-serif", 0.86),
    "Caveat": ("Caveat, 'Segoe Script', cursive", 0.78),
}
EMBEDDED = {"Poppins": [("Poppins-Bold.woff2", "700"), ("Poppins-ExtraBold.woff2", "800")], "Caveat": [("Caveat.woff2", "400 700")]}

# Icônes au trait, dessinées pour Seydam (grille 24 × 24, trait 2) : aucune bibliothèque tierce.
ICONS = {
    "home": "M3 11l9-7 9 7M5 9.5V20h14V9.5M10 20v-6h4v6",
    "user": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.6-6 8-6s8 2 8 6",
    "users": "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21c0-4 3-6 7-6s7 2 7 6M16 3.5a4 4 0 0 1 0 7.5M18 15c2.5.6 4 2.5 4 6",
    "star": "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z",
    "heart": "M12 20s-8-4.6-8-10.5A4.5 4.5 0 0 1 12 7a4.5 4.5 0 0 1 8 2.5C20 15.4 12 20 12 20z",
    "search": "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5",
    "menu": "M4 6h16M4 12h16M4 18h16",
    "close": "M6 6l12 12M18 6L6 18",
    "check": "M5 12.5l4.5 4.5L19 7",
    "plus": "M12 5v14M5 12h14",
    "minus": "M5 12h14",
    "arrow-right": "M4 12h15M13 6l6 6-6 6",
    "arrow-left": "M20 12H5M11 6l-6 6 6 6",
    "chevron-right": "M9 5l7 7-7 7",
    "chevron-down": "M5 9l7 7 7-7",
    "phone": "M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A17 17 0 0 1 3 5a2 2 0 0 1 2-2z",
    "mail": "M3 6h18v12H3zM3 7l9 6 9-6",
    "map-pin": "M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12zM12 11.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
    "calendar": "M4 6h16v15H4zM4 10h16M8 3v5M16 3v5",
    "clock": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
    "cart": "M3 4h2l2.4 11h11l2-8H6.5M9 20a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM18 20a1 1 0 1 0 0-2 1 1 0 0 0 0 2z",
    "bag": "M5 8h14l-1 13H6zM9 8V6a3 3 0 0 1 6 0v2",
    "camera": "M4 8h3l2-3h6l2 3h3v11H4zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
    "image": "M3 4h18v16H3zM3 16l5-5 4 4 3-3 6 6M15.5 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z",
    "music": "M9 18V5l11-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM20 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z",
    "play": "M7 4v16l13-8z",
    "settings": "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1",
    "bell": "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4",
    "lock": "M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4",
    "globe": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18",
    "sun": "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5",
    "moon": "M20 14.5A8 8 0 1 1 9.5 4 6.5 6.5 0 0 0 20 14.5z",
    "cloud": "M7 18a4 4 0 0 1-.5-8 6 6 0 0 1 11.5 1.5A3.5 3.5 0 0 1 17.5 18z",
    "leaf": "M5 19C5 10 10 5 20 4c-1 10-6 15-15 15zM5 19l8-8",
    "coffee": "M4 9h13v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zM17 10h1.5a2.5 2.5 0 0 1 0 5H17M8 3v3M12 3v3",
    "wheat": "M12 21V8M12 8c-2-1-3-3-3-5 2 0 3 1.5 3 5zM12 8c2-1 3-3 3-5-2 0-3 1.5-3 5zM12 13c-2.5-.5-4-2-4.5-4.5 2.5 0 4 1.5 4.5 4.5zM12 13c2.5-.5 4-2 4.5-4.5-2.5 0-4 1.5-4.5 4.5zM12 18c-2.5-.5-4-2-4.5-4.5 2.5 0 4 1.5 4.5 4.5zM12 18c2.5-.5 4-2 4.5-4.5-2.5 0-4 1.5-4.5 4.5z",
    "gift": "M4 10h16v11H4zM3 7h18v3H3zM12 7v14M12 7c-1-3-5-4-5-1.5S10 7 12 7zM12 7c1-3 5-4 5-1.5S14 7 12 7z",
    "chat": "M4 5h16v11H9l-5 4z",
    "thumbs-up": "M7 10v10H4V10zM7 10l4-7a2 2 0 0 1 3 2l-1 4h6a2 2 0 0 1 2 2.3l-1.3 7A2 2 0 0 1 17.7 20H7",
    "download": "M12 4v11M7 10l5 5 5-5M4 20h16",
    "share": "M18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 22a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM8.6 13.5l6.8 4M15.4 6.5l-6.8 4",
    "sparkles": "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z",
    "bolt": "M13 2L4 14h7l-1 8 9-12h-7z",
    "shield": "M12 21s8-4 8-10V5l-8-3-8 3v6c0 6 8 10 8 10z",
    "truck": "M2 6h12v10H2zM14 10h4l3 3v3h-7zM6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
    "card": "M2 6h20v13H2zM2 10h20M6 15h4",
    "tag": "M3 12V3h9l9 9-9 9zM7.5 8.5a1 1 0 1 0 0-2 1 1 0 0 0 0 2z",
    "trophy": "M8 4h8v5a4 4 0 0 1-8 0zM8 6H4a4 4 0 0 0 4 4M16 6h4a4 4 0 0 1-4 4M12 13v4M8 21h8M9 17h6v4H9z",
    "rocket": "M12 15l-3-3c1.5-5 5-8.5 11-9-0.5 6-4 9.5-9 11zM9 12l-4 1-2 3 4 1M12 15l-1 4 3 2 1-4M7 17l-3 3",
    "code": "M16 18l6-6-6-6M8 6l-6 6 6 6",
    "chart": "M3 3v18h18M8 17v-5M13 17V8M18 17v-8",
    "pencil": "M16 3l5 5L8 21H3v-5z",
    "eye": "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
    "smile": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8 14s1.5 2.5 4 2.5 4-2.5 4-2.5M9 9.5h.01M15 9.5h.01",
    "quote": "M4 11h5v7H4zM4 11c0-3 1-5 4-6M14 11h5v7h-5zM14 11c0-3 1-5 4-6",
}

# Largeurs des caractères (Arial, en millièmes de cadratin) pour les codes 32 à 126 : la MÊME table est dans design.js.
_W = ([278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10
      + [278, 278, 584, 584, 584, 556, 1015]
      + [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]
      + [278, 278, 278, 469, 556, 333]
      + [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]
      + [334, 260, 334, 584])


def char_w(c: str) -> int:
    o = ord(c)
    if 32 <= o <= 126:
        return _W[o - 32]
    b = unicodedata.normalize("NFD", c)[0]
    if b != c and 32 <= ord(b) <= 126:
        return _W[ord(b) - 32]
    return 1000 if o >= 0x2E80 else 556


def text_width(s: str, size: float, family: str = "Inter", weight: int = 400, spacing: float = 0) -> float:
    if family == "Courier New":
        units = 600 * len(s)
    else:
        units = 0
        for c in s:
            units += char_w(c)
        units *= FONTS.get(family, FONTS["Inter"])[1]
    if weight >= 600:
        units *= 1.06
    return units / 1000 * size + spacing * len(s)


def wrap(n: dict) -> list[str]:
    """Lignes d'un texte coupé à la largeur de sa zone (algorithme identique dans design.js)."""
    t = n.get("text") or ""
    if n.get("transform") == "uppercase":
        t = t.upper()
    size, fam, wt, sp = n.get("fontSize", 16), n.get("fontFamily", "Inter"), n.get("fontWeight", 400), n.get("letterSpacing", 0)
    maxw = n.get("w", 0)
    out = []
    for para in t.split("\n"):
        line = ""
        for word in para.split(" "):
            cand = word if line == "" else line + " " + word
            if line != "" and text_width(cand, size, fam, wt, sp) > maxw + 0.5:
                out.append(line)
                line = word
            else:
                line = cand
        out.append(line)
    return out


def text_height(n: dict) -> float:
    return round(len(wrap(n)) * n.get("fontSize", 16) * n.get("lineHeight", 1.25), 2)


# ── Validation (schéma strict) ────────────────────────────────────────────────
TYPES = {"rect", "ellipse", "line", "text", "image", "icon", "path", "group", "instance"}
SYNONYMS = {"rectangle": "rect", "box": "rect", "shape": "rect", "button": "rect", "circle": "ellipse", "oval": "ellipse",
            "heading": "text", "title": "text", "paragraph": "text", "label": "text", "img": "image", "picture": "image",
            "svg": "path", "vector": "path", "g": "group", "container": "group", "divider": "line"}
NAMED = {"white": "#ffffff", "black": "#000000", "red": "#e53935", "green": "#2e7d32", "blue": "#1e66d0", "yellow": "#fdd835",
         "orange": "#fb8c00", "purple": "#7b1fa2", "pink": "#ec407a", "gray": "#808080", "grey": "#808080", "brown": "#795548",
         "navy": "#1a237e", "teal": "#00897b", "beige": "#f5f0e1", "gold": "#d4a72c", "silver": "#c0c0c0", "cream": "#fbf6ea",
         "transparent": "transparent", "none": "transparent"}
HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
RGB_RE = re.compile(r"^rgba?\(\s*\d{1,3}%?\s*,\s*\d{1,3}%?\s*,\s*\d{1,3}%?\s*(?:,\s*(?:0|1|0?\.\d+|1\.0+)\s*)?\)$")
HSL_RE = re.compile(r"^hsla?\(\s*\d{1,3}(?:\.\d+)?\s*,\s*\d{1,3}(?:\.\d+)?%\s*,\s*\d{1,3}(?:\.\d+)?%\s*(?:,\s*(?:0|1|0?\.\d+)\s*)?\)$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
PATH_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9eE.,+\-\s]{1,20000}$")
DATA_RE = re.compile(r"^data:image/(png|jpeg|jpg|gif|webp|svg\+xml);base64,[A-Za-z0-9+/=\s]+$")
MAX_NODES = 6000
MAX_DEPTH = 10


def nid(prefix: str = "n") -> str:
    return prefix + uuid.uuid4().hex[:9]


def color(v) -> str | None:
    """Couleur CSS acceptée (hex, rgb[a], hsl[a], quelques noms) ou None."""
    if not isinstance(v, str):
        return None
    s = v.strip().lower()
    if s in NAMED:
        return NAMED[s]
    if HEX_RE.match(s) and len(s) in (4, 5):  # #rgb → #rrggbb
        return "#" + "".join(c * 2 for c in s[1:])
    if HEX_RE.match(s) or RGB_RE.match(s) or HSL_RE.match(s):
        return s
    return None


class _Ctx:
    def __init__(self):
        self.issues: list[str] = []
        self.ids: set[str] = set()
        self.count = 0

    def issue(self, where: str, msg: str):
        if len(self.issues) < 200:
            self.issues.append(f"{where} : {msg}")

    def new_id(self, v, prefix="n") -> str:
        if isinstance(v, str) and ID_RE.match(v) and v not in self.ids:
            self.ids.add(v)
            return v
        i = nid(prefix)
        self.ids.add(i)
        return i


def _num(ctx, where, n, key, lo, hi, default, required=False):
    v = n.get(key)
    if v is None:
        if required:
            ctx.issue(where, f"« {key} » manquant")
        return default
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        ctx.issue(where, f"« {key} » n'est pas un nombre")
        return default
    try:
        f = float(str(v).strip().removesuffix("px")) if isinstance(v, str) else float(v)
    except ValueError:
        ctx.issue(where, f"« {key} » n'est pas un nombre")
        return default
    if not math.isfinite(f):
        ctx.issue(where, f"« {key} » n'est pas un nombre fini")
        return default
    if f < lo or f > hi:
        ctx.issue(where, f"« {key} » hors limites ({lo} à {hi}), ramené dans les limites")
        f = min(hi, max(lo, f))
    return round(f, 2)


def _paint(ctx, where, v, key):
    """Remplissage : couleur ou dégradé {type: linear|radial, angle, stops: [{offset, color}]}."""
    if v is None:
        return None
    if isinstance(v, str):
        c = color(v)
        if c is None:
            ctx.issue(where, f"couleur « {key} » invalide ({v[:30]})")
        return None if c == "transparent" else c
    if isinstance(v, dict) and v.get("type") in ("linear", "radial") and isinstance(v.get("stops"), list):
        stops = []
        for s in v["stops"][:8]:
            c = color(s.get("color")) if isinstance(s, dict) else None
            if c:
                off = s.get("offset", 0)
                off = min(1.0, max(0.0, float(off))) if isinstance(off, (int, float)) and not isinstance(off, bool) else 0.0
                stops.append({"offset": round(off, 3), "color": c})
        if len(stops) >= 2:
            g = {"type": v["type"], "stops": stops}
            if v["type"] == "linear":
                a = v.get("angle", 180)
                g["angle"] = round(float(a) % 360, 1) if isinstance(a, (int, float)) and not isinstance(a, bool) else 180
            return g
    ctx.issue(where, f"« {key} » invalide")
    return None


def _str(n, key, limit, default=""):
    v = n.get(key)
    return v[:limit] if isinstance(v, str) else default


def _clean_node(ctx: _Ctx, n, where: str, depth: int, components: set | None) -> dict | None:
    if not isinstance(n, dict):
        ctx.issue(where, "élément qui n'est pas un objet, ignoré")
        return None
    ctx.count += 1
    if ctx.count > MAX_NODES:
        ctx.issue(where, f"plus de {MAX_NODES} éléments, le reste est ignoré")
        return None
    t = n.get("type")
    t = t.lower().strip() if isinstance(t, str) else t
    if t in SYNONYMS:
        ctx.issue(where, f"type « {t} » corrigé en « {SYNONYMS[t]} »")
        t = SYNONYMS[t]
    if t not in TYPES:
        ctx.issue(where, f"type d'élément inconnu « {str(t)[:20]} », ignoré")
        return None
    o = {"id": ctx.new_id(n.get("id")), "type": t}
    where = f"{where} ({t} {o['id']})"
    name = _str(n, "name", 80)
    if name:
        o["name"] = name
    # géométrie : x1/y1/x2/y2 acceptés pour une ligne
    if t == "line" and all(k in n for k in ("x1", "y1", "x2", "y2")):
        try:
            x1, y1, x2, y2 = (float(n[k]) for k in ("x1", "y1", "x2", "y2"))
            n = {**n, "x": min(x1, x2), "y": min(y1, y2), "w": abs(x2 - x1), "h": abs(y2 - y1), "flip": (x2 - x1) * (y2 - y1) < 0}
        except (TypeError, ValueError):
            ctx.issue(where, "coordonnées de ligne invalides")
    o["x"] = _num(ctx, where, n, "x", -100000, 100000, 0)
    o["y"] = _num(ctx, where, n, "y", -100000, 100000, 0)
    need_size = t not in ("text", "group", "line")
    o["w"] = _num(ctx, where, n, "w" if "w" in n else "width", 0, 50000, 100, need_size)
    o["h"] = _num(ctx, where, n, "h" if "h" in n else "height", 0, 50000, 100 if t != "line" else 0, need_size)
    for k, lo, hi in (("rotation", -360, 360), ("opacity", 0, 1)):
        if k in n:
            o[k] = _num(ctx, where, n, k, lo, hi, 0 if k == "rotation" else 1)
    for k in ("hidden", "locked"):
        if n.get(k) is True:
            o[k] = True
    if isinstance(n.get("fillStyle"), str) and ID_RE.match(n["fillStyle"]):
        o["fillStyle"] = n["fillStyle"]
    if isinstance(n.get("link"), str) and re.match(r"^(https?://|mailto:|tel:|#|[\w./-]+$)", n["link"]):
        o["link"] = n["link"][:300]

    if t in ("rect", "ellipse", "path", "text", "image"):
        f = _paint(ctx, where, n.get("fill", n.get("background")), "fill")
        if f is not None:
            o["fill"] = f
    if t in ("rect", "ellipse", "path", "line", "image"):
        s = _paint(ctx, where, n.get("stroke"), "stroke") if isinstance(n.get("stroke"), str) else None
        if s:
            o["stroke"] = s
            o["strokeWidth"] = _num(ctx, where, n, "strokeWidth", 0, 500, 1)
        elif t == "line":
            o["stroke"] = "#1b1a2e"
            o["strokeWidth"] = _num(ctx, where, n, "strokeWidth", 0, 500, 2)
        if t == "line" and n.get("flip") is True:
            o["flip"] = True
        if isinstance(n.get("dash"), (int, float)) and not isinstance(n.get("dash"), bool) and n["dash"] > 0:
            o["dash"] = min(200, float(n["dash"]))
    if t in ("rect", "image"):
        if "radius" in n:
            o["radius"] = _num(ctx, where, n, "radius", 0, 25000, 0)
    if t in ("rect", "ellipse", "image", "text", "group", "path") and isinstance(n.get("shadow"), dict):
        sh = n["shadow"]
        c = color(sh.get("color", "rgba(0,0,0,0.2)"))
        if c:
            o["shadow"] = {"x": _num(ctx, where, sh, "x", -500, 500, 0), "y": _num(ctx, where, sh, "y", -500, 500, 4),
                           "blur": _num(ctx, where, sh, "blur", 0, 500, 12), "color": c}

    if t == "text":
        o["text"] = _str(n, "text", 10000, "") or _str(n, "content", 10000, "")
        if not o["text"]:
            ctx.issue(where, "texte vide")
        if "fill" not in o:
            c = color(n.get("color")) if n.get("color") else None
            o["fill"] = c if c and c != "transparent" else "#1b1a2e"
        o["fontSize"] = _num(ctx, where, n, "fontSize", 1, 2000, 16)
        fw = n.get("fontWeight", 400)
        fw = {"normal": 400, "regular": 400, "medium": 500, "semibold": 600, "bold": 700, "extrabold": 800, "black": 900, "light": 300}.get(
            str(fw).lower(), fw)
        try:
            fw = int(round(float(fw) / 100) * 100)
        except (TypeError, ValueError):
            ctx.issue(where, "« fontWeight » invalide")
            fw = 400
        o["fontWeight"] = min(900, max(100, fw))
        fam = n.get("fontFamily", "Inter")
        fam = fam.split(",")[0].strip().strip("'\"") if isinstance(fam, str) else "Inter"
        match = next((f for f in FONTS if f.lower() == fam.lower()), None)
        if not match:
            ctx.issue(where, f"police « {fam[:30]} » non disponible, remplacée par Inter")
        o["fontFamily"] = match or "Inter"
        if n.get("fontStyle") == "italic":
            o["fontStyle"] = "italic"
        al = n.get("align", n.get("textAlign", "left"))
        o["align"] = al if al in ("left", "center", "right") else "left"
        o["lineHeight"] = _num(ctx, where, n, "lineHeight", 0.6, 4, 1.25)
        if "letterSpacing" in n:
            o["letterSpacing"] = _num(ctx, where, n, "letterSpacing", -50, 200, 0)
        if n.get("transform") in ("uppercase",):
            o["transform"] = "uppercase"
        if n.get("decoration") in ("underline", "line-through"):
            o["decoration"] = n["decoration"]
        if isinstance(n.get("textStyle"), str) and ID_RE.match(n["textStyle"]):
            o["textStyle"] = n["textStyle"]
        if "w" not in n and "width" not in n:  # zone ajustée au texte
            o["w"] = round(max(text_width(line, o["fontSize"], o["fontFamily"], o["fontWeight"], o.get("letterSpacing", 0))
                               for line in (o["text"].upper() if o.get("transform") else o["text"]).split("\n")) + 2, 2)
        if "h" not in n and "height" not in n:
            o["h"] = text_height(o)
    elif t == "image":
        src = n.get("src")
        if isinstance(src, str) and src:
            if DATA_RE.match(src[:200] + ("A" if len(src) > 200 else "")) or (
                    re.match(r"^asset:[\w-]{1,40}$", src) or re.match(r"^(?!.*\.\.)(?![a-zA-Z]+:)[\w./ -]{1,300}\.(png|jpe?g|gif|webp|svg)$", src, re.I)):
                if len(src) > 12_000_000:
                    ctx.issue(where, "image trop lourde (12 Mo au plus), retirée")
                else:
                    o["src"] = src
            else:
                ctx.issue(where, "source d'image refusée (image intégrée ou fichier du projet uniquement)")
        fit = n.get("fit", "cover")
        o["fit"] = fit if fit in ("cover", "contain", "fill") else "cover"
        alt = _str(n, "alt", 300)
        if alt:
            o["alt"] = alt
    elif t == "icon":
        ic = n.get("icon")
        if ic not in ICONS:
            ctx.issue(where, f"icône inconnue « {str(ic)[:20]} », remplacée par « star »")
            ic = "star"
        o["icon"] = ic
        c = color(n.get("color", n.get("fill", "#1b1a2e")))
        o["color"] = c if c and c != "transparent" else "#1b1a2e"
        o["strokeWidth"] = _num(ctx, where, n, "strokeWidth", 0.5, 6, 2)
    elif t == "path":
        d = n.get("d")
        if not isinstance(d, str) or not PATH_RE.match(d):
            ctx.issue(where, "tracé « d » invalide, élément ignoré")
            return None
        o["d"] = " ".join(d.split())
        o["vx"] = _num(ctx, where, n, "vx", -1e6, 1e6, 0)
        o["vy"] = _num(ctx, where, n, "vy", -1e6, 1e6, 0)
        o["vw"] = _num(ctx, where, n, "vw", 0.001, 1e6, o["w"] or 100)
        o["vh"] = _num(ctx, where, n, "vh", 0.001, 1e6, o["h"] or 100)
        if "fill" not in o and "stroke" not in o and n.get("fill") is None:
            o["fill"] = "#1b1a2e"
    elif t == "group":
        if depth >= MAX_DEPTH:
            ctx.issue(where, "groupes trop imbriqués, ignoré")
            return None
        kids = [k for k in (_clean_node(ctx, c, f"{where}/{i}", depth + 1, components)
                            for i, c in enumerate(n.get("children") if isinstance(n.get("children"), list) else [])) if k]
        if not kids:
            ctx.issue(where, "groupe vide, ignoré")
            return None
        o["children"] = kids
        o.update(bbox(kids))
    elif t == "instance":
        ref = n.get("ref")
        if components is not None and ref not in components:
            ctx.issue(where, f"composant « {str(ref)[:30]} » introuvable, instance ignorée")
            return None
        o["ref"] = ref
        if isinstance(n.get("overrides"), dict):
            ov = {k: v[:2000] for k, v in n["overrides"].items() if isinstance(k, str) and ID_RE.match(k) and isinstance(v, str)}
            if ov:
                o["overrides"] = ov
    return o


def bbox(nodes: list[dict]) -> dict:
    if not nodes:
        return {"x": 0, "y": 0, "w": 0, "h": 0}
    x0 = min(n["x"] for n in nodes)
    y0 = min(n["y"] for n in nodes)
    x1 = max(n["x"] + n["w"] for n in nodes)
    y1 = max(n["y"] + n["h"] for n in nodes)
    return {"x": round(x0, 2), "y": round(y0, 2), "w": round(x1 - x0, 2), "h": round(y1 - y0, 2)}


def _clean_frame(ctx: _Ctx, f, where: str, components: set | None) -> dict | None:
    if not isinstance(f, dict):
        ctx.issue(where, "cadre qui n'est pas un objet, ignoré")
        return None
    pre = PRESET.get(f.get("preset")) if isinstance(f.get("preset"), str) else None
    o = {"id": ctx.new_id(f.get("id"), "f"), "type": "frame", "name": _str(f, "name", 80) or (pre["label"] if pre else "Cadre")}
    if pre:
        o["preset"] = pre["id"]
    elif f.get("preset") == AUTO:
        o["preset"] = AUTO
    o["x"] = _num(ctx, where, f, "x", -1e6, 1e6, 0)
    o["y"] = _num(ctx, where, f, "y", -1e6, 1e6, 0)
    o["w"] = _num(ctx, where, f, "w" if "w" in f else "width", 1, 20000, pre["w"] if pre else 1440, not pre)
    o["h"] = _num(ctx, where, f, "h" if "h" in f else "height", 1, 20000, pre["h"] if pre else 1024, not pre)
    fill = _paint(ctx, where, f.get("fill", f.get("background", "#ffffff")), "fill")
    o["fill"] = fill if fill is not None else "#ffffff"
    if f.get("clip") is False:
        o["clip"] = False
    kids = f.get("children", f.get("elements", f.get("nodes", [])))
    if not isinstance(kids, list):
        ctx.issue(where, "« children » doit être une liste")
        kids = []
    o["children"] = [k for k in (_clean_node(ctx, c, f"{where}/{i}", 0, components) for i, c in enumerate(kids)) if k]
    return o


def _clean_styles(ctx: _Ctx, s) -> dict:
    s = s if isinstance(s, dict) else {}
    colors, texts = [], []
    for i, c in enumerate(s.get("colors") or [] if isinstance(s.get("colors"), list) else []):
        if isinstance(c, dict) and color(c.get("value")):
            colors.append({"id": ctx.new_id(c.get("id"), "c"), "name": _str(c, "name", 60) or f"Couleur {i + 1}", "value": color(c["value"])})
        else:
            ctx.issue(f"styles.colors/{i}", "style de couleur invalide, ignoré")
    for i, t in enumerate(s.get("texts") or [] if isinstance(s.get("texts"), list) else []):
        if not isinstance(t, dict):
            ctx.issue(f"styles.texts/{i}", "style de texte invalide, ignoré")
            continue
        tmp = _clean_node(ctx, {**t, "type": "text", "text": "Aa", "id": None}, f"styles.texts/{i}", 0, None)
        ctx.count -= 1
        texts.append({"id": ctx.new_id(t.get("id"), "t"), "name": _str(t, "name", 60) or f"Texte {i + 1}",
                      **{k: tmp[k] for k in ("fontFamily", "fontSize", "fontWeight", "lineHeight") if k in tmp},
                      **({"letterSpacing": tmp["letterSpacing"]} if "letterSpacing" in tmp else {})})
    return {"colors": colors[:60], "texts": texts[:40]}


def _clean_project(ctx: _Ctx, p, components) -> dict:
    p = p if isinstance(p, dict) else {}
    brief = p.get("brief") if isinstance(p.get("brief"), dict) else {}
    out = {"stage": p.get("stage") if p.get("stage") in ("brief", "pistes", "iterations") else "brief",
           "brief": {k: v[:2000] for k, v in brief.items() if isinstance(k, str) and re.match(r"^\w{1,30}$", k) and isinstance(v, str)}}
    pistes = []
    for i, pi in enumerate(p.get("pistes") or [] if isinstance(p.get("pistes"), list) else []):
        if not isinstance(pi, dict):
            continue
        fr = [f for f in (_clean_frame(ctx, f, f"piste {i + 1}", components) for f in (pi.get("frames") or [])[:6]) if f]
        if fr:
            pistes.append({"id": ctx.new_id(pi.get("id"), "p"), "name": _str(pi, "name", 80) or f"Piste {i + 1}",
                           "direction": _str(pi, "direction", 300), "message": _str(pi, "message", 1000), "frames": fr})
    out["pistes"] = pistes[:6]
    if isinstance(p.get("chosen"), str) and any(x["id"] == p["chosen"] for x in pistes):
        out["chosen"] = p["chosen"]
    return out


def validate(doc) -> tuple[dict, list[str]]:
    """Nettoie un document : renvoie (document valide, problèmes corrigés ou éléments ignorés)."""
    ctx = _Ctx()
    if not isinstance(doc, dict):
        raise DesignError("Le document de design doit être un objet JSON.")
    comps_in = doc.get("components") if isinstance(doc.get("components"), list) else []
    comp_ids = {c.get("id") for c in comps_in if isinstance(c, dict) and isinstance(c.get("id"), str)}
    comps = []
    for i, c in enumerate(comps_in[:100]):
        if not isinstance(c, dict):
            continue
        kids = [k for k in (_clean_node(ctx, x, f"composant {i + 1}/{j}", 1, set()) for j, x in enumerate(c.get("children") or [])) if k]
        if kids:
            comps.append({"id": ctx.new_id(c.get("id"), "k"), "name": _str(c, "name", 80) or f"Composant {i + 1}",
                          "w": _num(ctx, f"composant {i + 1}", c, "w", 1, 20000, bbox(kids)["w"] or 100),
                          "h": _num(ctx, f"composant {i + 1}", c, "h", 1, 20000, bbox(kids)["h"] or 100), "children": kids})
        else:
            ctx.issue(f"composant {i + 1}", "composant vide, ignoré")
    comp_ids = {c["id"] for c in comps}
    frames_in = doc.get("frames")
    if not isinstance(frames_in, list):
        ctx.issue("document", "« frames » doit être une liste")
        frames_in = []
    frames = [f for f in (_clean_frame(ctx, f, f"cadre {i + 1}", comp_ids) for i, f in enumerate(frames_in[:60])) if f]
    out = {
        "version": VERSION, "id": doc["id"] if isinstance(doc.get("id"), str) and ID_RE.match(doc["id"]) else nid("d"),
        "name": _str(doc, "name", 80) or "Design", "mode": doc.get("mode") if doc.get("mode") in ("projet", "libre") else "libre",
        "frames": frames, "styles": _clean_styles(ctx, doc.get("styles")), "components": comps,
        "project": _clean_project(ctx, doc.get("project"), comp_ids),
        "chat": [{"role": m["role"], "text": m["text"][:4000], "ts": m.get("ts") if isinstance(m.get("ts"), (int, float)) else 0}
                 for m in (doc.get("chat") or [] if isinstance(doc.get("chat"), list) else [])[-60:]
                 if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("text"), str)],
    }
    if isinstance(doc.get("code"), dict):
        out["code"] = {k: v[:300] for k, v in doc["code"].items() if k in ("dir", "file", "updated") and isinstance(v, str)}
    if isinstance(doc.get("created"), (int, float)):
        out["created"] = doc["created"]
    return out, ctx.issues


def check(doc) -> dict:
    """Validation stricte : lève DesignError au premier problème (sert aux tests et aux imports de fichiers)."""
    out, issues = validate(doc)
    if issues:
        raise DesignError("Document de design invalide : " + " ; ".join(issues[:5]) + (" …" if len(issues) > 5 else ""))
    return out


def new_doc(name: str, preset: str = "web", mode: str = "libre") -> dict:
    p = PRESET.get(preset) or PRESET["web"]
    doc = {"name": name or "Design", "mode": mode, "created": time.time(),
           "frames": [{"name": "Cadre" if preset == AUTO else p["label"], "preset": AUTO if preset == AUTO else p["id"], "x": 0, "y": 0, "w": p["w"], "h": p["h"], "fill": "#ffffff", "children": []}],
           "styles": {"colors": [], "texts": []}, "components": [], "project": {"stage": "brief", "brief": {}, "pistes": []}}
    return validate(doc)[0]


# ── Parcours et styles ────────────────────────────────────────────────────────
def walk(nodes: list[dict]):
    for n in nodes:
        yield n
        if n.get("children"):
            yield from walk(n["children"])


def resolve(n: dict, doc: dict) -> dict:
    """Élément avec ses styles partagés appliqués (couleur et typographie)."""
    st = doc.get("styles") or {}
    if n.get("fillStyle"):
        c = next((c["value"] for c in st.get("colors", []) if c["id"] == n["fillStyle"]), None)
        if c:
            n = {**n, "color" if n["type"] == "icon" else "fill": c}
    if n.get("textStyle"):
        t = next((t for t in st.get("texts", []) if t["id"] == n["textStyle"]), None)
        if t:
            n = {**n, **{k: v for k, v in t.items() if k not in ("id", "name")}}
    return n


def expand_instance(n: dict, doc: dict) -> dict | None:
    """Instance de composant → groupe équivalent (copie mise à l'échelle de la cible)."""
    c = next((c for c in doc.get("components", []) if c["id"] == n.get("ref")), None)
    if not c:
        return None
    sx, sy = (n["w"] / c["w"]) if c["w"] else 1, (n["h"] / c["h"]) if c["h"] else 1
    ov = n.get("overrides") or {}

    def tr(k):
        k = copy.deepcopy(k)
        k["id"] = f"{n['id']}-{k['id']}"
        k["x"], k["y"], k["w"], k["h"] = round(n["x"] + k["x"] * sx, 2), round(n["y"] + k["y"] * sy, 2), round(k["w"] * sx, 2), round(k["h"] * sy, 2)
        if k["type"] == "text":
            k["fontSize"] = round(k["fontSize"] * min(sx, sy), 2)
            if ov.get(k["id"].split("-", 1)[1]):
                k["text"] = ov[k["id"].split("-", 1)[1]]
        if k.get("children"):
            k["children"] = [tr(x) for x in k["children"]]
        return k
    return {"id": n["id"], "type": "group", "name": n.get("name") or c["name"], "x": n["x"], "y": n["y"], "w": n["w"], "h": n["h"],
            "children": [tr(k) for k in c["children"]], **({"opacity": n["opacity"]} if "opacity" in n else {})}


# ── Toile → SVG ───────────────────────────────────────────────────────────────
def _a(v) -> str:
    return _html.escape(str(v), quote=True)


def _f(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


class _Defs:
    def __init__(self, prefix: str):
        self.items: list[str] = []
        self.n = 0
        self.p = prefix

    def add(self, body: str, kind: str) -> str:
        self.n += 1
        i = f"{self.p}{kind}{self.n}"
        self.items.append(body.replace("@ID", i))
        return i


def _paint_svg(p, defs: _Defs) -> str:
    if p is None:
        return "none"
    if isinstance(p, str):
        return p
    stops = "".join(f'<stop offset="{_f(s["offset"])}" stop-color="{_a(s["color"])}"/>' for s in p["stops"])
    if p["type"] == "radial":
        body = '<radialGradient id="@ID">' + stops + "</radialGradient>"
    else:
        a = math.radians(p.get("angle", 180))
        dx, dy = math.sin(a), -math.cos(a)
        body = (f'<linearGradient id="@ID" x1="{0.5 - dx / 2:.3f}" y1="{0.5 - dy / 2:.3f}" x2="{0.5 + dx / 2:.3f}" y2="{0.5 + dy / 2:.3f}">'
                + stops + "</linearGradient>")
    return f"url(#{defs.add(body, 'g')})"


def _common(n: dict, defs: _Defs) -> str:
    s = ""
    if n.get("opacity", 1) != 1:
        s += f' opacity="{_f(n["opacity"])}"'
    if n.get("rotation"):
        s += f' transform="rotate({_f(n["rotation"])} {_f(n["x"] + n["w"] / 2)} {_f(n["y"] + n["h"] / 2)})"'
    if n.get("shadow"):
        sh = n["shadow"]
        fid = defs.add(f'<filter id="@ID" x="-50%" y="-50%" width="200%" height="200%"><feDropShadow dx="{_f(sh["x"])}" dy="{_f(sh["y"])}" '
                       f'stdDeviation="{_f(sh["blur"] / 2)}" flood-color="{_a(sh["color"])}"/></filter>', "s")
        s += f' filter="url(#{fid})"'
    return s


def text_lines_svg(n: dict, fill: str) -> str:
    fs, lh = n["fontSize"], n.get("lineHeight", 1.25)
    al = n.get("align", "left")
    x = n["x"] + (n["w"] / 2 if al == "center" else n["w"] if al == "right" else 0)
    anchor = {"center": "middle", "right": "end"}.get(al, "start")
    first = n["y"] + (lh * fs - fs) / 2 + fs * 0.8
    attrs = (f'font-family="{_a(FONTS.get(n.get("fontFamily"), FONTS["Inter"])[0])}" font-size="{_f(fs)}" font-weight="{n.get("fontWeight", 400)}"'
             f' fill="{fill}" text-anchor="{anchor}"')
    if n.get("fontStyle") == "italic":
        attrs += ' font-style="italic"'
    if n.get("letterSpacing"):
        attrs += f' letter-spacing="{_f(n["letterSpacing"])}"'
    if n.get("decoration"):
        attrs += f' text-decoration="{n["decoration"]}"'
    spans = "".join(f'<tspan x="{_f(round(x, 2))}" y="{_f(round(first + i * lh * fs, 2))}">{_html.escape(line) or " "}</tspan>'
                    for i, line in enumerate(wrap(n)))
    return f'<text {attrs} xml:space="preserve">{spans}</text>'


def node_svg(n: dict, doc: dict, defs: _Defs) -> str:
    if n.get("hidden"):
        return ""
    if n["type"] == "instance":
        g = expand_instance(n, doc)
        return node_svg(g, doc, defs) if g else ""
    n = resolve(n, doc)
    t, x, y, w, h = n["type"], n["x"], n["y"], n["w"], n["h"]
    c = _common(n, defs)
    fill = _paint_svg(n.get("fill"), defs) if t != "text" else _paint_svg(n.get("fill", "#1b1a2e"), defs)
    stroke = f' stroke="{_a(n["stroke"])}" stroke-width="{_f(n.get("strokeWidth", 1))}"' if n.get("stroke") else ""
    if n.get("dash") and stroke:
        stroke += f' stroke-dasharray="{_f(n["dash"])}"'
    ident = f' data-id="{_a(n["id"])}"'
    if t == "rect":
        r = f' rx="{_f(min(n.get("radius", 0), w / 2, h / 2))}"' if n.get("radius") else ""
        return f'<rect{ident} x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}"{r} fill="{fill}"{stroke}{c}/>'
    if t == "ellipse":
        return f'<ellipse{ident} cx="{_f(x + w / 2)}" cy="{_f(y + h / 2)}" rx="{_f(w / 2)}" ry="{_f(h / 2)}" fill="{fill}"{stroke}{c}/>'
    if t == "line":
        y1, y2 = (y + h, y) if n.get("flip") else (y, y + h)
        return f'<line{ident} x1="{_f(x)}" y1="{_f(y1)}" x2="{_f(x + w)}" y2="{_f(y2)}"{stroke} stroke-linecap="round"{c}/>'
    if t == "text":
        return f'<g{ident}{c}>{text_lines_svg(n, fill)}</g>'
    if t == "icon":
        s = min(w, h) / 24
        return (f'<g{ident}{c}><g transform="translate({_f(x + (w - 24 * s) / 2)} {_f(y + (h - 24 * s) / 2)}) scale({s:.4f})">'
                f'<path d="{ICONS.get(n.get("icon"), ICONS["star"])}" fill="none" stroke="{_a(n.get("color", "#1b1a2e"))}" '
                f'stroke-width="{_f(n.get("strokeWidth", 2))}" stroke-linecap="round" stroke-linejoin="round"/></g></g>')
    if t == "path":
        return (f'<svg{ident} x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}" viewBox="{_f(n["vx"])} {_f(n["vy"])} {_f(n["vw"])} {_f(n["vh"])}" '
                f'preserveAspectRatio="none" overflow="visible"{c}><path d="{_a(n["d"])}" fill="{fill}"{stroke} vector-effect="non-scaling-stroke"/></svg>')
    if t == "image":
        rad = min(n.get("radius", 0), w / 2, h / 2)
        clip = ""
        if rad:
            cid = defs.add(f'<clipPath id="@ID"><rect x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}" rx="{_f(rad)}"/></clipPath>', "c")
            clip = f' clip-path="url(#{cid})"'
        src = n.get("src") or ""
        if src.startswith("data:"):
            par = {"cover": "xMidYMid slice", "contain": "xMidYMid meet", "fill": "none"}[n.get("fit", "cover")]
            body = f'<image href="{_a(src)}" x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}" preserveAspectRatio="{par}"/>'
        else:  # zone d'image vide : gris avec un pictogramme
            s = min(w, h) * 0.25 / 24
            body = (f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}" fill="{fill if n.get("fill") else "#e4e2da"}"/>'
                    f'<g transform="translate({_f(x + w / 2 - 12 * s)} {_f(y + h / 2 - 12 * s)}) scale({s:.4f})"><path d="{ICONS["image"]}" fill="none" '
                    f'stroke="#8e8da3" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></g>')
        out = f'<g{ident}{clip}{c}>{body}</g>'
        if stroke:
            out += f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}" rx="{_f(rad)}" fill="none"{stroke}/>'
        return out
    if t == "group":
        return f'<g{ident}{c}>' + "".join(node_svg(k, doc, defs) for k in n["children"]) + "</g>"
    return ""


def _font_faces(doc: dict, nodes: list[dict]) -> str:
    used = {resolve(n, doc).get("fontFamily") for n in walk(nodes) if n["type"] == "text"}
    out = ""
    for fam in sorted(used & set(EMBEDDED)):
        for file, weight in EMBEDDED[fam]:
            p = FONT_DIR / file
            if p.exists():
                out += (f'@font-face{{font-family:"{fam}";font-weight:{weight};'
                        f'src:url(data:font/woff2;base64,{base64.b64encode(p.read_bytes()).decode()}) format("woff2")}}')
    return out


def to_svg(doc: dict, frame_id: str | None = None, embed_fonts: bool = True) -> str:
    """Un cadre en SVG autonome (coordonnées du cadre, polices embarquées si besoin)."""
    frames = doc.get("frames") or []
    f = next((f for f in frames if f["id"] == frame_id), None) if frame_id else (frames[0] if frames else None)
    if not f:
        raise DesignError("Cadre introuvable.")
    defs = _Defs("d")
    bg = _paint_svg(f.get("fill"), defs)
    body = "".join(node_svg(n, doc, defs) for n in f["children"])
    faces = _font_faces(doc, f["children"]) if embed_fonts else ""
    style = f"<style>{faces}</style>" if faces else ""
    d = f"<defs>{''.join(defs.items)}{style}</defs>" if defs.items or style else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{_f(f["w"])}" height="{_f(f["h"])}" '
            f'viewBox="0 0 {_f(f["w"])} {_f(f["h"])}"><title>{_html.escape(f["name"])}</title>{d}'
            f'<rect width="100%" height="100%" fill="{bg}"/>{body}</svg>')


# ── SVG → éléments ────────────────────────────────────────────────────────────
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _floats(s: str | None) -> list[float]:
    return [float(x) for x in _NUM.findall(s or "")]


def path_bbox(d: str) -> tuple[float, float, float, float] | None:
    """Boîte englobante approchée d'un tracé SVG (points d'extrémité et de contrôle, commandes absolues et relatives)."""
    toks = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    xs, ys = [], []
    cx = cy = sx = sy = 0.0
    cmd, i = None, 0
    arity = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
    while i < len(toks):
        if re.match(r"[A-Za-z]", toks[i]):
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                cx, cy = sx, sy
                continue
        if cmd is None:
            return None
        k = arity[cmd.upper()]
        args = toks[i:i + k]
        if len(args) < k or k == 0:
            break
        try:
            a = [float(v) for v in args]
        except ValueError:
            return None
        i += k
        rel = cmd.islower()
        U = cmd.upper()
        if U == "H":
            cx = cx + a[0] if rel else a[0]
        elif U == "V":
            cy = cy + a[0] if rel else a[0]
        elif U == "A":
            nx, ny = (cx + a[5], cy + a[6]) if rel else (a[5], a[6])
            xs += [cx - a[0], nx + a[0]]
            ys += [cy - a[1], ny + a[1]]
            cx, cy = nx, ny
        else:
            for j in range(0, k, 2):
                px, py = (cx + a[j], cy + a[j + 1]) if rel else (a[j], a[j + 1])
                xs.append(px)
                ys.append(py)
            cx, cy = xs[-1], ys[-1]
            if U == "M":
                sx, sy = cx, cy
                cmd = "l" if rel else "L"
        xs.append(cx)
        ys.append(cy)
    if not xs:
        return None
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def _style_map(el, inherited: dict) -> dict:
    st = dict(inherited)
    for k in ("fill", "stroke", "stroke-width", "opacity", "font-size", "font-family", "font-weight", "text-anchor", "fill-opacity", "font-style"):
        if el.get(k) is not None:
            st[k] = el.get(k)
    for part in (el.get("style") or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            st[k.strip()] = v.strip()
    return st


def _matrix(tr: str | None, m: tuple) -> tuple:
    """Compose une transformation (translate, scale, matrix ; rotation ignorée) : m = (sx, sy, tx, ty)."""
    sx, sy, tx, ty = m
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", tr or ""):
        a = _floats(args)
        if name == "translate" and a:
            tx, ty = tx + sx * a[0], ty + sy * (a[1] if len(a) > 1 else 0)
        elif name == "scale" and a:
            sx, sy = sx * a[0], sy * (a[1] if len(a) > 1 else a[0])
        elif name == "matrix" and len(a) == 6:
            tx, ty = tx + sx * a[4], ty + sy * a[5]
            sx, sy = sx * a[0], sy * a[3]
    return sx, sy, tx, ty


def svg_to_frame(svg: str, name: str = "Import SVG") -> dict:
    """SVG → cadre modifiable (rectangles, cercles, lignes, textes, tracés, images intégrées, groupes)."""
    svg = re.sub(r"<!DOCTYPE[^>]*>", "", svg, flags=re.I)
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as e:
        raise DesignError(f"SVG illisible : {e}") from e
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
        for k in list(el.attrib):
            if "}" in k:
                el.attrib[k.split("}", 1)[1]] = el.attrib.pop(k)
    if root.tag != "svg":
        raise DesignError("Ce n'est pas un SVG.")
    vb = _floats(root.get("viewBox"))
    W = (_floats(root.get("width")) or [vb[2] if len(vb) == 4 else 800])[0]
    H = (_floats(root.get("height")) or [vb[3] if len(vb) == 4 else 600])[0]
    if len(vb) != 4:
        vb = [0, 0, W, H]
    k = W / vb[2] if vb[2] else 1
    base = (k, H / vb[3] if vb[3] else 1, -vb[0] * k, -vb[1] * (H / vb[3] if vb[3] else 1))

    def paint(v, op=None):
        if v is None or v == "none":
            return None
        c = color(v)
        if c and op not in (None, "1") and c.startswith("#") and len(c) == 7:
            try:
                c = c + f"{int(float(op) * 255):02x}"
            except ValueError:
                pass
        return c

    def conv(el, st: dict, m: tuple) -> list[dict]:
        tag = el.tag
        if tag in ("defs", "style", "title", "desc", "metadata", "clipPath", "mask", "linearGradient", "radialGradient", "symbol"):
            return []
        st = _style_map(el, st)
        m = _matrix(el.get("transform"), m)
        sx, sy, tx, ty = m
        X = lambda v: round(tx + sx * v, 2)  # noqa: E731
        Y = lambda v: round(ty + sy * v, 2)  # noqa: E731
        fill = paint(st.get("fill", "#000000"), st.get("fill-opacity"))
        stroke = paint(st.get("stroke"))
        sw = (_floats(st.get("stroke-width")) or [1])[0] * abs(sx)
        base_n = {"fill": fill, **({"stroke": stroke, "strokeWidth": round(sw, 2)} if stroke else {})}
        if st.get("opacity") not in (None, "1"):
            base_n["opacity"] = (_floats(st["opacity"]) or [1])[0]
        g = lambda a, d=0.0: (_floats(el.get(a)) or [d])[0]  # noqa: E731
        if tag in ("g", "a", "svg") and el is not root:
            kids = [n for c in el for n in conv(c, st, m)]
            return [{"type": "group", "name": el.get("id") or "Groupe", "children": kids}] if len(kids) > 1 else kids
        if tag == "rect":
            pw = lambda a, ref: ref * g(a) / 100 if (el.get(a) or "").strip().endswith("%") else g(a)  # noqa: E731
            n = {"type": "rect", "x": X(g("x")), "y": Y(g("y")), "w": round(pw("width", vb[2]) * sx, 2), "h": round(pw("height", vb[3]) * sy, 2), **base_n}
            if g("rx") or g("ry"):
                n["radius"] = round((g("rx") or g("ry")) * sx, 2)
            return [n]
        if tag in ("circle", "ellipse"):
            rx = g("r") if tag == "circle" else g("rx")
            ry = g("r") if tag == "circle" else g("ry")
            return [{"type": "ellipse", "x": X(g("cx") - rx), "y": Y(g("cy") - ry), "w": round(2 * rx * sx, 2), "h": round(2 * ry * sy, 2), **base_n}]
        if tag == "line":
            return [{"type": "line", "x1": X(g("x1")), "y1": Y(g("y1")), "x2": X(g("x2")), "y2": Y(g("y2")),
                     "stroke": stroke or fill or "#000000", "strokeWidth": round(sw, 2)}]
        if tag in ("polygon", "polyline", "path"):
            if tag == "path":
                d = el.get("d") or ""
            else:
                pts = _floats(el.get("points"))
                if len(pts) < 4:
                    return []
                d = "M" + " L".join(f"{pts[i]} {pts[i + 1]}" for i in range(0, len(pts) - 1, 2)) + (" Z" if tag == "polygon" else "")
            if not PATH_RE.match(d or "x"):
                return []
            bb = path_bbox(d)
            if not bb:
                return []
            bx, by, bw, bh = bb
            bw, bh = max(bw, 0.01), max(bh, 0.01)
            if tag == "polyline" and "fill" not in el.attrib:
                base_n["fill"] = None
            return [{"type": "path", "d": d, "vx": bx, "vy": by, "vw": bw, "vh": bh, "x": X(bx), "y": Y(by),
                     "w": round(bw * sx, 2), "h": round(bh * sy, 2), **{k2: v for k2, v in base_n.items() if v is not None}}]
        if tag == "text":
            parts = [(el.text or "").strip()] + [((c.text or "") + (c.tail or "")).strip() for c in el]
            lines = [p for p in parts if p]
            if not lines:
                return []
            fs = (_floats(st.get("font-size")) or [16])[0] * abs(sy)
            fw = st.get("font-weight", "400")
            fw = 700 if fw == "bold" else int((_floats(fw) or [400])[0])
            fam = (st.get("font-family") or "Inter").split(",")[0].strip().strip("'\"")
            fam = next((f for f in FONTS if f.lower() == fam.lower()), "Inter")
            x0 = el.get("x") if el.get("x") is not None else next((c.get("x") for c in el if c.get("x")), "0")
            y0 = el.get("y") if el.get("y") is not None else next((c.get("y") for c in el if c.get("y")), "0")
            tw = max(text_width(line, fs, fam, fw) for line in lines) + 4
            anchor = st.get("text-anchor", "start")
            bx = X((_floats(x0) or [0])[0])
            bx = bx - tw / 2 if anchor == "middle" else bx - tw if anchor == "end" else bx
            lh = 1.25
            top = Y((_floats(y0) or [0])[0]) - fs * 0.8 - (lh * fs - fs) / 2
            return [{"type": "text", "text": "\n".join(lines), "x": round(bx, 2), "y": round(top, 2), "w": round(tw, 2), "fontSize": round(fs, 2),
                     "fontWeight": fw, "fontFamily": fam, "fill": fill or "#000000", "lineHeight": lh,
                     "align": {"middle": "center", "end": "right"}.get(anchor, "left")}]
        if tag == "image":
            href = el.get("href") or ""
            n = {"type": "image", "x": X(g("x")), "y": Y(g("y")), "w": round(g("width") * sx, 2), "h": round(g("height") * sy, 2)}
            if href.startswith("data:image/"):
                n["src"] = href
            return [n]
        return [n for c in el for n in conv(c, st, m)]

    kids = [n for c in root for n in conv(c, _style_map(root, {}), base)]
    fill = "#ffffff"
    if kids and kids[0]["type"] == "rect" and not kids[0].get("radius") and kids[0]["x"] <= 0 and kids[0]["y"] <= 0 \
            and kids[0]["w"] >= W - 1 and kids[0]["h"] >= H - 1 and isinstance(kids[0].get("fill"), str):
        fill = kids.pop(0)["fill"]  # fond plein cadre → couleur du cadre
    return {"name": root.findtext("title") or name, "x": 0, "y": 0, "w": round(W, 2), "h": round(H, 2), "fill": fill, "children": kids}


# ── Toile → HTML/CSS responsive ───────────────────────────────────────────────
def slug(s: str, default: str = "design") -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:40] or default


def _css_paint(p) -> str:
    if isinstance(p, str):
        return p
    stops = ", ".join(f"{s['color']} {round(s['offset'] * 100)}%" for s in p["stops"])
    return f"radial-gradient(circle, {stops})" if p["type"] == "radial" else f"linear-gradient({_f(p.get('angle', 180))}deg, {stops})"


def _inside(a: dict, b: dict, tol: float = 1.0) -> bool:
    """b est contenu dans a ?"""
    return (b["x"] >= a["x"] - tol and b["y"] >= a["y"] - tol and b["x"] + b["w"] <= a["x"] + a["w"] + tol
            and b["y"] + b["h"] <= a["y"] + a["h"] + tol)


class _Code:
    def __init__(self, doc: dict, frame: dict, base: str):
        self.doc, self.frame, self.base = doc, frame, base
        self.css: list[str] = []
        self.mobile: list[str] = []
        self.assets: dict[str, bytes] = {}
        self.names: set[str] = set()
        self.h1 = False
        self.fonts: set[str] = set()
        self.color_vars = {c["id"]: f"--{slug(c['name'], 'couleur')}" for c in doc.get("styles", {}).get("colors", [])}

    def cls(self, n: dict) -> str:
        b = slug(n.get("name") or n["type"], n["type"])
        c, i = b, 2
        while c in self.names:
            c, i = f"{b}-{i}", i + 1
        self.names.add(c)
        return c

    def paint(self, n: dict, key: str = "fill") -> str:
        if n.get("fillStyle") in self.color_vars and key in ("fill", "color"):
            return f"var({self.color_vars[n['fillStyle']]})"
        return _css_paint(n[key])

    def rule(self, sel: str, props: dict):
        body = "; ".join(f"{k}: {v}" for k, v in props.items() if v not in (None, ""))
        if body:
            self.css.append(f".{sel} {{ {body}; }}")

    # arbre de contenance : les rectangles, ellipses et images qui en recouvrent d'autres deviennent des conteneurs
    def tree(self, nodes: list[dict]) -> list[dict]:
        items = []
        for n in nodes:
            if n.get("hidden"):
                continue
            if n["type"] == "instance":
                n = expand_instance(n, self.doc) or n
                if n["type"] == "instance":
                    continue
            items.append({"n": resolve(n, self.doc), "kids": []})
        roots = []
        for i, it in enumerate(items):
            parent = None
            for j in range(i - 1, -1, -1):  # derrière lui (z inférieur) et le contient
                c = items[j]
                if c["n"]["type"] in ("rect", "image", "ellipse") and c["n"]["w"] * c["n"]["h"] > it["n"]["w"] * it["n"]["h"] and _inside(c["n"], it["n"]):
                    if parent is None or c["n"]["w"] * c["n"]["h"] < parent["n"]["w"] * parent["n"]["h"]:
                        parent = c
            (parent["kids"] if parent else roots).append(it)
        return roots

    def rows(self, kids: list[dict]) -> list[list[dict]]:
        out, bottom = [], None
        for it in sorted(kids, key=lambda k: (k["n"]["y"], k["n"]["x"])):
            n = it["n"]
            if out and n["y"] < bottom - 2:
                out[-1].append(it)
                bottom = max(bottom, n["y"] + n["h"])
            else:
                out.append([it])
                bottom = n["y"] + n["h"]
        return [sorted(r, key=lambda k: k["n"]["x"]) for r in out]

    @staticmethod
    def columns(row: list[dict]) -> list[list[dict]]:
        """Colonnes d'une rangée : éléments dont les intervalles horizontaux se recouvrent."""
        cols, right = [], None
        for it in sorted(row, key=lambda k: k["n"]["x"]):
            n = it["n"]
            if cols and n["x"] < right - 2:
                cols[-1].append(it)
                right = max(right, n["x"] + n["w"])
            else:
                cols.append([it])
                right = n["x"] + n["w"]
        return cols

    def layout(self, box: dict, kids: list[dict], ind: str) -> tuple[str, dict]:
        """Enfants d'un conteneur en flux : rangées de haut en bas, éléments côte à côte dans une rangée. Renvoie (html, marges internes)."""
        if not kids:
            return "", {}
        bb = bbox([k["n"] for k in kids])
        pad = {"top": max(0, bb["y"] - box["y"]), "left": max(0, bb["x"] - box["x"]),
               "right": max(0, box["x"] + box["w"] - bb["x"] - bb["w"]), "bottom": max(0, box["y"] + box["h"] - bb["y"] - bb["h"])}
        sym = min(pad["left"], pad["right"])
        pad["left"] = pad["right"] = sym
        inner = {"x": box["x"] + sym, "w": max(1, box["w"] - 2 * sym)}
        html, prev_bottom = "", bb["y"]
        for r in self.rows(kids):
            top = min(k["n"]["y"] for k in r)
            mt = max(0, round(top - prev_bottom))
            prev_bottom = max(k["n"]["y"] + k["n"]["h"] for k in r)
            if len(r) == 1:
                n = r[0]["n"]
                cx = n["x"] + n["w"] / 2 - (inner["x"] + inner["w"] / 2)
                place = {}
                if n["w"] < inner["w"] - 4:
                    if abs(cx) < inner["w"] * 0.04:
                        place = {"margin-left": "auto", "margin-right": "auto"}
                    elif abs(n["x"] + n["w"] - inner["x"] - inner["w"]) < 4:
                        place = {"margin-left": "auto"}
                    elif n["x"] - inner["x"] > 2:
                        place = {"margin-left": f"{_f(round((n['x'] - inner['x']) / inner['w'] * 100, 2))}%"}
                html += self.el(r[0], ind, {"margin-top": f"{mt}px" if mt else None, **place}, inner["w"])
            else:
                cols = self.columns(r)
                if len(cols) == 1:  # éléments qui se chevauchent : les uns après les autres
                    for it in r:
                        html += self.el(it, ind, {}, inner["w"])
                    continue
                rc = self.cls({"name": "rangee", "type": "row"})
                boxes = [bbox([k["n"] for k in c]) for c in cols]
                gaps = [boxes[i + 1]["x"] - boxes[i]["x"] - boxes[i]["w"] for i in range(len(boxes) - 1)]
                gap = max(0, round(min(gaps)))
                first = boxes[0]["x"] - inner["x"]
                last = inner["x"] + inner["w"] - boxes[-1]["x"] - boxes[-1]["w"]
                just = "space-between" if first < 4 and last < 4 and max(gaps) - min(gaps) > 4 else "center" if abs(first - last) < 8 and first > 4 else None
                self.rule(rc, {"display": "flex", "flex-wrap": "wrap", "gap": f"{gap}px", "align-items": "flex-start",
                               "justify-content": just, "margin-top": f"{mt}px" if mt else None,
                               "padding-left": f"{_f(round(first / inner['w'] * 100, 2))}%" if first > 4 and not just else None})
                self.mobile.append(f".{rc} {{ flex-direction: column; align-items: stretch; padding-left: 0; }}")
                body = ""
                for c, cb in zip(cols, boxes):
                    off = round(cb["y"] - top)
                    place = {"margin-top": f"{off}px" if off else None, "flex": f"0 1 {_f(round(cb['w'] / inner['w'] * 100, 2))}%"}
                    if len(c) == 1:
                        body += self.el(c[0], ind + "  ", place, inner["w"], in_row=True)
                    else:  # colonne d'éléments empilés
                        cc = self.cls({"name": "colonne", "type": "col"})
                        inner_html, _ = self.layout(cb, c, ind + "    ")
                        self.rule(cc, {**place, "min-width": "0"})
                        body += f'{ind}  <div class="{cc}">\n{inner_html}{ind}  </div>\n'
                html += f'{ind}<div class="{rc}">\n{body}{ind}</div>\n'
        return html, pad

    def text_props(self, n: dict) -> dict:
        fs = n["fontSize"]
        fam = n.get("fontFamily", "Inter")
        self.fonts.add(fam)
        size = f"{_f(fs)}px" if fs < 28 else f"clamp({_f(round(max(20, fs * 0.55)))}px, {_f(round(fs / self.frame['w'] * 100, 2))}vw, {_f(fs)}px)"
        return {"font-family": FONTS.get(fam, FONTS["Inter"])[0], "font-size": size, "font-weight": n.get("fontWeight", 400),
                "font-style": n.get("fontStyle"), "line-height": _f(n.get("lineHeight", 1.25)), "color": self.paint(n),
                "letter-spacing": f"{_f(n['letterSpacing'])}px" if n.get("letterSpacing") else None, "text-transform": n.get("transform"),
                "text-decoration": n.get("decoration"), "text-align": n.get("align") if n.get("align") != "left" else None, "margin": "0"}

    def box_props(self, n: dict) -> dict:
        p = {}
        if n.get("fill") is not None and n["type"] != "text":
            p["background"] = self.paint(n)
        if n.get("stroke"):
            p["border"] = f"{_f(n.get('strokeWidth', 1))}px {'dashed' if n.get('dash') else 'solid'} {n['stroke']}"
        if n.get("radius"):
            p["border-radius"] = f"{_f(n['radius'])}px"
        if n["type"] == "ellipse":
            p["border-radius"] = "50%"
        if n.get("shadow"):
            s = n["shadow"]
            p["box-shadow"] = f"{_f(s['x'])}px {_f(s['y'])}px {_f(s['blur'])}px {s['color']}"
        if n.get("opacity", 1) != 1:
            p["opacity"] = _f(n["opacity"])
        if n.get("rotation"):
            p["transform"] = f"rotate({_f(n['rotation'])}deg)"
        return p

    def asset(self, n: dict) -> str | None:
        src = n.get("src") or ""
        m = re.match(r"^data:image/(png|jpe?g|gif|webp|svg\+xml);base64,(.*)$", src, re.S)
        if m:
            ext = {"svg+xml": "svg", "jpeg": "jpg"}.get(m.group(1), m.group(1))
            name = f"images/{slug(n.get('name') or 'image', 'image')}-{n['id'][-5:]}.{ext}"
            self.assets[name] = base64.b64decode(m.group(2))
            return name
        return src or None

    def el(self, it: dict, ind: str, place: dict, parent_w: float, in_row: bool = False) -> str:
        n, kids = it["n"], it["kids"]
        t, c = n["type"], self.cls(n)
        width = {} if in_row else ({"width": "100%", "max-width": f"{_f(n['w'])}px"} if n["w"] < parent_w - 4 else {})
        data = f' data-d="{_a(n["id"])}"'
        href = n.get("link")
        # bouton : rectangle court qui ne contient qu'un texte
        if t == "rect" and len(kids) == 1 and kids[0]["n"]["type"] == "text" and not kids[0]["kids"] and n["h"] <= 96 and n["w"] <= 520:
            tx = kids[0]["n"]
            lh = tx["fontSize"] * tx.get("lineHeight", 1.25)
            self.rule(c, {**self.box_props(n), **self.text_props(tx), "display": "inline-flex", "align-items": "center", "justify-content": "center",
                          "text-align": "center", "min-height": f"{_f(n['h'])}px", "padding": f"{_f(max(0, round((n['h'] - lh) / 2)))}px 24px",
                          "min-width": f"min(100%, {_f(n['w'])}px)", "text-decoration": "none", "box-sizing": "border-box", **place})
            self.mobile.append(f".{c} {{ width: 100%; }}") if in_row else None
            return f'{ind}<a class="{c}" href="{_a(href or "#")}"{data}>{_html.escape(tx["text"])}</a>\n'
        if t == "text":
            tag = "p"
            fs = n["fontSize"]
            if fs >= 36 and not self.h1:
                tag, self.h1 = "h1", True
            elif fs >= 26:
                tag = "h2"
            elif fs >= 20 and n.get("fontWeight", 400) >= 600:
                tag = "h3"
            self.rule(c, {**self.text_props(n), **width, **place})
            inner = "<br>".join(_html.escape(line) for line in n["text"].split("\n"))
            if href:
                inner = f'<a href="{_a(href)}">{inner}</a>'
            return f'{ind}<{tag} class="{c}"{data}>{inner}</{tag}>\n'
        if t == "image" and not kids:
            src = self.asset(n)
            ar = f"{_f(n['w'])} / {_f(n['h'])}"
            props = {**self.box_props(n), "display": "block", "width": "100%", "max-width": f"{_f(n['w'])}px" if not in_row else None,
                     "aspect-ratio": ar, "object-fit": n.get("fit", "cover") if n.get("fit") != "fill" else "fill", **place}
            props.pop("background", None)
            if not src:
                props["background"] = "#e4e2da"
                self.rule(c, props)
                return f'{ind}<div class="{c}" role="img" aria-label="{_a(n.get("alt") or "Image")}"{data}></div>\n'
            self.rule(c, props)
            return f'{ind}<img class="{c}" src="{_a(src)}" alt="{_a(n.get("alt") or n.get("name") or "")}"{data}>\n'
        if t == "line":
            vertical = n["h"] > n["w"]
            self.rule(c, {"border": "0", ("border-left" if vertical else "border-top"): f"{_f(n.get('strokeWidth', 1))}px {'dashed' if n.get('dash') else 'solid'} {n.get('stroke', '#000')}",
                          "margin": "0", "height": f"{_f(n['h'])}px" if vertical else None, **width, **place})
            return f'{ind}<hr class="{c}"{data}>\n'
        if t in ("icon", "path"):
            vb = "0 0 24 24" if t == "icon" else f"{_f(n['vx'])} {_f(n['vy'])} {_f(n['vw'])} {_f(n['vh'])}"
            inner = (f'<path d="{ICONS.get(n.get("icon"), "")}" fill="none" stroke="{n.get("color", "#1b1a2e")}" stroke-width="{_f(n.get("strokeWidth", 2))}" '
                     f'stroke-linecap="round" stroke-linejoin="round"/>') if t == "icon" else (
                f'<path d="{_a(n["d"])}" fill="{_css_paint(n["fill"]) if isinstance(n.get("fill"), str) else "currentColor"}"'
                + (f' stroke="{n["stroke"]}" stroke-width="{_f(n.get("strokeWidth", 1))}" vector-effect="non-scaling-stroke"' if n.get("stroke") else "") + "/>")
            self.rule(c, {"display": "block", "width": f"{_f(n['w'])}px", "height": f"{_f(n['h'])}px", **place, "flex": "none" if in_row else None})
            par = "" if t == "icon" else ' preserveAspectRatio="none"'
            return f'{ind}<svg class="{c}" viewBox="{vb}"{par} aria-hidden="true"{data}>{inner}</svg>\n'
        # conteneur : rectangle, ellipse, image de fond ou groupe
        props = {**self.box_props(n), **width, **place}
        if t == "image":
            src = self.asset(n)
            props["background"] = f"center / cover no-repeat url('{src}')" if src else "#e4e2da"
        body, pad = self.layout(n, kids if t != "group" else self.tree(n["children"]), ind + "  ")
        if pad:
            props["padding"] = f"{_f(round(pad['top']))}px {_f(round(pad['right'] / n['w'] * 100, 2)) if n['w'] else 0}% {_f(round(pad['bottom']))}px"
        else:
            props["height" if not in_row else "min-height"] = f"{_f(n['h'])}px"
        props["min-height"] = f"{_f(n['h'])}px" if pad else props.get("min-height")
        if t == "ellipse":
            props["aspect-ratio"] = f"{_f(n['w'])} / {_f(n['h'])}"
            props.pop("min-height", None)
        props["box-sizing"] = "border-box"
        tag = "section" if (n["w"] >= self.frame["w"] - 2 and not in_row and kids) else "div"
        self.rule(c, props)
        return f'{ind}<{tag} class="{c}"{data}>\n{body}{ind}</{tag}>\n' if body else f'{ind}<{tag} class="{c}"{data}></{tag}>\n'


def to_code(doc: dict, frame_ids: list[str] | None = None, base: str | None = None) -> dict:
    """Cadres → pages HTML + une feuille CSS partagée + images et polices. Renvoie {"files": {nom: texte|octets}, "pages": [...]}."""
    frames = [f for f in doc.get("frames", []) if not frame_ids or f["id"] in frame_ids]
    if not frames:
        raise DesignError("Aucun cadre à transformer en code.")
    base = slug(base or doc.get("name") or "design")
    css_all = [f"/* {doc.get('name', 'Design')} — généré par l'espace Design de Seydam */",
               "*, *::before, *::after { box-sizing: border-box; }", "body { margin: 0; -webkit-font-smoothing: antialiased; }",
               "img { display: block; max-width: 100%; }", "a { color: inherit; }"]
    vars_ = "; ".join(f"--{slug(c['name'], 'couleur')}: {c['value']}" for c in doc.get("styles", {}).get("colors", []))
    if vars_:
        css_all.insert(1, f":root {{ {vars_}; }}")
    files, pages, fonts, mobile, noms = {}, [], set(), [], {}
    for i, f in enumerate(frames):
        nom = f"{base}.html" if i == 0 else f"{base}-{slug(f['name'], str(i + 1))}.html"
        noms[f["id"]] = nom if nom not in noms.values() else f"{base}-{slug(f['name'], 'page')}-{i + 1}.html"   # deux cadres du même nom : deux pages
    from . import ecrans
    doc = ecrans.pour_code(doc, noms)   # liens entre écrans → liens entre pages
    frames = [f for f in doc["frames"] if f["id"] in noms]
    for i, f in enumerate(frames):
        page = noms[f["id"]]
        g = _Code(doc, f, base)
        root = slug(f["name"], "page")
        g.names.add(root)
        body, pad = g.layout({"x": 0, "y": 0, "w": f["w"], "h": f["h"]}, g.tree(f["children"]), "    ")
        bg = _css_paint(f.get("fill") or "#ffffff")
        css_all.append(f"/* ── {f['name']} ── */")
        css_all.append(f"body.page-{root} {{ background: {bg}; }}")
        css_all.append(f".{root} {{ max-width: {_f(f['w'])}px; min-height: {_f(f['h'])}px; margin: 0 auto; position: relative; "
                       f"padding: {_f(round(pad.get('top', 0)))}px {_f(round(pad.get('left', 0) / f['w'] * 100, 2))}% {_f(round(pad.get('bottom', 0)))}px; }}")
        css_all += g.css
        mobile += g.mobile
        fonts |= g.fonts
        for k, v in g.assets.items():
            files[k] = v
        nav = ""
        html = (f'<!DOCTYPE html>\n<html lang="fr">\n<head>\n  <meta charset="utf-8">\n  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
                f'  <title>{_html.escape(f["name"])}</title>\n  <link rel="stylesheet" href="{base}.css">\n</head>\n'
                f'<body class="page-{root}">\n{nav}  <main class="{root}" data-d="{_a(f["id"])}">\n{body}  </main>\n</body>\n</html>\n')
        files[page] = html
        pages.append({"file": page, "frame": f["id"], "name": f["name"]})
    faces = []
    for fam in sorted(fonts & set(EMBEDDED)):
        for file, weight in EMBEDDED[fam]:
            p = FONT_DIR / file
            if p.exists():
                files[f"fonts/{file}"] = p.read_bytes()
                faces.append(f'@font-face {{ font-family: "{fam}"; src: url("fonts/{file}") format("woff2"); font-weight: {weight}; font-display: swap; }}')
    css_all[1:1] = faces
    if mobile:
        css_all.append("@media (max-width: 720px) {\n  " + "\n  ".join(mobile) + "\n}")
    files[f"{base}.css"] = "\n".join(css_all) + "\n"
    return {"files": files, "pages": pages, "css": f"{base}.css"}


# ── HTML → éléments (sans navigateur, au mieux) ───────────────────────────────
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SKIP_TAGS = {"script", "style", "head", "meta", "link", "noscript", "template", "title", "iframe", "canvas", "video", "audio", "select", "option"}
INLINE = {"span", "strong", "b", "em", "i", "u", "small", "a", "br", "code", "mark", "sup", "sub", "abbr", "time", "label", "s"}
TEXT_TAGS = {"h1": (40, 700), "h2": (32, 700), "h3": (24, 600), "h4": (20, 600), "h5": (17, 600), "h6": (15, 600), "p": (16, 400),
             "li": (16, 400), "blockquote": (18, 400), "figcaption": (14, 400), "small": (13, 400), "button": (16, 600), "a": (16, 400),
             "label": (14, 500), "span": (16, 400), "td": (15, 400), "th": (15, 600), "dt": (16, 600), "dd": (16, 400), "pre": (14, 400)}


class _El:
    __slots__ = ("tag", "attrs", "kids", "text")

    def __init__(self, tag, attrs):
        self.tag, self.attrs, self.kids, self.text = tag, attrs, [], ""


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _El("root", {})
        self.stack = [self.root]
        self.styles: list[str] = []
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        el = _El(tag, {k: (v or "") for k, v in attrs})
        self.stack[-1].kids.append(el)
        if tag == "style":
            self._in_style = True
        if tag not in VOID:
            self.stack.append(el)

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self._in_style:
            self.styles.append(data)
        else:
            self.stack[-1].kids.append(data)


def _css_rules(css: str) -> list[tuple[str, dict]]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)  # les règles pour mobile sont ignorées (largeur de bureau)
    out = []
    for sels, body in re.findall(r"([^{}@]+)\{([^{}]*)\}", css):
        decl = {}
        for part in body.split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                decl[k.strip().lower()] = v.strip()
        for s in sels.split(","):
            s = s.strip()
            if s:
                out.append((s.split()[-1], decl))
    return out


def _px(v: str | None, base: float = 16, ref: float | None = None) -> float | None:
    if not v:
        return None
    m = re.match(r"^\s*(-?[\d.]+)\s*(px|rem|em|%|vw)?", v)
    if not m:
        m2 = re.search(r"(-?[\d.]+)px", v)  # clamp(…, …px) : on prend la dernière valeur en px
        return float(re.findall(r"(-?[\d.]+)px", v)[-1]) if m2 else None
    n, u = float(m.group(1)), m.group(2) or "px"
    if v.strip().startswith(("clamp", "min", "max", "calc")):
        found = re.findall(r"(-?[\d.]+)px", v)
        return float(found[-1]) if found else None
    return n * (base if u in ("rem", "em") else 1) if u != "%" else (n / 100 * ref if ref else None)


def html_to_frame(html: str, width: float = 1440, name: str = "Import HTML") -> dict:
    """Page HTML → cadre modifiable par une mise en page approchée (blocs empilés, rangées flex, styles simples)."""
    p = _Parser()
    p.feed(html)
    rules = _css_rules("\n".join(p.styles))

    def matches(el: _El, sel: str) -> bool:
        m = re.match(r"^([a-z0-9]*)((?:[.#][\w-]+)*)$", sel.lower())
        if not m:
            return sel == "*"
        tag, rest = m.group(1), m.group(2)
        if tag and tag != el.tag:
            return False
        classes = el.attrs.get("class", "").lower().split()
        for kind, name_ in re.findall(r"([.#])([\w-]+)", rest):
            if kind == "." and name_ not in classes:
                return False
            if kind == "#" and el.attrs.get("id", "").lower() != name_:
                return False
        return bool(tag or rest)

    def style(el: _El, inh: dict) -> dict:
        s = {k: v for k, v in inh.items() if k in ("color", "font-family", "font-size", "text-align", "font-weight", "line-height", "text-transform", "letter-spacing")}
        if el.tag in TEXT_TAGS and el.tag not in ("span", "a", "small", "label"):
            s["font-size"], s["font-weight"] = f"{TEXT_TAGS[el.tag][0]}px", str(TEXT_TAGS[el.tag][1])
        if el.tag in ("strong", "b", "th"):
            s["font-weight"] = "700"
        for sel, decl in rules:
            if matches(el, sel):
                s.update(decl)
        for part in el.attrs.get("style", "").split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                s[k.strip().lower()] = v.strip()
        return s

    def bg(s: dict):
        v = s.get("background-color") or s.get("background")
        if not v:
            return None
        if "gradient" in v:
            cols = [c for c in (color(x) for x in re.findall(r"#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)", v)) if c]
            if len(cols) >= 2:
                ang = (_floats(re.search(r"(\d+)deg", v).group(1)) if re.search(r"(\d+)deg", v) else [180])[0]
                return {"type": "linear", "angle": ang, "stops": [{"offset": i / (len(cols) - 1), "color": c} for i, c in enumerate(cols)]}
        c = color(v.split()[0]) or color(v)
        return None if c in (None, "transparent") else c

    def text_of(el) -> str:
        if isinstance(el, str):
            return el
        if el.tag in SKIP_TAGS:
            return ""
        if el.tag == "br":
            return "\n"
        return "".join(text_of(k) for k in el.kids)

    def is_textual(el: _El) -> bool:
        return all(isinstance(k, str) or (k.tag in INLINE and is_textual(k)) for k in el.kids)

    nodes: list[dict] = []

    def pad4(s: dict, w: float) -> list[float]:
        v = s.get("padding")
        vals = [(_px(x, 16, w) or 0) for x in v.split()] if v else [0]
        if len(vals) == 1:
            out = vals * 4
        elif len(vals) == 2:
            out = [vals[0], vals[1], vals[0], vals[1]]
        elif len(vals) == 3:
            out = [vals[0], vals[1], vals[2], vals[1]]
        else:
            out = vals[:4]
        for i, k in enumerate(("top", "right", "bottom", "left")):
            if s.get(f"padding-{k}"):
                out[i] = _px(s[f"padding-{k}"], 16, w) or 0
        return out

    def lay(el: _El, x: float, y: float, w: float, inh: dict) -> float:
        """Place un élément ; renvoie sa hauteur."""
        if isinstance(el, str):
            return 0
        if el.tag in SKIP_TAGS or el.attrs.get("hidden") is not None or "display:none" in el.attrs.get("style", "").replace(" ", ""):
            return 0
        s = style(el, inh)
        if s.get("display") == "none":
            return 0
        fs = _px(s.get("font-size"), 16) or 16
        mw = _px(s.get("max-width"), fs, w) or _px(s.get("width"), fs, w)
        if mw and mw < w:
            if s.get("margin", "").endswith("auto") or s.get("margin-left") == "auto" or "auto" in s.get("margin", ""):
                x += (w - mw) / 2
            w = mw
        mt = _px(s.get("margin-top"), fs) or (_px((s.get("margin") or "").split()[0], fs) if s.get("margin") else None) or 0
        if el.tag in TEXT_TAGS and el.tag not in ("span", "a", "small", "label", "li", "td", "th") and not s.get("margin-top") and not s.get("margin"):
            mt = round(fs * 0.4)
        y += max(0, mt)
        pt, pr, pb, pl = pad4(s, w)
        fill = bg(s)
        idx = len(nodes)
        if el.tag == "img":
            iw = _px(el.attrs.get("width")) or min(w, _px(s.get("width"), fs, w) or w)
            ih = _px(el.attrs.get("height")) or _px(s.get("height"), fs) or round(iw * 0.62)
            n = {"type": "image", "x": x, "y": y, "w": iw, "h": ih, "alt": el.attrs.get("alt", "")[:300], "name": el.attrs.get("alt") or "Image"}
            src = el.attrs.get("src", "")
            if src.startswith("data:image/") or re.match(r"^(?!.*\.\.)(?![a-zA-Z]+:)[\w./ -]+\.(png|jpe?g|gif|webp|svg)$", src, re.I):
                n["src"] = src
            if s.get("border-radius"):
                n["radius"] = _px(s["border-radius"], fs, iw) or 0
            nodes.append(n)
            return ih + mt
        if el.tag == "hr":
            nodes.append({"type": "line", "x": x, "y": y + 8, "w": w, "h": 0, "stroke": color(s.get("border-color", "")) or "#d9d8cc", "strokeWidth": 1})
            return 16 + mt
        if el.tag == "svg":
            sz = _px(el.attrs.get("width")) or 24
            nodes.append({"type": "icon", "icon": "star", "x": x, "y": y, "w": sz, "h": _px(el.attrs.get("height")) or sz, "color": color(s.get("color", "")) or "#1b1a2e"})
            return (_px(el.attrs.get("height")) or sz) + mt
        txt = " ".join(text_of(el).replace("\n", "\x00").split()).replace("\x00", "\n").replace(" \n ", "\n").strip()
        button = el.tag == "button" or (el.tag == "a" and (fill or "btn" in el.attrs.get("class", "")))
        if is_textual(el) and txt:
            fw = s.get("font-weight", "400")
            fw = 700 if fw == "bold" else int((_floats(fw) or [400])[0])
            fam = (s.get("font-family") or "Inter").split(",")[0].strip().strip("'\"")
            lh = s.get("line-height")
            lhv = (_floats(lh) or [1.25])[0] if lh and not lh.endswith("px") else ((_px(lh) or fs * 1.25) / fs if lh else 1.25)
            al = s.get("text-align", "left")
            col = color(s.get("color", "")) or "#1b1a2e"
            if button:
                pt, pb = pt or 12, pb or 12
                pl, pr = pl or 24, pr or 24
                tw = text_width(txt, fs, fam if fam in FONTS else "Inter", fw) + 2
                bw, bh = min(w, tw + pl + pr), fs * lhv + pt + pb
                nodes.append({"type": "rect", "name": "Bouton", "x": x, "y": y, "w": bw, "h": bh, "fill": fill or "#1b1a2e",
                              "radius": _px(s.get("border-radius"), fs, bw) or 8})
                nodes.append({"type": "text", "text": txt, "x": x + pl, "y": y + pt, "w": tw, "fontSize": fs, "fontWeight": fw, "fontFamily": fam,
                              "fill": col if fill else "#ffffff", "align": "center", "lineHeight": lhv})
                return bh + mt
            tn = {"type": "text", "text": txt, "x": x + pl, "y": y + pt, "w": max(10, w - pl - pr), "fontSize": fs, "fontWeight": fw, "fontFamily": fam,
                  "fill": col, "align": al if al in ("left", "center", "right") else "left", "lineHeight": round(lhv, 2),
                  "name": el.tag.upper() if el.tag.startswith("h") else None}
            if s.get("text-transform") == "uppercase":
                tn["transform"] = "uppercase"
            clean = _clean_node(_Ctx(), tn, "", 0, None)
            th = text_height(clean) if clean else fs * lhv
            if fill:
                nodes.append({"type": "rect", "x": x, "y": y, "w": w, "h": th + pt + pb, "fill": fill, "radius": _px(s.get("border-radius"), fs, w) or 0})
            nodes.append(tn)
            return th + pt + pb + mt
        # conteneur
        flex = s.get("display") in ("flex", "inline-flex", "grid") and s.get("flex-direction", "row") == "row"
        kids = [k for k in el.kids if not isinstance(k, str) and k.tag not in SKIP_TAGS]
        loose = " ".join("".join(k for k in el.kids if isinstance(k, str)).split())
        cy = y + pt
        cw = w - pl - pr
        gap = _px(s.get("gap") or s.get("column-gap") or "", fs) or (16 if flex else 0)
        if flex and len(kids) > 1:
            cols_ = re.findall(r"repeat\((\d+)", s.get("grid-template-columns", ""))
            per = int(cols_[0]) if cols_ else len(kids)
            colw = (cw - gap * (per - 1)) / per
            row_h = 0
            for i, k in enumerate(kids):
                if i and i % per == 0:
                    cy += row_h + (_px(s.get("row-gap") or s.get("gap") or "", fs) or gap)
                    row_h = 0
                row_h = max(row_h, lay(k, x + pl + (i % per) * (colw + gap), cy, colw, s))
            cy += row_h
        else:
            if loose:
                tn = {"type": "text", "text": loose, "x": x + pl, "y": cy, "w": cw, "fontSize": fs, "fill": color(s.get("color", "")) or "#1b1a2e"}
                nodes.append(tn)
                cy += text_height(_clean_node(_Ctx(), tn, "", 0, None))
            for k in kids:
                cy += lay(k, x + pl, cy, cw, s)
        h = cy - y + pb
        mh = _px(s.get("min-height") or s.get("height"), fs)
        if mh and mh > h and not str(s.get("min-height", "")).endswith("vh"):
            h = mh
        if fill or s.get("border"):
            n = {"type": "rect", "name": el.attrs.get("class", el.tag).split(" ")[0][:40] or el.tag, "x": x, "y": y, "w": w, "h": h}
            if fill:
                n["fill"] = fill
            if s.get("border-radius"):
                n["radius"] = _px(s["border-radius"], fs, w) or 0
            bm = re.match(r"(\d+(?:\.\d+)?)px\s+\w+\s+(\S+)", s.get("border", ""))
            if bm and color(bm.group(2)):
                n["stroke"], n["strokeWidth"] = color(bm.group(2)), float(bm.group(1))
            nodes.insert(idx, n)
        return h + mt

    body = next((e for e in _iter_els(p.root) if e.tag == "body"), p.root)
    bstyle = style(body, {})
    h = lay(body, 0, 0, width, {})
    title = next(("".join(k for k in e.kids if isinstance(k, str)).strip() for e in _iter_els(p.root) if e.tag == "title"), "") or name
    for n in nodes:
        for k in ("x", "y", "w", "h"):
            if isinstance(n.get(k), float):
                n[k] = round(n[k], 2)
        if n.get("name") is None:
            n.pop("name", None)
    return {"name": title[:80], "x": 0, "y": 0, "w": width, "h": round(max(400, h)), "fill": bg(bstyle) or "#ffffff", "children": nodes}


def _iter_els(el):
    yield el
    for k in el.kids:
        if not isinstance(k, str):
            yield from _iter_els(k)


# ── Design par l'IA ───────────────────────────────────────────────────────────
SYSTEM = (
    "Tu es le moteur de design de Seydam. Tu produis des designs structurés au format JSON « toile Seydam », "
    "que l'utilisateur modifiera ensuite à la main.\n"
    "Réponds UNIQUEMENT par un objet JSON valide, sans texte ni balise autour.\n"
    "Format de réponse : {\"message\": \"une ou deux phrases pour l'utilisateur, en français\", \"frames\": [cadre…]}\n"
    "Cadre : {\"name\": \"…\", \"w\": largeur, \"h\": hauteur, \"fill\": \"#rrggbb\", \"children\": [élément…]}\n"
    "Éléments (coordonnées en pixels, depuis le coin haut gauche du cadre ; l'ordre de la liste est l'ordre d'empilement, le premier est au fond) :\n"
    "- rectangle : {\"type\":\"rect\",\"name\":\"…\",\"x\":0,\"y\":0,\"w\":100,\"h\":50,\"fill\":\"#rrggbb\",\"radius\":8,\"stroke\":\"#rrggbb\",\"strokeWidth\":1}\n"
    "- ellipse : {\"type\":\"ellipse\",…mêmes champs que rect}\n"
    "- texte : {\"type\":\"text\",\"x\":…,\"y\":…,\"w\":largeur de la zone (le texte revient à la ligne),\"text\":\"…\",\"fontSize\":48,"
    "\"fontWeight\":700,\"fontFamily\":\"Inter\",\"fill\":\"#rrggbb\",\"align\":\"left|center|right\",\"lineHeight\":1.2}\n"
    "- ligne : {\"type\":\"line\",\"x\":…,\"y\":…,\"w\":…,\"h\":0,\"stroke\":\"#rrggbb\",\"strokeWidth\":2}\n"
    "- icône : {\"type\":\"icon\",\"icon\":\"nom\",\"x\":…,\"y\":…,\"w\":32,\"h\":32,\"color\":\"#rrggbb\"}\n"
    "- zone d'image (l'utilisateur y placera sa photo) : {\"type\":\"image\",\"x\":…,\"y\":…,\"w\":…,\"h\":…,\"alt\":\"ce que montre la photo\",\"radius\":12}\n"
    "- forme libre ou logo : {\"type\":\"path\",\"d\":\"M0 0 L100 0 L50 80 Z\",\"vw\":100,\"vh\":80,\"x\":…,\"y\":…,\"w\":…,\"h\":…,\"fill\":\"#rrggbb\"} "
    "(d est dessiné dans une boîte vw × vh, étirée à w × h)\n"
    "- groupe : {\"type\":\"group\",\"name\":\"…\",\"children\":[…]}\n"
    "fill peut être un dégradé : {\"type\":\"linear\",\"angle\":135,\"stops\":[{\"offset\":0,\"color\":\"#rrggbb\"},{\"offset\":1,\"color\":\"#rrggbb\"}]}\n"
    "Un bouton = un rect court suivi d'un texte centré posé dessus.\n"
    "Polices : {fonts}.\nIcônes : {icons}.\n"
    "Qualité : hiérarchie nette (titre, sous-titre, texte, bouton), marges généreuses (au moins 48 px sur un écran web, 24 px sur mobile), "
    "alignements sur une grille de 8 px, 2 ou 3 couleurs plus des neutres, contraste lisible, vrais textes en français (jamais de lorem ipsum), "
    "noms d'éléments parlants (« Titre », « Bouton principal »…). Les éléments restent dans le cadre. Pas d'image externe : utilise des zones d'image."
)


def system_prompt() -> str:
    return SYSTEM.replace("{fonts}", ", ".join(FONTS)).replace("{icons}", ", ".join(ICONS))


DIRECTIONS = [
    ("Sobre et élégante", "Direction sobre et élégante : beaucoup d'espace, palette neutre avec une seule couleur d'accent, typographie fine et raffinée."),
    ("Audacieuse et colorée", "Direction audacieuse : couleurs franches et contrastées, grands titres très gras, formes géométriques marquées."),
    ("Chaleureuse et artisanale", "Direction chaleureuse : tons doux et naturels, coins arrondis, police à empattements ou manuscrite pour les titres."),
]


def strip_assets(obj, assets: dict):
    """Remplace les images intégrées par « asset:… » avant l'envoi au modèle (économie de jetons), en gardant la correspondance."""
    if isinstance(obj, dict):
        o = {}
        for k, v in obj.items():
            if k == "src" and isinstance(v, str) and v.startswith("data:"):
                key = f"asset:{obj.get('id') or len(assets)}"
                assets[key] = v
                o[k] = key
            else:
                o[k] = strip_assets(v, assets)
        return o
    if isinstance(obj, list):
        return [strip_assets(x, assets) for x in obj]
    return obj


def restore_assets(obj, assets: dict):
    if isinstance(obj, dict):
        o = {k: restore_assets(v, assets) for k, v in obj.items()}
        if isinstance(o.get("src"), str) and o["src"].startswith("asset:"):
            if o["src"] in assets:
                o["src"] = assets[o["src"]]
            else:
                o.pop("src")
        return o
    if isinstance(obj, list):
        return [restore_assets(x, assets) for x in obj]
    return obj


def _repair_json(s: str):
    s = s.strip()
    try:
        return json.loads(s)
    except ValueError:
        pass
    s2 = re.sub(r",\s*([}\]])", r"\1", s)  # virgules finales
    s2 = s2.replace("“", '"').replace("”", '"')
    try:
        return json.loads(s2)
    except ValueError:
        pass
    # sortie tronquée : on referme les crochets et accolades ouverts
    stack, in_str, esc = [], False, False
    for ch in s2:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            stack.pop()
    if stack and not in_str:
        cut = re.sub(r",\s*\"[^\"]*\"?\s*:?\s*[^,{}\[\]]*$", "", s2)
        cut = re.sub(r",\s*$", "", cut)
        for closer in ("".join(reversed(stack)),):
            try:
                return json.loads(cut + closer)
            except ValueError:
                pass
    raise ValueError("JSON illisible")


def parse_output(text: str) -> dict:
    """Sortie du modèle → {"message", "frames"} ou {"message", "nodes"}. Accepte JSON (même entouré de texte ou tronqué), SVG ou HTML."""
    t = re.sub(r"<(think|thought)>.*?</\1>", "", text or "", flags=re.S).strip()
    t = re.sub(r"^.*?</think>", "", t, flags=re.S).strip() if "</think>" in t else t
    fence = re.search(r"```(?:json|svg|html|xml)?\s*\n(.*?)(?:```|$)", t, re.S)
    body = fence.group(1).strip() if fence else t
    i = body.find("{")
    if body.lstrip().startswith("["):
        i = body.find("[")
    if i >= 0 and ("<svg" not in body[:i] and "<html" not in body[:i].lower()):
        try:
            end = max(body.rfind("}"), body.rfind("]"))
            data = _repair_json(body[i:end + 1] if end > i else body[i:])
        except ValueError:
            try:
                data = _repair_json(body[i:])
            except ValueError:
                data = None
        if isinstance(data, list):
            data = {"nodes": data} if data and isinstance(data[0], dict) and data[0].get("type") != "frame" and "children" not in data[0] else {"frames": data}
        if isinstance(data, dict):
            if "frames" not in data and "nodes" not in data:
                if "children" in data:
                    data = {"message": data.pop("message", ""), "frames": [data]}
                elif "frame" in data and isinstance(data["frame"], dict):
                    data["frames"] = [data.pop("frame")]
                elif "elements" in data:
                    data["nodes"] = data.pop("elements")
            if isinstance(data.get("frames"), list) or isinstance(data.get("nodes"), list):
                data["message"] = data.get("message") if isinstance(data.get("message"), str) else ""
                return data
    m = re.search(r"<svg\b.*?</svg>", t, re.S | re.I)
    if m:
        return {"message": "Design converti depuis un SVG.", "frames": [svg_to_frame(m.group(0))]}
    if re.search(r"<(html|body|section|div|header|main)\b", t, re.I):
        return {"message": "Design converti depuis une page HTML.", "frames": [html_to_frame(t)]}
    raise DesignError("la réponse n'est ni du JSON de toile, ni du SVG, ni du HTML")


def compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _place_new(doc: dict, frames: list[dict]) -> None:
    right = max((f["x"] + f["w"] for f in doc.get("frames", [])), default=-120)
    for f in frames:
        f["x"], f["y"] = right + 120, 0
        right = f["x"] + f["w"]


def _find_parent(nodes: list[dict], nid_: str, container=None):
    for i, n in enumerate(nodes):
        if n["id"] == nid_:
            return nodes, i, container
        if n.get("children"):
            r = _find_parent(n["children"], nid_, n)
            if r:
                return r
    return None


def find_frame_of(doc: dict, nid_: str) -> dict | None:
    for f in doc.get("frames", []):
        if f["id"] == nid_ or _find_parent(f["children"], nid_):
            return f
    return None


def merge(doc: dict, result: dict, selection: list[str] | None = None, replace_frames: bool = False) -> tuple[dict, list[str]]:
    """Applique une réponse du modèle au document. Renvoie (document, ids modifiés ou ajoutés)."""
    doc = copy.deepcopy(doc)
    changed: list[str] = []
    frames_by_id = {f["id"]: f for f in doc["frames"]}
    for d in result.get("delete") or []:
        for f in doc["frames"]:
            r = _find_parent(f["children"], d) if isinstance(d, str) else None
            if r:
                r[0].pop(r[1])
    if isinstance(result.get("frames"), list):
        if replace_frames:
            doc["frames"] = []
            frames_by_id = {}
        new = []
        for f in result["frames"]:
            if not isinstance(f, dict):
                continue
            if isinstance(f.get("id"), str) and f["id"] in frames_by_id:
                old = frames_by_id[f["id"]]
                f.setdefault("x", old["x"])
                f.setdefault("y", old["y"])
                doc["frames"][doc["frames"].index(old)] = f
            else:
                f.pop("id", None)
                new.append(f)
            changed.append(f.get("id") or "")
        if new and not replace_frames:
            _place_new(doc, new)
        doc["frames"] += new
    if isinstance(result.get("nodes"), list):
        anchor = None
        for n in result["nodes"]:
            if not isinstance(n, dict):
                continue
            hit = None
            if isinstance(n.get("id"), str):
                for f in doc["frames"]:
                    hit = _find_parent(f["children"], n["id"])
                    if hit:
                        break
            if hit:
                hit[0][hit[1]] = n
                anchor = anchor or hit
                changed.append(n["id"])
            else:
                n.pop("id", None)
                tgt = None
                for s in selection or []:
                    tgt = next((f for f in doc["frames"] if f["id"] == s), None)
                    if tgt:
                        tgt["children"].append(n)
                        break
                    r = next((r for f in doc["frames"] for r in [_find_parent(f["children"], s)] if r), None)
                    if r:
                        r[0].insert(r[1] + 1, n)
                        tgt = r
                        break
                if not tgt:
                    if not doc["frames"]:
                        doc["frames"].append({"name": "Cadre", "w": 1440, "h": 1024, "children": []})
                    doc["frames"][0]["children"].append(n)
    out, issues = validate(doc)
    # ids attribués par la validation aux nouveaux éléments : on compare avec l'ancien document
    before = {n["id"] for f in doc["frames"] for n in walk(f.get("children") or []) if isinstance(n.get("id"), str)} | {f.get("id") for f in doc["frames"]}
    changed = [c for c in changed if c] + [n["id"] for f in out["frames"] for n in walk(f["children"]) if n["id"] not in before] + \
              [f["id"] for f in out["frames"] if f["id"] not in before]
    return out, list(dict.fromkeys(changed))[:500]


def _chat(port, messages: list[dict], max_tokens: int, json_mode: bool = True, timeout: float = 900) -> str:
    """`port` : port du moteur local, ou contexte d'exécution du modèle actif (local ou distant, voir providers.request)."""
    import httpx
    from .providers import request, tls
    body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0.4, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False}}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    import time
    from . import gouvernance, pilotage
    url, headers, body = request(port, body)  # règle de sortie et masquage appliqués (gouvernance)
    t0 = time.monotonic()
    with httpx.Client(timeout=timeout, verify=tls(port)) as c:
        r = c.post(url, json=body, headers=headers)
        if r.status_code == 400 and json_mode:  # moteur sans contrainte JSON : on redemande sans
            return _chat(port, messages, max_tokens, False, timeout)
        r.raise_for_status()
        pilotage.noter(port, r.json(), (time.monotonic() - t0) * 1000, "design")
        return gouvernance.reinjecter(r.json()["choices"][0]["message"].get("content") or "", port, json_echappe=json_mode)


def ask(port: int, user: str, history: list[dict] | None = None, max_tokens: int = 6000, call=None) -> tuple[dict, list[str], int]:
    """Interroge le modèle et lit sa réponse ; une sortie illisible déclenche UNE nouvelle demande avec le motif de l'erreur.
    Renvoie (résultat lu, problèmes, nombre d'essais)."""
    call = call or (lambda msgs: _chat(port, msgs, max_tokens))
    msgs = [{"role": "system", "content": system_prompt()}, *(history or []), {"role": "user", "content": user}]
    last_err = ""
    for attempt in (1, 2):
        out = call(msgs)
        try:
            res = parse_output(out)
            # la sortie doit contenir au moins un élément ou un cadre valide
            probe, issues = validate({"frames": res["frames"]} if res.get("frames") else {"frames": [{"w": 100, "h": 100, "children": res.get("nodes") or []}]})
            if not probe["frames"] or (res.get("nodes") is not None and not probe["frames"][0]["children"] and not res.get("delete")):
                raise DesignError("aucun élément valide dans la réponse")
            return res, issues, attempt
        except DesignError as e:
            last_err = str(e)
            msgs += [{"role": "assistant", "content": (out or "")[:4000]},
                     {"role": "user", "content": f"ERREUR DE FORMAT : {last_err}. Renvoie uniquement l'objet JSON valide au format demandé, sans aucun texte autour."}]
    raise DesignError(f"La réponse du modèle n'a pas pu être lue comme un design ({last_err}), même après une seconde demande. "
                      "La toile n'a pas été modifiée : reformule la consigne ou réessaie.")


def choisir_format(port, prompt: str, call=None) -> dict:
    """Format le mieux adapté à la demande, choisi par le modèle. Une réponse illisible donne l'écran web, modifiable ensuite."""
    call = call or (lambda msgs: _chat(port, msgs, 700))
    q = ("Choisis le format le mieux adapté à ce design :\n" + prompt.strip()[:1500] + "\n\nFormats :\n" +
         "\n".join(f"- {p['id']} : {p['label']}, {p['w']} × {p['h']} px ({p['cat']})" for p in PRESETS) +
         "\n\nUne application se dessine en mobile, un site en web-long ou web, un événement à annoncer en affiche. Réponds par un objet JSON : {\"format\": \"id\"}")
    out = call([{"role": "user", "content": q}]) or ""
    m = re.search(r'"format"\s*:\s*"([\w-]+)"', out)
    return PRESET.get(m[1] if m else "") or PRESET["web"]


def generate_prompt(prompt: str, w: float, h: float, label: str, brief: dict | None = None, direction: str | None = None) -> str:
    s = f"Crée un design : {prompt.strip()}\nFormat du cadre : {label}, {int(w)} × {int(h)} px (w et h du cadre exactement ceux-là)."
    if brief:
        s += "\nBrief :\n" + "\n".join(f"- {k} : {v}" for k, v in brief.items() if v)
    if direction:
        s += f"\n{direction}"
    return s


def edit_prompt(doc: dict, prompt: str, selection: list[str], assets: dict) -> tuple[str, str]:
    """Consigne de retouche : la sélection seule (avec le format du cadre) ou toute la toile. Renvoie (texte, portée)."""
    sel_nodes = []
    for s in selection or []:
        for f in doc["frames"]:
            r = _find_parent(f["children"], s)
            if r:
                sel_nodes.append((f, r[0][r[1]]))
    if sel_nodes:
        f = sel_nodes[0][0]
        payload = strip_assets([n for _, n in sel_nodes], assets)
        return (f"Voici les éléments sélectionnés dans le cadre « {f['name']} » ({int(f['w'])} × {int(f['h'])} px) :\n```json\n{compact({'nodes': payload})}\n```\n"
                f"Consigne de retouche : {prompt.strip()}\n"
                "Renvoie {\"message\": \"…\", \"nodes\": [...]} avec les éléments modifiés en GARDANT leurs « id » ; ajoute des éléments sans id si besoin ; "
                "pour en supprimer, liste leurs id dans \"delete\". Ne renvoie pas les éléments inchangés."), "selection"
    frames = [f for f in doc["frames"] if f["id"] in (selection or [])] or doc["frames"]
    payload = strip_assets([{k: v for k, v in f.items() if k not in ("x", "y")} for f in frames], assets)
    return (f"Voici la toile actuelle :\n```json\n{compact({'frames': payload})}\n```\nConsigne de retouche : {prompt.strip()}\n"
            "Renvoie {\"message\": \"…\", \"frames\": [...]} avec les cadres modifiés complets, en GARDANT les « id » des cadres et des éléments existants."), "doc"
