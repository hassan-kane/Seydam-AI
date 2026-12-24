"""PDF ouverts à côté de la conversation : retouche du texte sur place, annotations, formulaires, signature dessinée, pages.

Ce qui est ajouté (texte, surlignage, note, tracé, image, signature) est une annotation : elle reste déplaçable et
effaçable, ici comme dans un autre lecteur. Le texte d'origine, lui, est vraiment changé dans la page (voir pdf_texte.py).
Un caviardage retire les lettres du fichier : elles ne se retrouvent ni par copier-coller, ni par recherche.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import math
import re
from collections import OrderedDict
from statistics import median

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import ArrayObject, ContentStream, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject

from . import pdf_texte as T
from .documents import DocumentError

N, obj, nombres = NameObject, T.obj, T.nombres
MAX_PAGES = 500
_LUS: OrderedDict[str, tuple] = OrderedDict()        # texte déjà lu d'une page, par empreinte de son contenu
COULEURS = {"yellow": "FFE066", "green": "A8E6A1", "blue": "9FD3FF", "pink": "FFB3D1", "orange": "FFC078", "red": "E03131", "black": "000000", "white": "FFFFFF", "gray": "868E96",
            "jaune": "FFE066", "vert": "A8E6A1", "bleu": "9FD3FF", "rose": "FFB3D1", "rouge": "E03131", "noir": "000000", "blanc": "FFFFFF", "gris": "868E96"}


def couleur(c, defaut: str | None = "000000") -> str | None:
    if c in (None, ""):
        return defaut
    s = str(c).strip().lower().lstrip("#")
    if s == "none":
        return None
    s = COULEURS.get(s, s.upper())
    if re.fullmatch(r"[0-9A-Fa-f]{3}", s):
        s = "".join(x * 2 for x in s)
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", s):
        raise DocumentError(f"couleur inconnue : {c} (écris par exemple #C00000)")
    return s.upper()


def rvb(c: str) -> list:
    return nombres(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _num(x, nom: str, mini=None, maxi=None) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        raise DocumentError(f"{nom} doit être un nombre") from None
    if not math.isfinite(v) or mini is not None and v < mini or maxi is not None and v > maxi:
        raise DocumentError(f"{nom} est hors limites")
    return v


class Pdf:
    def __init__(self, data: bytes):
        try:
            r = PdfReader(io.BytesIO(data), strict=False)
            self._interdit = False
            if r.is_encrypted:
                if not r.decrypt(""):
                    raise DocumentError("Ce PDF est protégé par un mot de passe : enlève-le d'abord dans un lecteur PDF.")
                p = r.user_access_permissions
                self._interdit = p is not None and not p & p.MODIFY
            if not len(r.pages):
                raise DocumentError("Ce PDF n'a aucune page.")
            if len(r.pages) > MAX_PAGES:
                raise DocumentError(f"PDF trop long ({MAX_PAGES} pages max).")
            self.w = PdfWriter(clone_from=r)
        except DocumentError:
            raise
        except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, NotImplementedError) as e:
            raise DocumentError(f"PDF illisible ({type(e).__name__}).") from e
        self._vives: dict[int, T.Page] = {}
        self.trousse = T.Trousse()

    @staticmethod
    def nouveau(pages: int = 1) -> bytes:
        w = PdfWriter()
        for _ in range(pages):
            w.add_blank_page(595.276, 841.89)
        b = io.BytesIO()
        w.write(b)
        return b.getvalue()

    @property
    def pages(self):
        return self.w.pages

    def alertes(self) -> list[str]:
        """Raisons de ne pas modifier ce fichier."""
        out = ["protege"] if self._interdit else []
        if any(c["type"] == "signature" and c["valeur"] for c in self.champs()):
            out.append("signe")
        return out

    # ── Lecture ──
    def _geometrie(self, i: int) -> tuple[list[float], int]:
        p = self.pages[i]
        c = p.cropbox
        return [float(c.left), float(c.bottom), float(c.right), float(c.top)], int(p.rotation or 0) % 360

    def _lire(self, i: int) -> tuple:
        """(blocs en clair, page sans texte ?) ; gardé en mémoire tant que le contenu ne change pas."""
        p = self.pages[i]
        h = hashlib.sha1(repr([list(map(float, p.cropbox))]).encode())
        c = obj(p.get("/Contents"))
        for x in (c if isinstance(c, ArrayObject) else [c] if c is not None else []):
            h.update(obj(x).get_data())
        for k, f in (obj((obj(p.get("/Resources")) or {}).get("/Font")) or {}).items():
            f = obj(f)
            h.update(f"{k}{f.get('/BaseFont')}".encode())
            if hasattr(obj(f.get("/ToUnicode")), "get_data"):
                h.update(obj(f["/ToUnicode"]).get_data())
        cle = h.hexdigest()
        if cle not in _LUS:
            v = self._vive(i)
            g, d = float(p.cropbox.left), float(p.cropbox.right)
            l = []
            for b in v.blocs:
                x = b.l[0].l[0]
                lisible = all(q.police.lisible and q.t != "\ufffd" for li in b.l for q in li.l)
                l.append({"texte": b.texte(), "rect": b.cadre(), "lignes": [T.Bloc([li]).cadre() for li in b.l], "taille": round(b.taille, 1), "angle": b.angle, "v": round(b.l[0].v, 1), "police": x.police.famille,
                          "gras": x.police.gras, "italique": x.police.italique, "couleur": x.coul, "align": b.alignement(g, d), "fixe": "ocr" if x.cache else None if lisible else "police"})
            _LUS[cle] = tuple(l)
            while len(_LUS) > 1500:
                _LUS.popitem(last=False)
        _LUS.move_to_end(cle)
        return _LUS[cle]

    def _vive(self, i: int) -> T.Page:
        if i not in self._vives:
            p = T.Page(self.pages[i], self.w)
            p.blocs = T.blocs(T.lignes(p.lettres))
            self._vives[i] = p
        return self._vives[i]

    def blocs(self) -> list[dict]:
        tous = [(i, b) for i in range(len(self.pages)) for b in self._lire(i)]
        corps = median([b["taille"] for _, b in tous for _ in range(max(1, len(b["texte"]) // 20))]) if tous else 11
        grands = sorted({round(b["taille"]) for _, b in tous if b["taille"] > corps * 1.15}, reverse=True)
        out = []
        for k, (i, b) in enumerate(tous, 1):
            titre = b["taille"] > corps * 1.15 and len(b["texte"]) < 160
            x = {"id": k, "type": "heading" if titre else "bullet" if T.PUCE.match(b["texte"]) else "paragraph", "text": b["texte"], "page": i, **{c: b[c] for c in ("rect", "lignes", "taille", "police", "gras", "italique", "couleur", "align", "angle", "v")}}
            if titre:
                x["level"] = min(3, grands.index(round(b["taille"])) + 1)
            if b["fixe"]:
                x["fixe"] = b["fixe"]
            out.append(x)
        return out

    def vue(self) -> dict:
        """Pages, champs et annotations pour l'affichage (repère du PDF : origine en bas à gauche, en points)."""
        pg = []
        for i in range(len(self.pages)):
            r, rot = self._geometrie(i)
            pg.append({"rect": r, "rot": rot, "texte": bool(self._lire(i))})
        return {"pages": pg, "champs": self.champs(), "notes": self.notes()}

    def _widgets(self):
        for i, p in enumerate(self.pages):
            for a in obj(p.get("/Annots")) or []:
                a = obj(a)
                if isinstance(a, DictionaryObject) and a.get("/Subtype") == "/Widget":
                    yield i, a

    @staticmethod
    def _herite(a, k):
        for _ in range(20):
            if a is None:
                return None
            if a.get(k) is not None:
                return obj(a[k])
            a = obj(a.get("/Parent"))
        return None

    @staticmethod
    def _nom(a) -> str:
        out = []
        for _ in range(20):
            if a is None:
                break
            if a.get("/T") is not None:
                out.append(str(obj(a["/T"])))
            a = obj(a.get("/Parent"))
        return ".".join(reversed(out))

    def champs(self) -> list[dict]:
        out: dict[str, dict] = {}
        for i, a in self._widgets():
            ft, n, ff = self._herite(a, "/FT"), self._nom(a), int(self._herite(a, "/Ff") or 0)
            v = self._herite(a, "/V")
            if ft == "/Btn" and ff & 1 << 16:
                continue
            t = {"/Tx": "texte", "/Ch": "choix", "/Sig": "signature"}.get(str(ft)) or ("radio" if ff & 1 << 15 else "case" if ft == "/Btn" else None)
            if not t or not n:
                continue
            w = {"page": i, "rect": [round(float(obj(x)), 1) for x in obj(a["/Rect"])]}
            if t in ("case", "radio"):
                etats = [k[1:] for k in (obj((obj(a.get("/AP")) or {}).get("/N")) or {}) if k != "/Off"]
                w["etat"] = etats[0] if etats else "Yes"
            c = out.setdefault(n, {"nom": n, "type": t, "valeur": str(v)[1:] if t in ("case", "radio") and v not in (None, "/Off") else "" if t in ("case", "radio") or v is None else True if t == "signature" else
                                   ", ".join(map(str, v)) if isinstance(v, ArrayObject) else str(v), "titre": str(self._herite(a, "/TU") or ""), "fixe": bool(ff & 1), "lignes": bool(ff & 4096), "cadres": []})
            if t == "choix":
                c["options"] = [str(obj(obj(o)[-1]) if isinstance(obj(o), ArrayObject) else obj(o)) for o in self._herite(a, "/Opt") or []]
            c["cadres"].append(w)
        return list(out.values())

    def _annots(self, i: int) -> ArrayObject:
        p = self.pages[i]
        a = obj(p.get("/Annots"))
        if a is None:
            a = ArrayObject()
            p[N("/Annots")] = a
        return a

    def notes(self) -> list[dict]:
        out = []
        for i, p in enumerate(self.pages):
            for k, a in enumerate(obj(p.get("/Annots")) or []):
                a = obj(a)
                if not isinstance(a, DictionaryObject) or a.get("/Subtype") in ("/Widget", "/Link", "/Popup", None) or a.get("/Rect") is None:
                    continue
                r = [float(obj(x)) for x in obj(a["/Rect"])]
                c = obj(a.get("/C"))
                out.append({"page": i, "n": k, "type": str(a["/Subtype"])[1:], "rect": [round(min(r[0], r[2]), 1), round(min(r[1], r[3]), 1), round(max(r[0], r[2]), 1), round(max(r[1], r[3]), 1)],
                            "texte": str(obj(a.get("/Contents")) or "")[:2000], "couleur": T._hex(c, None) if c else None,
                            **({"style": str(obj(a["/SeydamStyle"]))} if a.get("/SeydamStyle") else {})})
        return out

    # ── Modifier ──
    def octets(self) -> bytes:
        b = io.BytesIO()
        self.w.write(b)
        return b.getvalue()

    def appliquer(self, ops: list[dict]) -> int:
        if self.alertes():
            raise DocumentError("ce PDF est en lecture seule (signé ou protégé par son auteur)")
        ops = self._fusionner(ops)
        n, b = 0, self.blocs()               # les numéros visent le document tel qu'il était avant cette série
        self._blocs0 = self._reperes(b)
        self._texte0 = {x["id"]: x for x in b}
        pages = [o for o in ops if o.get("op") in ("delete_pages", "move_page", "insert_page", "append")]
        textes = [o for o in ops if o not in pages]
        self._vus: dict[int, T.Page] = {}
        self._caches: dict[int, list] = {}
        for o in [*textes, *pages]:
            f = getattr(self, "_op_" + re.sub(r"[^a-z_]", "", str(o.get("op") or "")), None)
            if f is None:
                raise DocumentError(f"opération inconnue : {o.get('op')}")
            if o in pages and (self._vus or self._caches):
                self._ranger()
            n += f(o)
        self._ranger()
        for i, p in enumerate(self.pages):      # annotations effacées
            l = obj(p.get("/Annots"))
            if l is not None and any("/SeydamVide" in obj(a) for a in l):
                p[N("/Annots")] = ArrayObject(a for a in l if "/SeydamVide" not in obj(a))
        return n

    @staticmethod
    def _fusionner(ops: list[dict]) -> list[dict]:
        """« Remplace le bloc 3 » puis « mets le bloc 3 en rouge » : une seule réécriture du bloc."""
        rempl = {o["id"]: dict(o) for o in ops if o.get("op") == "replace" and isinstance(o.get("id"), int)}
        out, vus = [], set()
        for o in ops:
            if o.get("op") == "replace" and o.get("id") in rempl:
                if o["id"] not in vus:
                    out.append(rempl[o["id"]])
                vus.add(o["id"])
                continue
            ids = o.get("ids") if isinstance(o.get("ids"), list) else [o.get("id")]
            if o.get("op") == "format" and not o.get("text") and not o.get("all") and any(i in rempl for i in ids):
                for i in ids:
                    if i in rempl:
                        rempl[i].update({k: v for k, v in o.items() if k in ("color", "font", "size", "bold", "italic")})
                ids = [i for i in ids if i not in rempl]
                if ids:
                    out.append({**{k: v for k, v in o.items() if k != "id"}, "ids": ids})
                continue
            out.append(o)
        return out

    @staticmethod
    def _reperes(b):
        out, deb = {}, {}
        for x in b:
            out[x["id"]] = (x["page"], x["id"] - deb.setdefault(x["page"], x["id"]))
        return out

    def _ranger(self):
        self._caviarder()
        for i, p in self._vus.items():
            p.ranger()
            self._vives.pop(i, None)
        self._vus = {}

    def _page(self, o: dict, cle: str = "page") -> int:
        i = int(_num(o.get(cle), cle))
        if not 1 <= i <= len(self.pages):
            raise DocumentError(f"page {i} inconnue (le document a {len(self.pages)} pages)")
        return i - 1

    def _liste(self, x) -> list[int]:
        """« 2-4,7 », 3 ou [1, 2] → indices de pages."""
        if x in (None, "", "all"):
            return list(range(len(self.pages)))
        out = []
        for m in (x if isinstance(x, list) else re.split(r"[,;\s]+", str(x).strip())):
            q = re.fullmatch(r"(\d+)(?:-(\d+))?", str(m).strip())
            if not q:
                raise DocumentError("pages : écris par exemple 2-4,7")
            a, b = int(q[1]), int(q[2] or q[1])
            if not 1 <= a <= b <= len(self.pages):
                raise DocumentError(f"page inconnue : {m} (le document a {len(self.pages)} pages)")
            out += [k - 1 for k in range(a, b + 1) if k - 1 not in out]
        return out

    def _bloc(self, k) -> tuple[int, T.Page, T.Bloc, dict]:
        try:
            i, j = self._blocs0[int(k)]
        except (KeyError, TypeError, ValueError):
            raise DocumentError(f"bloc {k} inconnu") from None
        p = self._vive(i)
        return i, p, p.blocs[j], self._texte0[int(k)]

    def _ids(self, o: dict) -> list[int]:
        l = o.get("ids") if isinstance(o.get("ids"), list) else [o["id"]] if o.get("id") is not None else []
        if o.get("all"):
            l = list(self._texte0)
        if not l:
            raise DocumentError("donne le numéro du bloc (id)")
        return [int(x) for x in l]

    def _recrire(self, k, texte: str | None, style=None) -> int:
        i, p, b, info = self._bloc(k)
        if getattr(b, "fini", False):
            raise DocumentError(f"le bloc {k} est modifié deux fois : fais-le en une seule fois")
        if info.get("fixe"):
            raise DocumentError(f"le bloc {k} ne peut pas être réécrit (" + ("texte d'un document numérisé" if info["fixe"] == "ocr" else "police sans table de lettres") + ") : couvre-le avec une zone blanche puis ajoute un texte")
        ancien = b.texte()
        texte = ancien if texte is None else re.sub(r"[ \t]+", " ", str(texte).replace("\r\n", "\n").replace("\r", "\n")).strip()
        if texte == ancien and style is None:
            return 0
        g, d = float(self.pages[i].cropbox.left), float(self.pages[i].cropbox.right)
        al = b.alignement(g, d)
        lettres = T.styler(b, texte)
        if style:
            lettres = style(lettres)
        # place disponible : celle du bloc ; une seule ligne peut s'étendre jusqu'au texte voisin ou à la marge
        autres = [x for x in p.blocs if x is not b and x.angle == b.angle and not getattr(x, "vide", False)]
        larg, u0 = b.u2 - b.u, b.u
        if b.angle == 0:
            marge = max(18.0, min(min((x.u for x in p.blocs if x.angle == 0), default=g + 36) - g, 72.0))
            haut, bas = b.l[0].v + b.taille, b.l[-1].v - 0.3 * b.taille
            voisins = [x for x in autres if x.l[-1].v - 0.3 * x.taille < haut and x.l[0].v + x.taille * 0.8 > bas]
            lim_d = min([x.u - 0.6 * b.taille for x in voisins if x.u >= b.u2 - 1] + [d - marge])
            lim_g = max([x.u2 + 0.6 * b.taille for x in voisins if x.u2 <= b.u + 1] + [g + marge])
            if len(b.l) == 1 or al == "left" and not voisins:
                if al == "right":
                    u0, larg = min(lim_g, b.u), b.u2 - min(lim_g, b.u)
                elif al == "center":
                    demi = max(larg / 2, min((b.u + b.u2) / 2 - lim_g, lim_d - (b.u + b.u2) / 2))
                    u0, larg = (b.u + b.u2) / 2 - demi, 2 * demi
                else:
                    larg = max(larg, lim_d - b.u) if len(b.l) == 1 else larg
        dessous = [x.l[0].v + 0.8 * x.taille for x in autres if x.l[0].v < b.l[-1].v - 0.2 * b.taille and min(x.u2, u0 + larg) - max(x.u, u0) > 1]
        sol = max(dessous, default=float(self.pages[i].cropbox.bottom) + 18 if b.angle == 0 else b.l[-1].v - 40 * b.taille)
        if texte:
            for ech in (1.0, 0.97, 0.94, 0.91, 0.88):
                ls = T.composer(lettres, larg, self.trousse, ech)
                tmax = max((x[2] for l in ls for x in l), default=b.taille)
                pas = b.pas * ech * max(1.0, tmax / ech / b.taille)
                fin = b.l[0].v - (len(ls) - 1) * pas - 0.2 * tmax
                if len(ls) <= len(b.l) and tmax <= b.taille * 1.02 or fin >= sol - 0.5:
                    break
            else:
                trop = len(texte) - int(len(texte) * len(b.l) / len(ls))
                raise DocumentError(f"le nouveau texte du bloc {k} ne tient pas à sa place dans la page : enlève environ {max(5, trop)} caractères")
        else:
            ls, pas, ech = [], b.pas, 1.0
        # les lignes restées identiques ne sont pas touchées
        garde = set()
        if style is None and ech == 1.0 and al in ("left", "justify"):
            for j, (l, v) in enumerate(zip(ls, b.l)):
                if "".join(x[0] for x in l) == v.texte().strip() and (al == "left" or j < min(len(ls), len(b.l)) - 1):
                    garde.add(j)
        ote = [x for j, v in enumerate(b.l) if j not in garde for x in v.l]
        k0 = p.retirer(ote)
        noms, dessin = {}, []
        for j, l in enumerate(ls):
            if j in garde or not l:
                continue
            w = sum(x[4] for x in l)
            u = u0 + (larg - w if al == "right" else (larg - w) / 2 if al == "center" else 0)
            v = b.l[j].v if j < len(b.l) and len(ls) <= len(b.l) and ech == 1.0 else b.l[0].v - j * pas
            esp = sum(1 for x in l if x[0].isspace())
            vide = b.u2 - b.u - w
            etire = vide / esp if al == "justify" and esp and j < len(ls) - 1 and 0 < vide < 0.35 * larg else 0.0
            dessin += T.dessiner(l, u, v, b.angle, noms, etire)
        if dessin:
            p.inserer(k0, T.nommer(dessin, noms, self._ressources(i), self.w))
        b.fini = True
        b.vide = not texte
        self._vus[i] = p
        return 1

    def _ressources(self, i: int) -> DictionaryObject:
        p = self.pages[i]
        r = obj(p.get("/Resources"))
        if r is None:
            r = DictionaryObject()
        elif "/SeydamPropre" not in getattr(self, "_res", {}).get(i, ()):     # des ressources partagées entre pages ne sont pas changées pour les autres
            r = DictionaryObject(r)
            if obj(r.get("/Font")) is not None:
                r[N("/Font")] = DictionaryObject(obj(r["/Font"]))
        p[N("/Resources")] = r
        self._res = {**getattr(self, "_res", {}), i: ("/SeydamPropre",)}
        return r

    # Texte d'origine
    def _op_replace(self, o):
        n = self._recrire(o.get("id"), str(o.get("text") or ""), self._styleur(o))
        return n

    def _op_delete(self, o):
        return sum(self._recrire(k, "") for k in self._ids(o))

    def _op_format(self, o):
        f = self._styleur(o)
        if not f:
            raise DocumentError("aucun réglage de mise en forme")
        return sum(self._recrire(k, None, f) for k in self._ids(o))

    def _styleur(self, o):
        k = {}
        if o.get("color"):
            k["coul"] = couleur(o["color"])
        if o.get("font"):
            k["famille"] = str(o["font"])[:60]
        for a, b in (("bold", "gras"), ("italic", "italique")):
            if isinstance(o.get(a), bool):
                k[b] = o[a]
        taille = _num(o["size"], "size", 2, 400) if o.get("size") else None
        if not k and not taille:
            return None
        mot = str(o.get("text") or "") if o.get("op") == "format" else ""

        def f(lettres):
            s = "".join(c for c, _ in lettres)
            zones = [(m.start(), m.end()) for m in re.finditer(re.escape(mot), s)] if mot else [(0, len(s))]
            if not zones:
                raise DocumentError(f"« {mot} » n'est pas dans ce bloc")
            return [(c, st.avec(**k, **({"taille": taille} if taille else {})) if any(a <= j < b for a, b in zones) else st) for j, (c, st) in enumerate(lettres)]
        return f

    def _op_find_replace(self, o):
        q, r = str(o.get("find") or ""), str(o.get("replace") or "")
        if not q:
            raise DocumentError("find est vide")
        n = 0
        for k, b in self._texte0.items():
            if q in b["text"] and not b.get("fixe"):
                self._recrire(k, b["text"].replace(q, r))
                n += b["text"].count(q)
        if not n:
            raise DocumentError(f"« {q} » est introuvable dans le texte")
        return n

    # Annotations
    def _cadre(self, o: dict, i: int, w: float = 0, h: float = 0) -> list[float]:
        """Cadre dans le repère du PDF. rect : déjà dans ce repère ; x, y : points depuis le coin haut gauche de la page affichée."""
        if isinstance(o.get("rect"), list) and len(o["rect"]) == 4:
            r = [_num(x, "rect", -20000, 20000) for x in o["rect"]]
            return [min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])]
        c, rot = self._geometrie(i)
        if o.get("x") is None or o.get("y") is None:
            raise DocumentError("donne la place : x et y, en points depuis le haut à gauche de la page")
        L, H = (c[3] - c[1], c[2] - c[0]) if rot % 180 else (c[2] - c[0], c[3] - c[1])
        x, y = _num(o["x"], "x", 0, L), _num(o["y"], "y", 0, H)
        w, h = min(_num(o.get("width") or w, "width", 1), L - x), min(_num(o.get("height") or h, "height", 1), H - y)
        pts = [(x, y), (x + w, y + h)]
        f = {0: lambda a, b: (c[0] + a, c[3] - b), 90: lambda a, b: (c[0] + b, c[1] + a), 180: lambda a, b: (c[2] - a, c[1] + b), 270: lambda a, b: (c[2] - b, c[3] - a)}[rot]
        q = [f(*p) for p in pts]
        return [min(q[0][0], q[1][0]), min(q[0][1], q[1][1]), max(q[0][0], q[1][0]), max(q[0][1], q[1][1])]

    def _dessin(self, w: float, h: float, ordres: list, res: DictionaryObject | None = None, matrice=None, boite=None) -> object:
        c = ContentStream(None, self.w)
        c.operations = ordres
        s = DecodedStreamObject()
        s.set_data(c.get_data())
        s.update({N("/Type"): N("/XObject"), N("/Subtype"): N("/Form"), N("/BBox"): ArrayObject(nombres(boite or (0, 0, w, h))), N("/Resources"): res or DictionaryObject()})
        if matrice:
            s[N("/Matrix")] = ArrayObject(nombres(matrice))
        return self.w._add_object(s.flate_encode())

    def _annoter(self, i: int, sorte: str, r: list[float], ap, **k) -> int:
        a = DictionaryObject({N("/Type"): N("/Annot"), N("/Subtype"): N("/" + sorte), N("/Rect"): ArrayObject(nombres(r)), N("/F"): NumberObject(4), N("/P"): self.pages[i].indirect_reference,
                              N("/NM"): TextStringObject("seydam-" + hashlib.sha1(repr((i, sorte, r, len(self._annots(i)))).encode()).hexdigest()[:12])})
        if ap is not None:
            a[N("/AP")] = DictionaryObject({N("/N"): ap})
        for x, v in k.items():
            a[N("/" + x)] = v
        self._annots(i).append(self.w._add_object(a))
        return 1

    def _droit(self, i, r):
        """(largeur, hauteur, matrice) pour que l'ajout soit à l'endroit sur une page tournée."""
        rot = self._geometrie(i)[1]
        w, h = r[2] - r[0], r[3] - r[1]
        if rot % 180:
            w, h = h, w
        t = math.radians(rot)
        return w, h, (math.cos(t), math.sin(t), -math.sin(t), math.cos(t), 0, 0) if rot else None

    def _passages(self, o) -> list[tuple[int, list]]:
        """Cadres des lignes visées : blocs entiers, un passage (text), ou des cadres donnés par l'écran (rects)."""
        if isinstance(o.get("rects"), list) and o["rects"]:
            return [(self._page(o), [[_num(x, "rects", -20000, 20000) for x in r] for r in o["rects"][:400]])]
        out, q = [], str(o.get("text") or "")
        if o.get("id") is None and not o.get("ids") and q:
            ids = [k for k, b in self._texte0.items() if q.casefold() in b["text"].casefold()]
            if not ids:
                raise DocumentError(f"« {q} » est introuvable dans le texte")
        else:
            ids = self._ids(o)
        for k in ids:
            i, _, b, info = self._bloc(k)
            if not q:
                out.append((i, info["lignes"]))
                continue
            trouve = self._cadres(b, q)
            if not trouve:
                raise DocumentError(f"« {q} » n'est pas dans le bloc {k}")
            out.append((i, trouve))
        return out

    @staticmethod
    def _cadres(b: T.Bloc, q: str) -> list[list[float]]:
        """Cadres d'un passage dans un bloc, ligne par ligne."""
        lettres, s = [], ""
        for j, l in enumerate(b.l):
            if j and s[-1:] != " ":
                s += " "
                lettres.append(None)
            av = None
            for x in l.l:
                if av is not None and x.u - av.u2 > 0.17 * x.taille and not s.endswith(" ") and not x.t.startswith(" "):
                    s += " "
                    lettres.append(None)
                s += x.t
                lettres += [(j, x)] * len(x.t)
                av = x
        out, bas, cible = [], s.casefold() if len(s.casefold()) == len(s) else s, q.casefold() if len(s.casefold()) == len(s) else q
        d = bas.find(cible)
        while d >= 0:
            par: dict[int, list] = {}
            for z in lettres[d:d + len(q)]:
                if z:
                    par.setdefault(z[0], []).append(z[1])
            out += [T.Bloc([T.Ligne(v)]).cadre() for v in par.values() if any(x.t.strip() for x in v)]
            d = bas.find(cible, d + len(q))
        return out

    def _marque(self, o, sorte, defaut):
        n, c = 0, couleur(o.get("color"), defaut)
        for i, rs in self._passages(o):
            r = [min(x[0] for x in rs), min(x[1] for x in rs), max(x[2] for x in rs), max(x[3] for x in rs)]
            d = [([], b"q")]
            if sorte == "Highlight":
                d += [([N("/M")], b"gs"), (rvb(c), b"rg"), *[(nombres((x[0], x[1], x[2] - x[0], x[3] - x[1])), b"re") for x in rs], ([], b"f")]
            else:
                d += [(rvb(c), b"RG"), ([FloatObject(max(0.7, (rs[0][3] - rs[0][1]) / 16))], b"w")]
                for x in rs:
                    y = x[1] + (x[3] - x[1]) * (0.1 if sorte == "Underline" else 0.45)
                    d += [(nombres((x[0], y)), b"m"), (nombres((x[2], y)), b"l")]
                d.append(([], b"S"))
            res = DictionaryObject({N("/ExtGState"): DictionaryObject({N("/M"): DictionaryObject({N("/BM"): N("/Multiply")})})})
            q = ArrayObject(nombres(v for x in rs for v in (x[0], x[3], x[2], x[3], x[0], x[1], x[2], x[1])))
            n += self._annoter(i, sorte, r, self._dessin(0, 0, [*d, ([], b"Q")], res, boite=r), C=ArrayObject(rvb(c)), QuadPoints=q, Contents=TextStringObject(str(o.get("note") or "")))
        return n

    def _op_highlight(self, o):
        return self._marque(o, "Highlight", "FFE066")

    def _op_underline(self, o):
        return self._marque(o, "Underline", "2B8A3E")

    def _op_strike(self, o):
        return self._marque(o, "StrikeOut", "E03131")

    def _op_note(self, o):
        t = str(o.get("text") or "").strip()
        if not t:
            raise DocumentError("la note est vide")
        if o.get("id") is not None:
            i, _, _, info = self._bloc(o["id"])
            x = info["rect"]
            r = [max(2.0, x[0] - 24), x[3] - 18, max(2.0, x[0] - 24) + 18, x[3]]
        else:
            i = self._page(o)
            r = self._cadre(o, i, 18, 18)
        w, h, m = self._droit(i, r)
        c = couleur(o.get("color"), "FFC078")
        d = [([], b"q"), (rvb(c), b"rg"), (rvb("7A4B00"), b"RG"), ([FloatObject(0.8)], b"w"), (nombres((1, 4, w - 2, h - 5)), b"re"), ([], b"B"),
             *[y for k in (0.72, 0.55, 0.38) for y in ((nombres((4, h * k + 1)), b"m"), (nombres((w - 4, h * k + 1)), b"l"), ([], b"S"))], ([], b"Q")]
        return self._annoter(i, "Text", r, self._dessin(w, h, d, matrice=m), Contents=TextStringObject(t[:8000]), C=ArrayObject(rvb(c)), Name=N("/Note"), T=TextStringObject(str(o.get("author") or "Seydam")[:60]))

    def _op_text(self, o):
        t = str(o.get("text") or "").replace("\r\n", "\n").rstrip()
        if not t.strip():
            raise DocumentError("le texte est vide")
        i = self._page(o)
        taille = _num(o.get("size") or 12, "size", 3, 300)
        s = T.Style(None, str(o.get("font") or "Arial")[:60], o.get("bold") is True, o.get("italic") is True, taille, couleur(o.get("color")))
        ls0 = T.composer([(c, s) for c in t], 1e6, self.trousse)
        larg = max(sum(x[4] for x in l) for l in ls0) + 4
        r = self._cadre(o, i, larg, 1.25 * taille * len(ls0) + 4)
        w, h, m = self._droit(i, r)
        ls = T.composer([(c, s) for c in t], max(w - 4, taille), self.trousse)
        besoin = 1.25 * taille * len(ls) + 4
        if besoin > h:                       # le cadre s'allonge vers le bas
            rot = self._geometrie(i)[1]
            j, sg = {0: (1, -1), 90: (2, 1), 180: (3, 1), 270: (0, -1)}[rot]
            r[j] += sg * (besoin - h)
            h = besoin
        noms, d, al = {}, [], o.get("align")
        fond = couleur(o.get("fill"), None)
        if fond:
            d += [(rvb(fond), b"rg"), (nombres((0, 0, w, h)), b"re"), ([], b"f")]
        for j, l in enumerate(ls):
            lw = sum(x[4] for x in l)
            d += T.dessiner(l, 2 + (w - 4 - lw if al == "right" else (w - 4 - lw) / 2 if al == "center" else 0), h - 2 - taille * (0.95 + 1.25 * j), 0, noms)
        res = DictionaryObject()
        d = T.nommer(d, noms, res, self.w)
        st = f"{s.famille}|{taille:g}|{s.coul}|{int(s.gras)}|{int(s.italique)}|{al or 'left'}|{fond or ''}"
        return self._annoter(i, "FreeText", r, self._dessin(w, h, d, res, m), Contents=TextStringObject(t), DA=TextStringObject(f"/Helv {taille:g} Tf {' '.join(str(x) for x in rvb(s.coul))} rg"), SeydamStyle=TextStringObject(st))

    def _op_ink(self, o):
        i, ep = self._page(o), _num(o.get("width") or 2, "width", 0.2, 40)
        tr = [[(_num(p[0], "paths", -20000, 20000), _num(p[1], "paths", -20000, 20000)) for p in t[:5000]] for t in (o.get("paths") or [])[:300] if t]
        if not tr:
            raise DocumentError("le tracé est vide")
        c, e = couleur(o.get("color"), "1C3FAA"), ep / 2 + 1
        xs, ys = [p[0] for t in tr for p in t], [p[1] for t in tr for p in t]
        r = [min(xs) - e, min(ys) - e, max(xs) + e, max(ys) + e]
        d = [([], b"q"), (rvb(c), b"RG"), ([FloatObject(ep)], b"w"), ([NumberObject(1)], b"J"), ([NumberObject(1)], b"j")]
        for t in tr:
            d.append((nombres(t[0]), b"m"))
            if len(t) < 3:
                d.append((nombres(t[-1] if t[-1] != t[0] else (t[0][0] + 0.1, t[0][1])), b"l"))
            for a, b in zip(t[1:-1], t[2:]):      # courbe lissée par les milieux
                q = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                d.append((nombres((*a, *q)), b"v"))
            d.append(([], b"S"))
        return self._annoter(i, "Ink", r, self._dessin(0, 0, [*d, ([], b"Q")], boite=r), C=ArrayObject(rvb(c)), InkList=ArrayObject(ArrayObject(nombres(v for p in t for v in p)) for t in tr),
                             BS=DictionaryObject({N("/W"): FloatObject(ep)}))

    def _op_shape(self, o):
        i, f = self._page(o), str(o.get("shape") or "rect")
        if f not in ("rect", "ellipse", "line", "arrow"):
            raise DocumentError("shape : rect, ellipse, line ou arrow")
        ep, c, fond = _num(o.get("width") or 1.5, "width", 0.2, 40), couleur(o.get("color"), "E03131"), couleur(o.get("fill"), None)
        if f in ("line", "arrow"):
            p = [_num(x, "rect", -20000, 20000) for x in o.get("rect") or []]
            if len(p) != 4:
                raise DocumentError("une ligne se donne par rect : [x1, y1, x2, y2]")
            e, a = ep * 4 + 4, math.atan2(p[3] - p[1], p[2] - p[0])
            r = [min(p[0], p[2]) - e, min(p[1], p[3]) - e, max(p[0], p[2]) + e, max(p[1], p[3]) + e]
            d = [(nombres(p[:2]), b"m"), (nombres(p[2:]), b"l"), ([], b"S")]
            if f == "arrow":
                for s in (2.6, -2.6):
                    d += [(nombres(p[2:]), b"m"), (nombres((p[2] + e * math.cos(a + s), p[3] + e * math.sin(a + s))), b"l"), ([], b"S")]
            k = {"L": ArrayObject(nombres(p)), **({"LE": ArrayObject([N("/None"), N("/OpenArrow")])} if f == "arrow" else {})}
            sorte = "Line"
        else:
            r = self._cadre(o, i, 100, 60)
            e = ep / 2
            x, y, w, h = r[0] + e, r[1] + e, r[2] - r[0] - ep, r[3] - r[1] - ep
            if w <= 0 or h <= 0:
                raise DocumentError("la forme est trop petite")
            if f == "rect":
                d = [(nombres((x, y, w, h)), b"re")]
            else:
                q, cx, cy = 0.5523, x + w / 2, y + h / 2
                a, b = w / 2, h / 2
                d = [(nombres((cx + a, cy)), b"m"), (nombres((cx + a, cy + q * b, cx + q * a, cy + b, cx, cy + b)), b"c"), (nombres((cx - q * a, cy + b, cx - a, cy + q * b, cx - a, cy)), b"c"),
                     (nombres((cx - a, cy - q * b, cx - q * a, cy - b, cx, cy - b)), b"c"), (nombres((cx + q * a, cy - b, cx + a, cy - q * b, cx + a, cy)), b"c")]
            d.append(([], b"B" if fond and c else b"f" if fond else b"S"))
            k, sorte = ({"IC": ArrayObject(rvb(fond))} if fond else {}), "Square" if f == "rect" else "Circle"
        av = [([], b"q"), ([FloatObject(ep)], b"w"), ([NumberObject(1)], b"J"), *([(rvb(c), b"RG")] if c else []), *([(rvb(fond), b"rg")] if fond else [])]
        return self._annoter(i, sorte, r, self._dessin(0, 0, [*av, *d, ([], b"Q")], boite=r), C=ArrayObject(rvb(c or fond)), BS=DictionaryObject({N("/W"): FloatObject(ep)}), **k)

    def _op_image(self, o):
        """Image ou signature posée sur la page (PNG ou JPEG ; la transparence est gardée)."""
        from PIL import Image
        i = self._page(o)
        try:
            brut = base64.b64decode(str(o.get("data") or "").split(",")[-1], validate=True)
            im = Image.open(io.BytesIO(brut))
            if im.width * im.height > 40_000_000:
                raise DocumentError("image trop grande")
            im.load()
        except (binascii.Error, OSError, ValueError, SyntaxError) as e:
            if isinstance(e, DocumentError):
                raise
            raise DocumentError("image illisible (PNG ou JPEG attendu)") from None
        if max(im.size) > 2400:
            im.thumbnail((2400, 2400))
        alpha = im.convert("RGBA").getchannel("A") if im.mode in ("RGBA", "LA", "P") or "transparency" in im.info else None
        rgb = im.convert("RGB")

        def flux(m, espace):
            x = DecodedStreamObject()
            x.set_data(m.tobytes())
            x.update({N("/Type"): N("/XObject"), N("/Subtype"): N("/Image"), N("/Width"): NumberObject(m.width), N("/Height"): NumberObject(m.height), N("/BitsPerComponent"): NumberObject(8), N("/ColorSpace"): N(espace)})
            return x.flate_encode()
        x = flux(rgb, "/DeviceRGB")
        if alpha:
            x[N("/SMask")] = self.w._add_object(flux(alpha, "/DeviceGray"))
        l = _num(o.get("width") or 160, "width", 4)
        r = self._cadre(o, i, l, l * im.height / im.width)
        w, h, m = self._droit(i, r)
        res = DictionaryObject({N("/XObject"): DictionaryObject({N("/I"): self.w._add_object(x)})})
        d = [([], b"q"), (nombres((w, 0, 0, h, 0, 0)), b"cm"), ([N("/I")], b"Do"), ([], b"Q")]
        return self._annoter(i, "Stamp", r, self._dessin(w, h, d, res, m), Contents=TextStringObject("signature" if o.get("signature") else ""), Name=N("/Seydam"))

    def _note(self, o) -> tuple[int, int, DictionaryObject]:
        i = self._page(o)
        l = self._annots(i)
        n = int(_num(o.get("n"), "n", 0))
        a = obj(l[n]) if n < len(l) else None
        if a is None or a.get("/Subtype") in ("/Widget", "/Link"):
            raise DocumentError("annotation introuvable")
        return i, n, a

    def _op_delete_note(self, o):
        i, n, _ = self._note(o)
        l = self._annots(i)
        l[n] = DictionaryObject({N("/Type"): N("/Annot"), N("/Subtype"): N("/Popup"), N("/SeydamVide"): NumberObject(1), N("/Rect"): ArrayObject(nombres((0, 0, 0, 0)))})   # les autres gardent leur numéro pendant la série
        return 1

    def _op_move_note(self, o):
        i, _, a = self._note(o)
        av, r = [float(obj(x)) for x in obj(a["/Rect"])], self._cadre(o, i)
        if r[2] - r[0] < 1 or r[3] - r[1] < 1:
            raise DocumentError("l'annotation serait trop petite")
        sx, sy = (r[2] - r[0]) / ((av[2] - av[0]) or 1), (r[3] - r[1]) / ((av[3] - av[1]) or 1)
        f = lambda l: ArrayObject(nombres(r[0] + (float(obj(v)) - av[0]) * sx if not j % 2 else r[1] + (float(obj(v)) - av[1]) * sy for j, v in enumerate(l)))
        for k in ("/QuadPoints", "/L"):
            if a.get(k) is not None:
                a[N(k)] = f(obj(a[k]))
        if a.get("/InkList") is not None:
            a[N("/InkList")] = ArrayObject(f(obj(t)) for t in obj(a["/InkList"]))
        a[N("/Rect")] = ArrayObject(nombres(r))
        return 1

    # Caviarder
    def _op_redact(self, o):
        if o.get("rect") is not None:
            i = self._page(o)
            zones = [(i, [self._cadre(o, i)])]
        else:
            zones = self._passages(o)
        c = couleur(o.get("color"), "000000") or "FFFFFF"
        for i, rs in zones:
            self._caches.setdefault(i, []).extend((r, c) for r in rs)
        return sum(len(rs) for _, rs in zones)

    def _caviarder(self):
        """Tous les caches d'une page en une fois : les lettres couvertes quittent le fichier."""
        for i, zs in self._caches.items():
            rs, p = [r for r, _ in zs], self._vive(i)
            if any(getattr(b, "fini", False) for b in p.blocs):
                raise DocumentError("caviarde cette page dans une demande séparée des autres modifications de texte")
            dans = lambda r, x, y: r[0] - 0.5 <= x <= r[2] + 0.5 and r[1] - 0.5 <= y <= r[3] + 0.5
            ote = [l for l in p.lettres if any(dans(r, (l.x + l.x2) / 2 - math.sin(l.angle) * l.taille * 0.3, (l.y + l.y2) / 2 + math.cos(l.angle) * l.taille * 0.3) for r in rs)]
            for q in p.poses:
                a = q["rect"]
                for r in rs:
                    if min(a[2], r[2]) - max(a[0], r[0]) > 0.5 and min(a[3], r[3]) - max(a[1], r[1]) > 0.5:
                        if r[0] <= a[0] + 1 and r[1] <= a[1] + 1 and r[2] >= a[2] - 1 and r[3] >= a[3] - 1:
                            p.ordres[q["op"]] = ([], b"n")
                        else:
                            raise DocumentError("cette zone couvre une partie d'image : Seydam ne saurait pas effacer seulement ce morceau. Couvre toute l'image")
            p.retirer(ote)
            for o2, op in p.ordres:                    # copie cachée du texte pour les lecteurs d'écran
                if op in (b"BDC", b"DP") and isinstance(o2, list) and len(o2) > 1 and isinstance(o2[1], DictionaryObject):
                    for c in ("/ActualText", "/Alt", "/E"):
                        o2[1].pop(c, None)
            p.inserer(None, [x for r, c in zs for x in ((rvb(c), b"rg"), (nombres((r[0], r[1], r[2] - r[0], r[3] - r[1])), b"re"), ([], b"f"))])
            for b in p.blocs:
                b.fini = True
            self._vus[i] = p
            for k, a in enumerate(list(self._annots(i))):         # une annotation posée dessus pourrait répéter le texte
                a = obj(a)
                ar = [float(obj(v)) for v in obj(a.get("/Rect")) or (0, 0, 0, 0)]
                if a.get("/Subtype") not in ("/Widget", "/Popup") and any(dans(r, (ar[0] + ar[2]) / 2, (ar[1] + ar[3]) / 2) for r in rs):
                    self._op_delete_note({"page": i + 1, "n": k})
        if self._caches:                              # structure lue par les lecteurs d'écran : elle peut recopier le texte
            self.w._root_object.pop("/StructTreeRoot", None)
        self._caches = {}

    # Formulaire
    def _op_fill(self, o):
        nom = str(o.get("field") or "")
        c = next((x for x in self.champs() if x["nom"] == nom), None) or next((x for x in self.champs() if nom and x["nom"].casefold() == nom.casefold()), None)
        if not c:
            raise DocumentError(f"champ inconnu : {nom}. Champs : " + ", ".join(x["nom"] for x in self.champs()[:40]))
        if c["type"] == "signature":
            raise DocumentError("ce champ attend une signature : pose-la avec le bouton Signer")
        if c["fixe"]:
            raise DocumentError(f"le champ « {c['nom']} » est en lecture seule")
        v = o.get("value")
        v = "" if v is None else v
        af = obj(self.w._root_object.get("/AcroForm"))
        if af is not None:
            af.pop("/XFA", None)
        if c["type"] in ("case", "radio"):
            etats = [w["etat"] for w in c["cadres"]]
            s = str(v).strip()
            if c["type"] == "case":
                s = etats[0] if v is True or s.casefold() in ("true", "oui", "yes", "x", "1", "on", "coché", etats[0].casefold()) else "Off"
            else:
                s = next((e for e in etats if e.casefold() == s.casefold()), "Off" if s in ("", "Off") else None)
                if s is None:
                    raise DocumentError(f"choix inconnu pour « {c['nom']} » : {', '.join(etats)}")
        else:
            s = str(v).replace("\r\n", "\n")[:20000]
            if c["type"] == "choix" and s and c["options"] and s not in c["options"]:
                p = next((x for x in c["options"] if x.casefold() == s.casefold()), None)
                if p is None:
                    raise DocumentError(f"choix inconnu pour « {c['nom']} » : {', '.join(c['options'][:30])}")
                s = p
        for i, a in self._widgets():
            if self._nom(a) != c["nom"]:
                continue
            tete = a
            while tete.get("/FT") is None and obj(tete.get("/Parent")) is not None:
                tete = obj(tete["/Parent"])
            if c["type"] in ("case", "radio"):
                etats = obj((obj(a.get("/AP")) or {}).get("/N")) or {}
                tete[N("/V")] = N("/" + s)
                a[N("/AS")] = N("/" + s if "/" + s in etats else "/Off")
                continue
            tete[N("/V")] = TextStringObject(s)
            a.pop("/V", None) if a is not tete else None
            self._apparence(i, a, s, c)
        return 1

    def _apparence(self, i, a, s, c):
        r = [float(obj(x)) for x in obj(a["/Rect"])]
        w, h = abs(r[2] - r[0]), abs(r[3] - r[1])
        da = str(self._herite(a, "/DA") or (obj(self.w._root_object.get("/AcroForm")) or {}).get("/DA") or "")
        m, col = re.search(r"([\d.]+)\s+Tf", da), re.search(r"((?:[\d.]+\s+){1,4})(g|rg|k)\b", da)
        t = float(m[1]) if m and float(m[1]) > 0 else min(12.0, max(4.0, (h - 4) * 0.72)) if not c["lignes"] else 11.0
        st = T.Style(None, "Courier New" if re.search("cour", da, re.I) else "Times New Roman" if re.search("/T[iI]", da) else "Arial", False, False, t, T._hex(col[1].split()) if col else "000000")
        while True:
            st = st.avec(taille=t)
            ls = T.composer([(x, st) for x in s], w - 4 if c["lignes"] else 1e6, self.trousse) if s else []
            if t <= 4 or (len(ls) * t * 1.2 + 4 <= h if c["lignes"] else max((sum(x[4] for x in l) for l in ls), default=0) <= w - 4):
                break
            t -= 0.5
        q, noms, d = int(self._herite(a, "/Q") or 0), {}, [([N("/Tx")], b"BMC"), ([], b"q"), (nombres((1, 1, max(1, w - 2), max(1, h - 2))), b"re"), ([], b"W"), ([], b"n")]
        for j, l in enumerate(ls):
            lw = sum(x[4] for x in l)
            y = h - 2 - t * (0.95 + 1.2 * j) if c["lignes"] else (h - t) / 2 + 0.24 * t
            d += T.dessiner(l, 2 + (w - 4 - lw) * q / 2, y, 0, noms)
        res = DictionaryObject()
        d = T.nommer([*d, ([], b"Q"), ([], b"EMC")], noms, res, self.w)
        a[N("/AP")] = DictionaryObject({N("/N"): self._dessin(w, h, d, res)})

    def _op_flatten(self, o):
        """Rend définitifs les ajouts et les champs : ils entrent dans la page et ne se modifient plus."""
        n = 0
        for i, p in enumerate(self.pages):
            garde, d = ArrayObject(), []
            for ref in self._annots(i):
                a = obj(ref)
                if a.get("/Subtype") in ("/Link", "/Popup"):
                    garde.append(ref)
                    continue
                ap = (obj(a.get("/AP")) or {}).get("/N")
                x = obj(ap)
                if x is not None and not hasattr(x, "get_data"):
                    ap = x.raw_get(str(a.get("/AS"))) if a.get("/AS") in x else None
                    x = obj(ap)
                if x is None or int(obj(a.get("/F")) or 0) & 2:
                    continue
                m = tuple(float(obj(v)) for v in obj(x.get("/Matrix")) or (1, 0, 0, 1, 0, 0))
                b = T._cadre(m, tuple(float(obj(v)) for v in obj(x["/BBox"])))
                r = [float(obj(v)) for v in obj(a["/Rect"])]
                r = [min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])]
                if b[2] - b[0] <= 0 or b[3] - b[1] <= 0:
                    continue
                sx, sy = (r[2] - r[0]) / (b[2] - b[0]), (r[3] - r[1]) / (b[3] - b[1])
                res = self._ressources(i)
                xo = DictionaryObject(obj(res.get("/XObject")) or {})
                res[N("/XObject")] = xo
                k = 1
                while f"/SyA{k}" in xo:
                    k += 1
                x[N("/Type")], x[N("/Subtype")] = N("/XObject"), N("/Form")
                xo[N(f"/SyA{k}")] = ap if not hasattr(ap, "get_data") else self.w._add_object(ap)
                d += [([], b"q"), (nombres((sx, 0, 0, sy, r[0] - b[0] * sx, r[1] - b[1] * sy)), b"cm"), ([N(f"/SyA{k}")], b"Do"), ([], b"Q")]
                n += 1
            if d:
                v = self._vive(i)
                v.inserer(None, d)
                self._vus[i] = v
            p[N("/Annots")] = garde
        self.w._root_object.pop("/AcroForm", None)
        if not n:
            raise DocumentError("il n'y a rien à rendre définitif")
        return n

    # Pages
    def _op_rotate(self, o):
        a = int(_num(o.get("angle") or 90, "angle"))
        if a % 90:
            raise DocumentError("angle : 90, 180 ou 270")
        l = self._liste(o.get("pages") if o.get("pages") is not None else o.get("page"))
        for i in l:
            self.pages[i][N("/Rotate")] = NumberObject((int(self.pages[i].rotation or 0) + a) % 360)
        return len(l)

    def _ordre(self, refs: list) -> None:
        """Nouvel ordre des pages, en une liste plate."""
        for r in refs:
            p = r.get_object()
            for k in ("/Resources", "/MediaBox", "/CropBox", "/Rotate"):
                v = self._herite(p, k)
                if v is not None and p.get(k) is None:
                    p[N(k)] = v
        racine = self.w._root_object.raw_get("/Pages")
        for r in refs:
            r.get_object()[N("/Parent")] = racine
        racine.get_object()[N("/Kids")] = ArrayObject(refs)
        racine.get_object()[N("/Count")] = NumberObject(len(refs))
        self.w.flattened_pages = None
        self._vives, self._res = {}, {}

    def _refs(self) -> list:
        return [p.indirect_reference for p in self.pages]

    def _op_delete_pages(self, o):
        l = self._liste(o.get("pages") if o.get("pages") is not None else o.get("page"))
        if len(l) >= len(self.pages):
            raise DocumentError("il faut garder au moins une page")
        self._ordre([r for i, r in enumerate(self._refs()) if i not in l])
        return len(l)

    def _op_move_page(self, o):
        l, r = self._liste(o.get("pages") if o.get("pages") is not None else o.get("page")), self._refs()
        pris, reste = [r[i] for i in l], [x for i, x in enumerate(r) if i not in l]
        a = max(0, min(int(_num(o.get("to"), "to")) - 1, len(reste)))
        self._ordre(reste[:a] + pris + reste[a:])
        return len(l)

    def _op_insert_page(self, o):
        r = self._refs()
        a = max(0, min(int(_num(o.get("after") if o.get("after") is not None else len(r), "after")), len(r)))
        m = self.pages[max(0, a - 1)].mediabox
        p = self.w.add_blank_page(float(m.width), float(m.height))
        self._ordre(r[:a] + [p.indirect_reference] + r[a:])
        return 1

    def _op_append(self, o):
        """Ajoute les pages d'un autre PDF."""
        try:
            x = Pdf(base64.b64decode(str(o.get("data") or "").split(",")[-1], validate=True))
        except binascii.Error:
            raise DocumentError("PDF illisible.") from None
        r = self._refs()
        if len(r) + len(x.pages) > MAX_PAGES:
            raise DocumentError(f"PDF trop long ({MAX_PAGES} pages max).")
        a = max(0, min(int(_num(o.get("after") if o.get("after") is not None else len(r), "after")), len(r)))
        neufs = [self.w.add_page(p).indirect_reference for p in x.pages]
        self._ordre(r[:a] + neufs + r[a:])
        return len(neufs)


def extraire(data: bytes, pages: str) -> bytes:
    """Un nouveau PDF avec ces pages seulement."""
    d = Pdf(data)
    r = d._refs()
    d._ordre([r[i] for i in d._liste(pages)])
    b = io.BytesIO()
    d.w.write(b)
    return b.getvalue()


def plan(d: Pdf) -> list[dict]:
    """Contenu simple pour une conversion en Word ou en Markdown."""
    out, page = [], 0
    for b in d.blocs():
        if b["page"] != page:
            page = b["page"]
            out.append({"type": "page_break", "text": ""})
        t = b["text"]
        out.append({"type": b["type"], "text": T.PUCE.sub("", t, count=1) if b["type"] == "bullet" else t, **({"level": b["level"]} if "level" in b else {})})
    return out


# ── Pour le modèle ────────────────────────────────────────────────────────────
def pour_modele(d: Pdf, nom: str, version: int, debut: int = 1, fin: int | None = None, limite: int = 24000) -> str:
    v, bl = d.vue(), d.blocs()
    out = [f"PDF ouvert « {nom} » ({len(v['pages'])} page{'s' if len(v['pages']) > 1 else ''}, version {version}"
           + (", lecture seule : signé ou protégé par son auteur" if d.alertes() else "") + ") :"]
    if not bl:
        out.append("Ce PDF ne contient aucun texte lisible (document scanné ou fait d'images) : dis-le à l'utilisateur, n'invente pas son contenu, et propose d'envoyer une photo des pages, que le modèle de vision peut lire. Tu peux quand même l'annoter, remplir ses champs et gérer ses pages.")
    taille = sum(map(len, out))
    par: dict[int, list] = {}
    for b in bl:
        par.setdefault(b["page"], []).append(b)
    for i, p in enumerate(v["pages"]):
        if i + 1 < debut or fin and i + 1 > fin:
            continue
        r = p["rect"]
        l = [f"\n### Page {i + 1} ({r[2] - r[0]:.0f} × {r[3] - r[1]:.0f} points)" + ("" if p["texte"] else " : aucun texte (image ou page numérisée)")]
        rangs: list[list] = []
        for b in par.get(i, []):
            if rangs and abs(rangs[-1][-1]["v"] - b["v"]) < 1.5 and len(b["lignes"]) == 1 == len(rangs[-1][-1]["lignes"]):
                rangs[-1].append(b)
            else:
                rangs.append([b])
        for g in rangs:
            l.append(" | ".join(f"[{b['id']}]{' (titre)' if b['type'] == 'heading' else ''}{' (protégé)' if b.get('fixe') else ''} {b['text']}" for b in g))
        ch = [c for c in v["champs"] if c["cadres"][0]["page"] == i]
        for c in ch:
            l.append(f"Champ « {c['nom']} » ({c['type']}{', ' + c['titre'] if c['titre'] else ''}{', choix : ' + ' / '.join(c.get('options') or [w['etat'] for w in c['cadres']]) if c['type'] in ('choix', 'radio') else ''}) = {c['valeur'] if c['type'] != 'signature' else ('signé' if c['valeur'] else 'à signer')}")
        for a in v["notes"]:
            if a["page"] == i:
                l.append(f"Annotation n={a['n']} ({a['type']}) {a['texte'][:200]}".rstrip())
        t = "\n".join(l)
        if taille + len(t) > limite:
            if taille < limite // 2:
                out.append(t[:limite - taille])
            out.append(f"\n(PDF coupé à la page {i + 1} sur {len(v['pages'])} : appelle read_document avec from={i + 1} pour la suite)")
            break
        out.append(t)
        taille += len(t)
    return "\n".join(out)


AIDE = ("Modifie le PDF ouvert à côté de la conversation. ops = liste de modifications ; les numéros entre crochets sont les blocs de texte, les pages commencent à 1. Exemples : "
        "{\"op\":\"replace\",\"id\":12,\"text\":\"Nouveau texte complet du bloc\"} (il doit tenir à la place de l'ancien) ; {\"op\":\"delete\",\"id\":12} ; {\"op\":\"find_replace\",\"find\":\"2025\",\"replace\":\"2026\"} ; "
        "{\"op\":\"format\",\"ids\":[3],\"color\":\"#C00000\",\"bold\":true} ; "
        "{\"op\":\"highlight\",\"id\":5,\"text\":\"passage précis\",\"color\":\"yellow\"} (sans text : tout le bloc ; de même underline et strike) ; "
        "{\"op\":\"note\",\"id\":5,\"text\":\"commentaire\"} ; {\"op\":\"text\",\"page\":1,\"text\":\"Approuvé\",\"x\":60,\"y\":700,\"size\":14} ajoute un texte (x, y en points depuis le haut à gauche) ; "
        "{\"op\":\"fill\",\"field\":\"nom du champ\",\"value\":\"valeur\"} remplit un champ de formulaire (true pour une case) ; "
        "{\"op\":\"redact\",\"text\":\"mot à masquer\"} efface pour de bon ce mot partout et met un cache noir (avec id et sans text : tout le bloc est effacé, seulement si on le demande) ; {\"op\":\"delete_note\",\"page\":1,\"n\":0} ; "
        "{\"op\":\"rotate\",\"pages\":\"2\",\"angle\":90} ; {\"op\":\"delete_pages\",\"pages\":\"3-5\"} ; {\"op\":\"move_page\",\"pages\":\"4\",\"to\":1} ; {\"op\":\"insert_page\",\"after\":2} ; "
        "{\"op\":\"flatten\"} rend les ajouts définitifs. Tu ne peux pas signer : la personne pose elle-même sa signature avec le bouton Signer. N'écris que les réglages demandés.")
OUTIL_OPS = {"type": "object", "properties": {          # même ordre que dans les exemples : le moteur écrit les champs dans cet ordre
    "op": {"type": "string", "enum": ["replace", "delete", "find_replace", "format", "highlight", "underline", "strike", "note", "text", "fill", "redact", "delete_note", "rotate", "delete_pages", "move_page", "insert_page", "flatten"]},
    "id": {"type": "integer"}, "ids": {"type": "array", "items": {"type": "integer"}}, "page": {"type": "integer"}, "n": {"type": "integer"},
    "field": {"type": "string"}, "value": {"type": ["string", "boolean"]}, "find": {"type": "string"}, "replace": {"type": "string"},
    "text": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"}, "size": {"type": "number"}, "font": {"type": "string"}, "color": {"type": "string"}, "bold": {"type": "boolean"}, "italic": {"type": "boolean"},
    "pages": {"type": "string"}, "angle": {"type": "integer"}, "to": {"type": "integer"}, "after": {"type": "integer"}}, "required": ["op"]}
