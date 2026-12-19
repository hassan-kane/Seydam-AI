"""Charte graphique de l'entreprise : couleurs, polices, logo et modèles de document.

On l'importe (modèle PowerPoint ou Word, logo, charte en PDF), on l'ajuste dans Réglages → Charte graphique, puis elle
s'applique seule aux documents créés par Seydam, et sur demande à un document ouvert (opération « charte »).
Rangement : <données>/charte/ (charte.json, logo.png, modele.docx, modele.pptx). Une charte par installation.
"""
from __future__ import annotations

import colorsys
import io
import json
import re
import threading
import zipfile
from collections import Counter
from pathlib import Path

from .config import P
from .documents import DocumentError, _ecrire

MAX = 40_000_000
ROLES = ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6")
DEFAUT = {"dk1": "1F2430", "lt1": "FFFFFF", "dk2": "1F3A5F", "lt2": "F3F5F8", "accent1": "1F5C8B", "accent2": "E08A1E", "accent3": "2E8B6F",
          "accent4": "B5462F", "accent5": "6B5CA5", "accent6": "7A8797"}
# accent1 des thèmes livrés avec Office : ce n'est la charte de personne
STANDARD = {"4F81BD", "4472C4", "5B9BD5", "156082", "0F9ED5"}
HEXA = re.compile(r"^#?([0-9A-Fa-f]{6})$")
POLICE = re.compile(r"^[^\W\d_][\w .&'-]{0,60}$")
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_VERROU = threading.RLock()


def base() -> Path:
    return P.home / "charte"


# ── Couleurs ──────────────────────────────────────────────────────────────────
def _rvb(h: str) -> tuple[int, int, int]:
    return int(h[:2], 16), int(h[2:4], 16), int(h[4:], 16)


def _lum(h: str) -> float:
    v = [(x / 255 / 12.92 if x / 255 <= 0.03928 else ((x / 255 + 0.055) / 1.055) ** 2.4) for x in _rvb(h)]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def contraste(a: str, b: str) -> float:
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def texte_sur(fond: str) -> str:
    """Blanc tant qu'il se lit (grands caractères compris), sinon noir."""
    return "FFFFFF" if contraste(fond, "FFFFFF") >= 3 else "1F2430"


def _hls(h: str):
    return colorsys.rgb_to_hls(*(x / 255 for x in _rvb(h)))


def _hexa(h: float, l: float, s: float) -> str:
    return "".join(f"{round(max(0, min(1, x)) * 255):02X}" for x in colorsys.hls_to_rgb(h % 1, max(0, min(1, l)), max(0, min(1, s))))


def _vive(h: str) -> bool:
    _, l, s = _hls(h)
    return s > 0.18 and 0.08 < l < 0.92


def fonce(h: str, mini: float = 7.0) -> str:
    """La même teinte, assombrie jusqu'à se lire sur du blanc."""
    t, l, s = _hls(h)
    while contraste(h, "FFFFFF") < mini and l > 0.04:
        l -= 0.02
        h = _hexa(t, l, s)
    return h


def palette(couleurs: list[str]) -> dict[str, str]:
    """Thème complet à partir de quelques couleurs de marque, la principale en premier."""
    vives = []
    for c in couleurs:
        c = c.upper()
        if _vive(c) and all(sum(abs(x - y) for x, y in zip(_rvb(c), _rvb(d))) > 40 for d in vives):
            vives.append(c)
    if not vives:
        return dict(DEFAUT)
    sombre = next((c for c in vives if contraste(c, "FFFFFF") >= 8), None)
    claires = [c for c in vives if c != sombre] or vives[:1]
    ac, (t, l, s) = claires[:6], _hls(claires[0])
    s2 = min(0.6, s)                        # complète sobrement : nuances de la couleur principale, gris, puis teintes voisines
    for dt, l2, s3 in ((0, 0.68 if l < 0.5 else 0.28, s2), (0, 0.45, 0.08), (0.07, 0.42, s2), (-0.07, 0.55, s2), (0, 0.2, s2)):
        if len(ac) < 6:
            ac.append(_hexa(t + dt, l2, s3))
    return {"dk1": "1F2430", "lt1": "FFFFFF", "dk2": sombre or fonce(claires[0], 8), "lt2": _hexa(t, 0.96, min(0.35, s)),
            **{f"accent{i + 1}": c for i, c in enumerate(ac)}}


# ── Lecture des fichiers importés ─────────────────────────────────────────────
def _xml(b: bytes):
    from lxml import etree
    return etree.fromstring(b, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))


def _lire(z: zipfile.ZipFile, nom: str) -> bytes:
    i = z.getinfo(nom)
    if i.file_size > MAX:
        raise DocumentError("Fichier trop gros.")
    return z.read(i)


def _theme(z: zipfile.ZipFile, noms: list[str]) -> tuple[dict, str | None, str | None]:
    """Couleurs et polices du premier thème du fichier."""
    n = next(iter(sorted(x for x in noms if re.fullmatch(r"(ppt|word)/theme/theme\d+\.xml", x))), None)
    if not n:
        return {}, None, None
    x, col = _xml(_lire(z, n)), {}
    for r in ROLES:
        e = x.find(f".//{A}clrScheme/{A}{r}")
        for c in (e if e is not None else ()):
            v = c.get("lastClr") or c.get("val") or ""
            if HEXA.match(v):
                col[r] = v.upper()
    pol = [(x.find(f".//{A}{k}/{A}latin")) for k in ("majorFont", "minorFont")]
    t, c = ((e.get("typeface") or None) if e is not None else None for e in pol)
    return col, t, c


def _usage(z: zipfile.ZipFile, noms: list[str]) -> tuple[list[str], list[str]]:
    """Couleurs vives et polices réellement écrites dans le fichier, les plus fréquentes d'abord."""
    col, pol = Counter(), Counter()
    for n in noms:
        if not re.match(r"(ppt/(slides|slideMasters|slideLayouts)|word)/[^/]+\.xml$", n) or z.getinfo(n).file_size > MAX // 4:
            continue
        t = _lire(z, n).decode("utf-8", "replace")
        for a, b, c, d in re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"|w:color w:val="([0-9A-Fa-f]{6})"|w:fill="([0-9A-Fa-f]{6})"|w:color="([0-9A-Fa-f]{6})"', t):
            col[(a or b or c or d).upper()] += 1
        for a, b in re.findall(r'<a:latin typeface="([^"+]+)"|w:ascii="([^"]+)"', t):
            pol[a or b] += 1
    return [c for c, _ in col.most_common(40) if _vive(c)], [p for p, _ in pol.most_common(3) if POLICE.match(p)]


def logo_propre(data: bytes) -> bytes:
    """Image relue et réécrite en PNG, marges transparentes ou blanches coupées, 1200 pixels au plus."""
    from PIL import Image, ImageChops
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > 60_000_000:
            raise DocumentError("Image trop grande.")
        im = im.convert("RGBA")
    except DocumentError:
        raise
    except Exception as e:  # noqa: BLE001 - format inconnu ou fichier abîmé
        raise DocumentError("Image illisible : donne un logo en PNG, JPG ou WebP.") from e
    boite = im.getchannel("A").getbbox()
    if boite:
        im = im.crop(boite)
    fond = Image.new("RGBA", im.size, (255, 255, 255, 255))
    ecart = ImageChops.difference(Image.alpha_composite(fond, im).convert("RGB"), fond.convert("RGB")).getbbox()
    if ecart and im.getchannel("A").getextrema()[0] == 255:
        im = im.crop(ecart)
    im.thumbnail((1200, 1200))
    b = io.BytesIO(); im.save(b, "PNG", optimize=True)
    return b.getvalue()


def couleurs_image(data: bytes) -> list[str]:
    """Couleurs vives dominantes d'un logo."""
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    im.thumbnail((200, 200))
    px = [(r, g, b) for r, g, b, a in im.getdata() if a > 200]
    if not px:
        return []
    u = Image.new("RGB", (len(px), 1)); u.putdata(px)
    q = u.quantize(12, method=Image.Quantize.MEDIANCUT); p = q.getpalette()
    out = []
    for n, i in sorted(q.getcolors(), reverse=True):
        h = "".join(f"{x:02X}" for x in p[i * 3:i * 3 + 3])
        if n >= len(px) * 0.01 and _vive(h):
            out.append(h)
    return out


def _logo_office(z: zipfile.ZipFile, noms: list[str]) -> bytes | None:
    """Image du masque, d'une disposition ou d'un en-tête : presque toujours le logo. Une photo plein cadre n'en est pas un."""
    from PIL import Image
    for motif in (r"ppt/slideMasters/_rels/.+\.rels", r"word/_rels/(header|footer)\d*\.xml\.rels", r"ppt/slideLayouts/_rels/.+\.rels"):
        cand = []
        for n in (x for x in sorted(noms) if re.fullmatch(motif, x)):
            for cible in re.findall(r'Target="(?:\.\./)?(?:/?(?:ppt|word)/)?(media/[^"]+\.(?:png|jpe?g|gif|bmp))"', _lire(z, n).decode("utf-8", "replace"), re.I):
                f = f"{n.split('/')[0]}/{cible}"
                if f in noms and f not in cand:
                    cand.append(f)
        for f in cand:
            d = _lire(z, f)
            try:
                with Image.open(io.BytesIO(d)) as im:
                    if im.width >= 40 and im.height >= 16 and im.width * im.height <= 4_000_000:
                        return logo_propre(d)
            except (OSError, DocumentError, ValueError):
                continue
    return None


def _gabarit(data: bytes, ext: str) -> bytes:
    """Un .potx ou .dotx devient un document ordinaire : seul le type déclaré change."""
    de, vers = ((b"presentationml.template.main+xml", b"presentationml.presentation.main+xml") if ext == ".potx" else
                (b"wordprocessingml.template.main+xml", b"wordprocessingml.document.main+xml"))
    b = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as s:
        for i in z.infolist():
            d = _lire(z, i.filename)
            s.writestr(i, d.replace(de, vers) if i.filename == "[Content_Types].xml" else d)
    return b.getvalue()


def _pdf(data: bytes) -> tuple[list[str], list[str]]:
    """Couleurs écrites dans une charte en PDF (#1F5C8B, RVB 31 92 139) et ses polices."""
    import pypdf
    try:
        r = pypdf.PdfReader(io.BytesIO(data))
        pages = r.pages[:80]
        t = "\n".join(p.extract_text() or "" for p in pages)
        pol = Counter()
        for p in pages:
            for f in ((p.get("/Resources") or {}).get_object().get("/Font") or {}).get_object().values():
                n = re.sub(r"^/?[A-Z]{6}\+|^/", "", str(f.get_object().get("/BaseFont") or ""))
                n = re.split(r"[-,]|(?<=[a-z])(?:MT|PS)", n)[0]
                pol[re.sub(r"(?<=[a-z])(?=[A-Z])", " ", n).strip()] += 1
    except Exception as e:  # noqa: BLE001 - PDF abîmé ou protégé
        raise DocumentError("PDF illisible (abîmé ou protégé par un mot de passe).") from e
    vues = [m.upper() for m in re.findall(r"#\s?([0-9A-Fa-f]{6})\b", t)]
    for a in re.findall(r"\b(?:RVB|RGB)\D{0,8}(\d{1,3})\D{1,5}(\d{1,3})\D{1,5}(\d{1,3})\b", t, re.I):
        if all(int(x) <= 255 for x in a):
            vues.append("".join(f"{int(x):02X}" for x in a))
    return list(dict.fromkeys(vues)), [p for p, _ in pol.most_common(3) if POLICE.match(p)]


# ── Rangement ─────────────────────────────────────────────────────────────────
def lire() -> dict | None:
    """La charte enregistrée, ou None."""
    p = base() / "charte.json"
    try:
        c = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {"nom": str(c.get("nom") or ""), "couleurs": {**DEFAUT, **{k: v for k, v in (c.get("couleurs") or {}).items() if k in ROLES and HEXA.match(str(v))}},
            "titres": c.get("titres") or None, "textes": c.get("textes") or None, "auto": c.get("auto", True) is not False,
            "logo": (base() / "logo.png").is_file(), "modeles": {e: n for e, n in (c.get("modeles") or {}).items() if (base() / f"modele{e}").is_file()}}


def active() -> dict | None:
    """La charte à appliquer toute seule aux nouveaux documents."""
    c = lire()
    return c if c and c["auto"] else None


def _garder(c: dict) -> dict:
    base().mkdir(parents=True, exist_ok=True)
    _ecrire(base() / "charte.json", json.dumps({k: c[k] for k in ("nom", "couleurs", "titres", "textes", "auto", "modeles")}, ensure_ascii=False, indent=1).encode())
    return lire()


def _vide() -> dict:
    return {"nom": "", "couleurs": dict(DEFAUT), "titres": None, "textes": None, "auto": True, "modeles": {}}


def regler(b: dict) -> dict:
    """Ajustements faits à la main."""
    with _VERROU:
        c = lire() or _vide()
        if "nom" in b:
            c["nom"] = str(b["nom"] or "").strip()[:80]
        for k, v in (b.get("couleurs") or {}).items():
            m = HEXA.match(str(v))
            if k not in ROLES or not m:
                raise DocumentError("Couleur inconnue : écris-la comme #1F5C8B.")
            c["couleurs"][k] = m[1].upper()
        for k in ("titres", "textes"):
            if k in b:
                v = str(b[k] or "").strip()
                if v and not POLICE.match(v):
                    raise DocumentError("Nom de police inconnu.")
                c[k] = v or None
        if "auto" in b:
            c["auto"] = bool(b["auto"])
        return _garder(c)


def importer(nom: str, data: bytes) -> dict:
    """Ajoute un fichier à la charte : modèle Word ou PowerPoint, logo, ou charte en PDF. Renvoie la charte et ce qui a été trouvé."""
    ext, trouve = Path(nom).suffix.lower(), []
    if len(data) > MAX:
        raise DocumentError("Fichier trop gros.")
    with _VERROU:
        neuve = lire() is None
        c = lire() or _vide()
        if neuve:
            c["nom"] = re.sub(r"[_-]+", " ", Path(nom).stem).strip()[:80]
        cols, pol, logo, gabarit = [], [], None, None
        if ext in (".pptx", ".potx", ".docx", ".dotx"):
            fin = ".pptx" if ext in (".pptx", ".potx") else ".docx"
            try:
                if ext in (".potx", ".dotx"):
                    data = _gabarit(data, ext)
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    noms = z.namelist()
                    if len(noms) > 20000 or sum(i.file_size for i in z.infolist()) > 12 * MAX:
                        raise DocumentError("Fichier trop gros.")
                    th, t, x = _theme(z, noms)
                    vues, polices = _usage(z, noms)
                    logo = _logo_office(z, noms)
            except (zipfile.BadZipFile, KeyError, SyntaxError) as e:
                raise DocumentError("Fichier illisible (abîmé ou protégé par un mot de passe).") from e
            from .documents import ouvrir_octets
            ouvrir_octets(fin, data)        # refuse ici un fichier que Seydam ne saurait pas rouvrir
            if len(th) == len(ROLES) and th["accent1"] not in STANDARD:
                c["couleurs"] = th
                trouve.append("couleurs")
                t, x = t, x
            elif vues:
                cols = vues
            pol = [t or x, x or t] if th and th.get("accent1") not in STANDARD else polices[:2]
            gabarit = (fin, data)
        elif ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"):
            logo = logo_propre(data)
            if neuve:
                cols = couleurs_image(logo)
        elif ext == ".pdf":
            cols, pol = _pdf(data)
        else:
            raise DocumentError("Donne un modèle PowerPoint ou Word, un logo (PNG, JPG) ou une charte en PDF.")
        if cols and any(_vive(x) for x in cols):
            c["couleurs"] = palette(cols)
            trouve.append("couleurs")
        pol = [p for p in pol if p and POLICE.match(p)]
        if pol:
            c["titres"], c["textes"] = pol[0], pol[-1]
            trouve.append("polices")
        base().mkdir(parents=True, exist_ok=True)
        if gabarit:
            _ecrire(base() / f"modele{gabarit[0]}", gabarit[1])
            c["modeles"] = {**c["modeles"], gabarit[0]: Path(nom).name[:120]}
            trouve.append("modele")
        if logo and (ext not in (".pptx", ".potx", ".docx", ".dotx") or not (base() / "logo.png").is_file()):
            _ecrire(base() / "logo.png", logo)
            trouve.append("logo")
        if not trouve:
            raise DocumentError("Rien d'utilisable dans ce fichier : ni couleur, ni police, ni logo.")
        return {**_garder(c), "trouve": trouve}


def retirer(quoi: str) -> dict | None:
    """Retire le logo, un modèle, ou toute la charte."""
    import shutil
    with _VERROU:
        if quoi == "tout":
            shutil.rmtree(base(), ignore_errors=True)
            return None
        if quoi not in ("logo", ".docx", ".pptx"):
            raise DocumentError("Élément inconnu.")
        (base() / ("logo.png" if quoi == "logo" else f"modele{quoi}")).unlink(missing_ok=True)
        c = lire()
        return _garder(c) if c else None


def octets_logo() -> bytes | None:
    p = base() / "logo.png"
    return p.read_bytes() if p.is_file() else None


def gabarit(c: dict | None, ext: str) -> bytes | None:
    return (base() / f"modele{ext}").read_bytes() if c and ext in c["modeles"] else None


def pour_outil(c: dict) -> str:
    """Ce que le modèle doit savoir de la charte pour s'en servir."""
    k = c["couleurs"]
    return (f" La charte graphique de l'entreprise{' « ' + c['nom'] + ' »' if c['nom'] else ''} s'applique toute seule (couleurs, polices, logo) : ne choisis ni police ni couleur toi-même. "
            f"Ses couleurs, si on te les demande : principale #{k['accent1']}, sombre #{k['dk2']}, secondaire #{k['accent2']}.")


# ── Word ──────────────────────────────────────────────────────────────────────
def _taille_logo(data: bytes, larg: float, haut: float) -> tuple[float, float]:
    """Dimensions qui tiennent dans la boîte, sans déformer."""
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        k = min(larg / im.width, haut / im.height)
        return im.width * k, im.height * k


def habiller_word(w, c: dict, entetes: bool = True) -> int:
    """Styles, thème, tableaux et logo d'un document Word ouvert (documents.Word)."""
    from docx.shared import Emu
    from . import mise_en_forme as mef
    q, k, d = w.qn, c["couleurs"], w.doc
    for r in d.part.rels.values():
        if r.reltype.endswith("/theme") and not r.is_external:
            r.target_part._blob = _theme_ecrit(r.target_part.blob, c)
    st = {s.name.lower(): s for s in d.styles if s.type == 1}

    def style(nom, police, couleur=None):
        s = st.get(nom)
        if s is None:
            return
        pr = {**({"font": police} if police else {}), **({"color": couleur} if couleur else {})}
        if couleur:                                     # une couleur de thème cacherait la nôtre
            x = s.font._element.find(q("w:rPr"))
            x = x.find(q("w:color")) if x is not None else None
            if x is not None:
                for a in ("w:themeColor", "w:themeShade", "w:themeTint"):
                    x.attrib.pop(q(a), None)
        if pr:
            mef._font(s.font, pr, q)
    style("normal", c["textes"], k["dk1"])
    for n in ("title", "heading 1"):
        style(n, c["titres"] or c["textes"], k["dk2"])
    for n in ("subtitle", *(f"heading {i}" for i in range(2, 10))):
        style(n, c["titres"] or c["textes"], fonce(k["accent1"], 4.5))
    t = st.get("title")
    for b in (t._element.iter(q("w:bottom")) if t is not None else ()):      # filet sous le titre
        b.attrib.pop(q("w:themeColor"), None); b.set(q("w:color"), k["accent2"])
    code = {"courier new", "consolas", "cascadia mono", "cascadia code", "menlo", "monaco", "symbol", "wingdings", "webdings"}
    for e in w.els:                                     # une police ou une couleur posée à la main cacherait la charte
        titre = e.tag == q("w:p") and w._type(e)["type"] == "heading"
        for rp in e.iter(q("w:rPr")):
            x = rp.find(q("w:rFonts"))
            if x is not None and c["textes"] and (x.get(q("w:ascii")) or "").lower() not in code:
                rp.remove(x)
            x = rp.find(q("w:color"))
            if titre and x is not None:
                rp.remove(x)
    if entetes:
        for i, e in w.num.items():
            if e.tag == q("w:tbl") and e.getparent() is not None and w._simple(e):
                mef.appliquer(w, {"op": "format", "ids": [i], "row": 0, "fill": "#" + k["accent1"], "color": "#" + texte_sur(k["accent1"]), "bold": True})
    logo, s = octets_logo(), d.sections[0]
    if logo and not any(x for sec in d.sections for x in sec.header._element.iter(q("w:drawing"), q("w:pict"))):
        h = s.header
        h.is_linked_to_previous = False
        p = h.paragraphs[0] if not h.paragraphs[0].text.strip() else h.add_paragraph()
        la, ha = _taille_logo(logo, 4.5, 1.2)
        p.alignment = 2
        p.add_run().add_picture(io.BytesIO(logo), Emu(int(la * 360000)), Emu(int(ha * 360000)))
    return 1


def _theme_ecrit(blob: bytes, c: dict) -> bytes:
    from lxml import etree
    x = _xml(blob)
    sch = x.find(f".//{A}clrScheme")
    for r, v in {**c["couleurs"], "hlink": fonce(c["couleurs"]["accent1"], 4.5), "folHlink": c["couleurs"]["accent5"]}.items():
        e = sch.find(A + r) if sch is not None else None
        if e is not None:
            for y in list(e):
                e.remove(y)
            etree.SubElement(e, A + "srgbClr").set("val", v)
    for n, p in (("majorFont", c["titres"] or c["textes"]), ("minorFont", c["textes"])):
        e = x.find(f".//{A}{n}/{A}latin")
        if p and e is not None:
            e.attrib.clear(); e.set("typeface", p)
    return etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)


def word(blocs: list[dict], titre: str, c: dict) -> bytes:
    """Nouveau document Word aux couleurs de la charte, dans le modèle de l'entreprise s'il y en a un."""
    from .documents import Word
    g = gabarit(c, ".docx")
    if g:
        w = Word(g)
        fin = w.corps.find(w.qn("w:sectPr"))
        for e in list(w.corps):                         # le contenu d'exemple part ; styles, en-têtes et page restent
            if e is not fin:
                w.corps.remove(e)
        b = io.BytesIO(); w.doc.save(b); w = Word(b.getvalue())
    else:
        w = Word(Word.nouveau([]))
    bl = ([{"type": "heading", "level": 1, "text": titre}] if titre and (g or not blocs) and not (blocs and blocs[0].get("type") == "heading") else []) + list(blocs)
    if titre and not g:
        w.doc.add_heading(titre, 0)
        b = io.BytesIO(); w.doc.save(b); w = Word(b.getvalue())
        bl = list(blocs)
    if bl:
        w.appliquer([{"op": "insert", "after": len(w.els), "blocks": bl}])
    w = Word(w.octets())
    habiller_word(w, c) if not g else _tableaux(w, c)
    return w.octets()


def _tableaux(w, c: dict) -> None:
    """Dans le modèle de l'entreprise, seuls les tableaux sans style reçoivent une ligne d'en-tête colorée."""
    from . import mise_en_forme as mef
    k = c["couleurs"]["accent1"]
    for i, e in w.num.items():
        if e.tag == w.qn("w:tbl"):
            mef.appliquer(w, {"op": "format", "ids": [i], "row": 0, "fill": "#" + k, "color": "#" + texte_sur(k), "bold": True})


# ── PowerPoint ────────────────────────────────────────────────────────────────
def _pose_logo(hote, partie, logo: bytes, x: float, y: float, la: float, ha: float, plaque: bool) -> None:
    """Logo sur un masque ou une disposition (python-pptx n'ajoute d'image qu'aux diapositives). Mesures en EMU."""
    from lxml import etree
    _, rid = partie.get_or_add_image_part(io.BytesIO(logo))
    arbre = hote.shapes._spTree
    nid = max([int(v) for v in arbre.xpath(".//p:cNvPr/@id")] + [1]) + 1
    ns = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
    if plaque:                                          # logo sombre sur fond sombre : une plaque claire le garde lisible
        m = 110000
        arbre.append(etree.fromstring(
            f'<p:sp {ns}><p:nvSpPr><p:cNvPr id="{nid}" name="Plaque logo"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{int(x - m)}" y="{int(y - m)}"/>'
            f'<a:ext cx="{int(la + 2 * m)}" cy="{int(ha + 2 * m)}"/></a:xfrm><a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" fmla="val 12000"/></a:avLst></a:prstGeom>'
            '<a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="fr-FR"/></a:p></p:txBody></p:sp>',
            arbre.getroottree().parser))
        nid += 1
    arbre.append(etree.fromstring(
        f'<p:pic {ns}><p:nvPicPr><p:cNvPr id="{nid}" name="Logo charte"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr userDrawn="1"/></p:nvPicPr>'
        f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr><a:xfrm><a:off x="{int(x)}" y="{int(y)}"/><a:ext cx="{int(la)}" cy="{int(ha)}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>', arbre.getroottree().parser))


def _se_voit(logo: bytes, fond: str) -> bool:
    """Le logo se détache-t-il du fond ? Faux pour une image opaque à fond clair posée sur du sombre (rectangle blanc visible : la plaque l'habille)."""
    from PIL import Image
    im = Image.open(io.BytesIO(logo)).convert("RGBA")
    im.thumbnail((120, 120))
    px = [f"{r:02X}{g:02X}{b:02X}" for r, g, b, a in im.getdata() if a > 160]
    if not px or len(px) > 0.97 * im.width * im.height:
        return False
    return sum(contraste(p, fond) >= 2.5 for p in px) >= 0.85 * len(px)


def habiller_pptx(prs, c: dict, ouvertures: bool = False) -> None:
    """Thème et logo d'une présentation. ouvertures : aussi le logo sur les diapositives pleine couleur du modèle de Seydam."""
    from .presentations import EMU, _q
    for m in prs.slide_masters:
        part = next((r.target_part for r in m.part.rels.values() if r.reltype.endswith("/theme")), None)
        if part is not None:
            part._blob = _theme_ecrit(part.blob, c)
    logo = octets_logo()
    if not logo:
        return
    la, ha = _taille_logo(logo, 3.6 * EMU, 0.95 * EMU)
    for m in prs.slide_masters:
        if next(m._element.iter(_q("p:pic")), None) is None:
            _pose_logo(m, m.part, logo, prs.slide_width - 1.0 * EMU - la, prs.slide_height - 0.55 * EMU - ha, la, ha, False)
    if ouvertures:
        l = prs.slide_layouts[0]
        la, ha = _taille_logo(logo, 7 * EMU, 2 * EMU)
        _pose_logo(l, l.part, logo, 2.45 * EMU, 1.7 * EMU, la, ha, not _se_voit(logo, c["couleurs"]["dk2"]))


def presentation(c: dict):
    """Présentation vide aux couleurs de la charte : le modèle de l'entreprise, sinon celui de Seydam habillé."""
    from pptx import Presentation
    from .presentations_modele import modele
    g = gabarit(c, ".pptx")
    if not g:
        prs = modele(clair=texte_sur(c["couleurs"]["accent1"]) != "FFFFFF")
        habiller_pptx(prs, c, ouvertures=True)
        return prs
    prs = Presentation(io.BytesIO(g))
    ids = prs.slides._sldIdLst
    for s in list(ids):                                 # les diapositives d'exemple partent ; masques et dispositions restent
        prs.part.drop_rel(s.rId)
        ids.remove(s)
    for x in prs.part._element.iter("{http://schemas.microsoft.com/office/powerpoint/2010/main}sectionLst"):
        ext = x.getparent()
        ext.getparent().remove(ext)                     # sections : elles citent des diapositives disparues
        break
    return prs


def recolorer_pptx(w, c: dict) -> int:
    """Applique la charte à une présentation ouverte (presentations.Pptx)."""
    from .presentations import _q
    habiller_pptx(w.prs, c)
    for s in w.prs.slides:
        for e in list(s._element.iter(_q("a:latin"))):
            if not (e.get("typeface") or "").startswith("+") and e.getparent().tag in (_q("a:rPr"), _q("a:defRPr"), _q("a:endParaRPr")):
                e.getparent().remove(e)
    return 1


def exiger() -> dict:
    c = lire()
    if not c:
        raise DocumentError("aucune charte graphique n'est enregistrée (Réglages → Charte graphique)")
    return c
