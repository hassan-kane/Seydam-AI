"""Présentations PowerPoint (.pptx) ouvertes à côté de la conversation : lire et modifier sans refaire le fichier.

Chaque zone d'une diapositive est un bloc numéroté (titre, texte, tableau, image…). Seuls les blocs visés changent ; dans un
texte, les mots conservés gardent leur police, leur taille et leur couleur. La création est dans presentations_modele.py.
"""
from __future__ import annotations

import copy
import io
import re
from difflib import SequenceMatcher

from .documents import DocumentError, _ecarts, analyser, brut, ecrire
from .mise_en_forme import _clair, _nombre, _propres, aplatir, couleur

EMU = 360000        # par centimètre
MAX_DIAPOS = 300


def _q(n: str) -> str:
    from pptx.oxml.ns import qn
    return qn(n)


# ── texte d'une zone : une ligne par paragraphe, une tabulation par niveau, \v pour un retour à la ligne interne ──
def paras(txBody) -> list:
    return txBody.findall(_q("a:p"))


def _chars(p) -> list[tuple]:
    """(caractère, marques, rPr) de chaque caractère d'un paragraphe."""
    out = []
    for e in p:
        if e.tag == _q("a:r"):
            rp, t = e.find(_q("a:rPr")), e.find(_q("a:t"))
            f = frozenset(k for k in ("b", "i") if rp is not None and rp.get(k) in ("1", "true"))
            out += [(c, f, rp) for c in (t.text or "" if t is not None else "")]
        elif e.tag == _q("a:br"):
            out.append(("\v", frozenset(), e.find(_q("a:rPr"))))
    return out


def _niveau(p) -> int:
    pp = p.find(_q("a:pPr"))
    return int(pp.get("lvl") or 0) if pp is not None else 0


def _ligne(p) -> str:
    return "\t" * _niveau(p) + ecrire([(c, f) for c, f, _ in _chars(p)])


def lire_texte(txBody) -> str:
    return "\n".join(_ligne(p) for p in paras(txBody))


def _champ(e) -> bool:
    return e.find(".//" + _q("a:fld")) is not None or any(isinstance(x.tag, str) and "/math}" in x.tag for x in e.iter())


def ecrire_texte(txBody, texte: str) -> None:
    """Nouveau texte d'une zone : un paragraphe inchangé n'est pas touché, un paragraphe retouché garde la mise en forme de ses mots."""
    lignes = str(texte).replace("\r\n", "\n").split("\n")
    ps = paras(txBody)
    ancre = None
    for op, a1, a2, b1, b2 in SequenceMatcher(None, [_ligne(p) for p in ps], lignes, autojunk=False).get_opcodes():
        if op == "equal":
            ancre = ps[a2 - 1]
            continue
        k = min(a2 - a1, b2 - b1)
        for d in range(k):
            ecrire_para(ps[a1 + d], lignes[b1 + d]); ancre = ps[a1 + d]
        for d in range(b1 + k, b2):
            modele = ancre if ancre is not None else (ps[0] if ps else None)
            p = copy.deepcopy(modele) if modele is not None else txBody.makeelement(_q("a:p"), {})
            if ancre is not None:
                ancre.addnext(p)
            elif ps:
                ps[0].addprevious(p)
            else:
                txBody.append(p)
            ecrire_para(p, lignes[d], neuf=True); ancre = p
        for d in range(a1 + k, a2):
            if len(paras(txBody)) > 1:
                txBody.remove(ps[d])
            else:
                ecrire_para(ps[d], "")


def ecrire_para(p, ligne: str, neuf: bool = False) -> None:
    corps = ligne.lstrip("\t")
    niveau = min(len(ligne) - len(corps), 8)
    ancien, nouveau = _chars(p), analyser(corps)
    fmt: list = []
    for op, a1, a2, b1, b2 in _ecarts("".join(c[0] for c in ancien), "".join(c[0] for c in nouveau)):
        if op == "equal":
            fmt += [ancien[k][2] for k in range(a1, a2)]
        elif b2 > b1:
            v = ancien[a1] if op == "replace" else ancien[a1 - 1] if a1 else ancien[0] if ancien else None
            fmt += [v[2] if v else None] * (b2 - b1)
    fin = p.find(_q("a:endParaRPr"))
    for e in list(p):
        if e.tag in (_q("a:r"), _q("a:br"), _q("a:fld")):
            p.remove(e)
    pp = p.find(_q("a:pPr"))
    if niveau or (pp is not None and pp.get("lvl")):
        if pp is None:
            pp = p.makeelement(_q("a:pPr"), {}); p.insert(0, pp)
        if niveau:
            pp.set("lvl", str(niveau))
        else:
            pp.attrib.pop("lvl", None)
    pose = fin.addprevious if fin is not None else p.append
    dernier, run = None, None
    for (c, f), src in zip(nouveau, fmt):
        if ord(c) < 32 and c != "\v":
            continue
        if src is None:                 # zone vide : la mise en forme prévue pour elle
            src = fin
        cle = (id(src), f)
        if c == "\v" or cle != dernier:
            run = p.makeelement(_q("a:br" if c == "\v" else "a:r"), {})
            rp = p.makeelement(_q("a:rPr"), dict(src.attrib) if src is not None else {})
            for x in src if src is not None else ():
                if not (neuf and x.tag == _q("a:hlinkClick")):
                    rp.append(copy.deepcopy(x))
            run.append(rp)
            if c != "\v":
                for k in ("b", "i"):
                    if k in f:
                        rp.set(k, "1")
                    elif rp.get(k) in ("1", "true"):
                        rp.set(k, "0")
                t = p.makeelement(_q("a:t"), {}); t.text = ""; run.append(t)
            pose(run)
            dernier = None if c == "\v" else cle
        if c != "\v":
            run[-1].text += c


def _morceaux(p) -> list[tuple]:
    """(élément, longueur) des morceaux d'un paragraphe."""
    return [(e, 1 if e.tag == _q("a:br") else len(e.findtext(_q("a:t")) or "")) for e in p if e.tag in (_q("a:r"), _q("a:br"))]


def _passage(p, a: int, b: int) -> list:
    """Morceaux qui couvrent exactement les caractères a à b, coupés aux bords si besoin."""
    for pos in (a, b):
        i = 0
        for e, n in _morceaux(p):
            if e.tag == _q("a:r") and i < pos < i + n:
                x, t = copy.deepcopy(e), e.find(_q("a:t"))
                x.find(_q("a:t")).text, t.text = t.text[pos - i:], t.text[:pos - i]
                e.addnext(x)
                break
            i += n
    out, i = [], 0
    for e, n in _morceaux(p):
        if e.tag == _q("a:r") and n and i >= a and i + n <= b:
            out.append(e)
        i += n
    return out


class Pptx:
    """Une présentation en mémoire. Les numéros de bloc et de diapositive sont ceux du fichier à l'ouverture."""
    ext = ".pptx"

    def __init__(self, data: bytes):
        from pptx import Presentation
        try:
            self.prs = Presentation(io.BytesIO(data))
        except Exception as e:  # noqa: BLE001 - fichier abîmé, protégé ou d'un autre format
            raise DocumentError("Présentation illisible (fichier abîmé, protégé par un mot de passe ou avec macros).") from e
        if len(self.prs.slides) > MAX_DIAPOS:
            raise DocumentError(f"Présentation trop longue ({MAX_DIAPOS} diapositives au plus).")
        self.diapos = list(self.prs.slides)                 # None : supprimée pendant cette série
        self.num: dict[int, tuple] = {}                     # bloc → (rang de diapositive, forme, boîte)
        self.suite: dict[int, object] = {}
        for k, s in enumerate(self.diapos):
            for sh, boite in self._formes(s.shapes):
                self.num[len(self.num) + 1] = (k, sh, boite)

    # ── lecture ──
    def _formes(self, formes, tr=(0, 0, 1.0, 1.0)):
        """Formes d'une diapositive, groupes ouverts, avec leur place sur la diapositive."""
        x0, y0, fx, fy = tr
        for sh in formes:
            b = [x0 + (sh.left or 0) * fx, y0 + (sh.top or 0) * fy, (sh.width or 0) * fx, (sh.height or 0) * fy, float(getattr(sh, "rotation", 0) or 0)]
            if sh.shape_type == 6:
                xf = sh._element.grpSpPr.find(_q("a:xfrm"))
                co, ce = (xf.find(_q("a:chOff")), xf.find(_q("a:chExt"))) if xf is not None else (None, None)
                if co is not None and ce is not None and int(ce.get("cx")) and int(ce.get("cy")):
                    gx, gy = b[2] / int(ce.get("cx")), b[3] / int(ce.get("cy"))
                    yield from self._formes(sh.shapes, (b[0] - int(co.get("x")) * gx, b[1] - int(co.get("y")) * gy, gx, gy))
                continue
            yield sh, b

    @staticmethod
    def genre(sh) -> str:
        if getattr(sh, "has_table", False):
            return "table"
        if getattr(sh, "has_chart", False):
            return "chart"
        zone = str(sh.placeholder_format.type).split()[0] if sh.is_placeholder else ""
        if zone in ("TITLE", "CENTER_TITLE", "VERTICAL_TITLE"):
            return "title"
        if zone in ("DATE", "FOOTER", "SLIDE_NUMBER"):
            return "footer"
        if sh._element.tag == _q("p:pic"):
            return "image"
        return "text" if sh.has_text_frame and (sh.is_placeholder or sh.text_frame.text.strip() or sh._element.xpath(".//p:cNvSpPr[@txBox='1']")) else "shape"

    def blocs(self) -> list[dict]:
        out = []
        l, h = self.prs.slide_width, self.prs.slide_height
        for i, (k, sh, b) in self.num.items():
            t = self.genre(sh)
            x = {"id": i, "slide": k + 1, "type": t, "box": [round(b[0] / l, 5), round(b[1] / h, 5), round(b[2] / l, 5), round(b[3] / h, 5), b[4]]}
            if t == "table":
                x["rows"] = [[lire_texte(c._tc.txBody) if c._tc.txBody is not None else "" for c in r.cells] for r in sh.table.rows]
                x["cols"] = [round((c.width or 0) / max(1, sum(d.width or 0 for d in sh.table.columns)), 4) for c in sh.table.columns]
                x["hauts"] = [round((r.height or 0) / h, 5) for r in sh.table.rows]
                if any(c.is_merge_origin or c.is_spanned for r in sh.table.rows for c in r.cells):
                    x["fixe"] = "fusion"
            else:
                x["text"] = lire_texte(sh.text_frame._txBody) if sh.has_text_frame else ""
                if t in ("image", "chart", "shape"):
                    x["nom"] = (sh._element.xpath(".//p:cNvPr")[0].get("descr") or sh.name or "")[:80]
                    if not sh.has_text_frame:
                        x["fixe"] = "objet" if t != "image" else "image"
                elif _champ(sh.text_frame._txBody):
                    x["fixe"] = "champ"
                if sh.is_placeholder and t in ("title", "text") and not x["text"].strip():
                    x["vide"] = True
            if sh._element.getparent().tag == _q("p:grpSp"):
                x["groupe"] = True
            out.append(x)
        return out

    def diapositives(self) -> list[dict]:
        return [{"notes": s.notes_slide.notes_text_frame.text if s.has_notes_slide and s.notes_slide.notes_text_frame is not None else "",
                 "cachee": s._element.get("show") == "0"} for s in self.diapos]

    def alertes(self) -> list[str]:
        a = []
        if any(e.tag == _q("p:timing") for s in self.diapos for e in s._element):
            a.append("animations")
        if any(sh._element.tag == _q("p:graphicFrame") and self.genre(sh) not in ("table", "chart") for _, sh, _ in self.num.values()):
            a.append("objets")
        return a

    def octets(self) -> bytes:
        b = io.BytesIO()
        self.prs.save(b)
        return b.getvalue()

    # ── opérations ──
    def _bloc(self, i):
        try:
            k, sh, _ = self.num[int(i)]
        except (KeyError, TypeError, ValueError):
            raise DocumentError(f"le bloc {i} n'existe pas (blocs 1 à {len(self.num)})") from None
        if not self._vivant(k, sh):
            raise DocumentError(f"le bloc {i} vient d'être supprimé")
        return sh

    def _vivant(self, k: int, sh) -> bool:
        return self.diapos[k] is not None and sh._element.getparent() is not None

    def _diapo(self, n):
        try:
            s = self.diapos[int(n) - 1] if int(n) >= 1 else None
        except (TypeError, ValueError, IndexError):
            s = None
        if s is None:
            raise DocumentError(f"la diapositive {n} n'existe pas (1 à {len(self.diapos)})")
        return s

    def appliquer(self, ops: list[dict]) -> int:
        """Modifications dans l'ordre ; les numéros désignent ce qui existait avant la première."""
        table = {"replace": self._replace, "find_replace": self._find_replace, "delete": self._delete, "insert_slide": self._insert_slide, "delete_slide": self._delete_slide,
                 "move_slide": self._move_slide, "duplicate_slide": self._duplicate_slide, "notes": self._notes, "background": self._background, "add": self._add, "add_rows": self._add_rows,
                 "move": self._move, "format": self._format, "charte": self._charte}
        n = 0
        for o in ops:
            f = table.get(str(o.get("op")))
            if f is None:
                raise DocumentError(f"opération inconnue pour une présentation : {o.get('op')} ; possibles : {', '.join(table)}")
            n += f(o)
        return n

    def _charte(self, o: dict) -> int:
        from . import charte
        return charte.recolorer_pptx(self, charte.exiger())

    def _replace(self, o: dict) -> int:
        sh = self._bloc(o.get("id"))
        if self.genre(sh) == "table":
            if o.get("rows") is None:
                raise DocumentError(f"le bloc {o['id']} est un tableau : donne rows")
            self._tableau(sh, o["rows"])
            return 1
        if not sh.has_text_frame:
            raise DocumentError(f"le bloc {o['id']} n'a pas de texte : il se modifie dans PowerPoint")
        if _champ(sh.text_frame._txBody):
            raise DocumentError(f"le bloc {o['id']} contient un champ calculé : il se modifie dans PowerPoint")
        if not isinstance(o.get("text"), str):
            raise DocumentError(f"donne le nouveau texte (text) du bloc {o['id']}")
        t = o["text"]
        if o.get("niveaux"):
            av, l = [_niveau(p) for p in paras(sh.text_frame._txBody)], t.split("\n")
            if len(l) >= len(av):
                t = "\n".join("\t" * n + x for n, x in zip(av + [0] * (len(l) - len(av)), l))
        ecrire_texte(sh.text_frame._txBody, t)
        return 1

    def _add_rows(self, o: dict) -> int:
        """Lignes ajoutées à la fin d'un tableau."""
        sh = self._bloc(o.get("id"))
        if self.genre(sh) != "table":
            raise DocumentError(f"le bloc {o['id']} n'est pas un tableau")
        r = o.get("rows")
        if not isinstance(r, list) or not r:
            raise DocumentError("rows : la liste des lignes à ajouter")
        av = [[lire_texte(c._tc.txBody) if c._tc.txBody is not None else "" for c in x.cells] for x in sh.table.rows]
        self._tableau(sh, av + [x if isinstance(x, list) else [x] for x in r])
        return len(r)

    def _tableau(self, sh, rows) -> None:
        if not isinstance(rows, list) or not rows or not all(isinstance(r, list) and r for r in rows):
            raise DocumentError("rows est une liste de lignes, chaque ligne une liste de textes")
        t = sh.table
        if any(c.is_merge_origin or c.is_spanned for r in t.rows for c in r.cells):
            raise DocumentError("ce tableau a des cellules fusionnées : il se modifie dans PowerPoint")
        larg, tbl = max(len(r) for r in rows), t._tbl
        grille, lignes = tbl.tblGrid, lambda: tbl.findall(_q("a:tr"))
        cols = lambda: grille.findall(_q("a:gridCol"))
        total = sum(int(c.get("w")) for c in cols())
        while len(cols()) < larg:
            cols()[-1].addnext(copy.deepcopy(cols()[-1]))
            for tr in lignes():
                tc = tr.findall(_q("a:tc"))[-1]; x = copy.deepcopy(tc); tc.addnext(x)
                if x.find(_q("a:txBody")) is not None:
                    ecrire_texte(x.find(_q("a:txBody")), "")
        while len(cols()) > larg:
            grille.remove(cols()[-1])
            for tr in lignes():
                tr.remove(tr.findall(_q("a:tc"))[-1])
        nouveau = sum(int(c.get("w")) for c in cols())
        if nouveau != total:                    # le tableau garde sa largeur
            for c in cols():
                c.set("w", str(int(int(c.get("w")) * total / nouveau)))
        while len(lignes()) < len(rows):
            lignes()[-1].addnext(copy.deepcopy(lignes()[-1]))
        while len(lignes()) > len(rows):
            tbl.remove(lignes()[-1])
        for r, ligne in zip(t.rows, rows):
            for c, v in zip(r.cells, [*ligne, *[""] * (larg - len(ligne))]):
                ecrire_texte(c._tc.get_or_add_txBody(), "" if v is None else str(v))

    def _corps(self, sh) -> list:
        if self.genre(sh) == "table":
            return [c._tc.txBody for r in sh.table.rows for c in r.cells if c._tc.txBody is not None]
        return [sh.text_frame._txBody] if sh.has_text_frame else []

    def _find_replace(self, o: dict) -> int:
        cherche, par, n = str(o.get("find") or ""), str(o.get("replace") or ""), 0
        if not cherche:
            raise DocumentError("donne le texte à chercher (find)")
        for k, sh, _ in self.num.values():
            if not self._vivant(k, sh):
                continue
            for p in (p for tx in self._corps(sh) for p in paras(tx)):
                ch = _chars(p)
                t = "".join(c[0] for c in ch)
                if cherche not in t or _champ(p):
                    continue
                md, i = [], 0
                while i < len(ch):
                    if t.startswith(cherche, i):
                        md += [(c, ch[i][1]) for c in par]; i += len(cherche); n += 1
                    else:
                        md.append(ch[i][:2]); i += 1
                ecrire_para(p, "\t" * _niveau(p) + ecrire(md))
        return n

    def _delete(self, o: dict) -> int:
        if o.get("id") is None and o.get("slide") is not None:
            return self._delete_slide(o)
        e = self._bloc(o.get("id"))._element
        e.getparent().remove(e)
        return 1

    def _sld_id(self, s):
        return next(x for x in self.prs.slides._sldIdLst if self.prs.part.related_part(x.rId) is s.part)

    def _delete_slide(self, o: dict) -> int:
        s = self._diapo(o.get("slide"))
        if len(self.prs.slides) == 1:
            raise DocumentError("une présentation garde au moins une diapositive")
        x = self._sld_id(s)
        self.prs.part.drop_rel(x.rId)
        self.prs.slides._sldIdLst.remove(x)
        self.diapos[int(o["slide"]) - 1] = None
        return 1

    def _placer(self, s, apres) -> None:
        """Range la diapositive après ce numéro (0 : au début). Plusieurs ajouts au même endroit gardent leur ordre."""
        ids, x = self.prs.slides._sldIdLst, self._sld_id(s)
        try:
            a = len(self.diapos) if apres is None else int(apres)
        except (TypeError, ValueError):
            a = -1
        if not 0 <= a <= len(self.diapos):
            raise DocumentError(f"la diapositive {apres} n'existe pas (1 à {len(self.diapos)}, ou 0 pour le début)")
        ancre = self.suite.get(a)
        if ancre is None or ancre.getparent() is None:
            ancre = next((self._sld_id(d) for d in reversed(self.diapos[:a]) if d is not None and d is not s), None)
        ids.remove(x)
        if ancre is not None:
            ancre.addnext(x)
        else:
            ids.insert(0, x)
        self.suite[a] = x

    def _move_slide(self, o: dict) -> int:
        s, n = self._diapo(o.get("slide")), int(o["slide"])
        a = o.get("after")
        if a is None:
            if o.get("to") is None:
                raise DocumentError("donne after : la diapositive après laquelle la ranger (0 pour le début)")
            a = int(o["to"]) - (1 if int(o["to"]) <= n else 0)
        self._placer(s, a)
        return 1

    def _insert_slide(self, o: dict) -> int:
        from . import presentations_modele as PM
        l = o.get("slides") if isinstance(o.get("slides"), list) else [o.get("content") if isinstance(o.get("content"), dict) else o]
        if not l or len(self.prs.slides) + len(l) > MAX_DIAPOS:
            raise DocumentError(f"slides : 1 diapositive au moins, {MAX_DIAPOS} en tout au plus")
        for d in l:
            self._placer(PM.ajouter(self.prs, d), o.get("after"))
        return len(l)

    def _duplicate_slide(self, o: dict) -> int:
        src = self._diapo(o.get("slide"))
        if any(r.reltype.endswith("/chart") for r in src.part.rels.values()):
            raise DocumentError("une diapositive avec un graphique ne se copie pas encore ici")
        s = self.prs.slides.add_slide(src.slide_layout)
        garde = (_q("p:nvGrpSpPr"), _q("p:grpSpPr"))
        for e in [e for e in s.shapes._spTree if e.tag not in garde]:
            s.shapes._spTree.remove(e)
        rels = {rid: s.part.relate_to(r.target_ref if r.is_external else r.target_part, r.reltype, is_external=r.is_external)
                for rid, r in src.part.rels.items() if not r.reltype.endswith(("/slideLayout", "/notesSlide"))}

        def copie(e):
            x = copy.deepcopy(e)
            for y in x.iter():
                for k, v in list(y.attrib.items()):
                    if "officeDocument/2006/relationships" in k and v in rels:
                        y.set(k, rels[v])
            return x
        for e in src.shapes._spTree:
            if e.tag not in garde:
                s.shapes._spTree.append(copie(e))
        fond = src._element.cSld.find(_q("p:bg"))
        if fond is not None:
            s._element.cSld.insert(0, copie(fond))
        self._placer(s, o["slide"])
        return 1

    def _notes(self, o: dict) -> int:
        self._diapo(o.get("slide")).notes_slide.notes_text_frame.text = brut(str(o.get("text") or ""))
        return 1

    def _background(self, o: dict) -> int:
        from pptx.dml.color import RGBColor
        c = couleur(o.get("color"))
        cibles = [s for s in self.diapos if s is not None] if o.get("all") else [self._diapo(o.get("slide"))]
        for s in cibles:
            s.background.fill.solid()
            s.background.fill.fore_color.rgb = RGBColor.from_string(c)
        return len(cibles)

    def _add(self, o: dict) -> int:
        """Nouvelle zone : text (défaut), table ou chart. Place en centimètres, sinon au milieu."""
        from . import presentations_modele as PM
        s, l, h = self._diapo(o.get("slide")), self.prs.slide_width, self.prs.slide_height
        deja = next((i for i, (k, sh, _) in self.num.items() if k == int(o["slide"]) - 1 and self._vivant(k, sh) and self.genre(sh) == "table"), None)
        if deja and o.get("rows") and o.get("y") is None:
            raise DocumentError(f"la diapositive {o['slide']} a déjà un tableau, le bloc {deja} : pour lui ajouter des lignes, utilise {{\"op\":\"add_rows\",\"id\":{deja},\"rows\":[[…]]}} ; "
                                "pour un second tableau, donne sa place x, y, w, h")
        PM.contenu(s, o, [int(_nombre(o, k, 0, 200) * EMU) if o.get(k) is not None else v for k, v in zip("xywh", (l // 10, h // 3, l * 8 // 10, h // 3))])
        return 1

    def _move(self, o: dict) -> int:
        """Place et taille d'une zone, en centimètres."""
        sh = self._bloc(o.get("id"))
        if sh._element.getparent().tag == _q("p:grpSp"):
            raise DocumentError("cette forme fait partie d'un groupe : elle se déplace dans PowerPoint")
        lim = 2 * max(self.prs.slide_width, self.prs.slide_height) / EMU
        v = {k: _nombre(o, k, 0.1 if k in "wh" else -lim, lim) for k in "xywh" if o.get(k) is not None}
        if not v:
            raise DocumentError("donne x, y, w ou h, en centimètres")
        for (k, a), av in zip((("x", "left"), ("y", "top"), ("w", "width"), ("h", "height")), [sh.left, sh.top, sh.width, sh.height]):
            setattr(sh, a, int(v[k] * EMU) if k in v else av)
        return 1

    def _format(self, o: dict) -> int:
        o = aplatir(o)
        pr = _propres(o)
        if o.get("ids") or o.get("id") is not None:
            cibles = [self._bloc(i) for i in (o.get("ids") or [o["id"]])]
        elif o.get("all") or o.get("slide") is not None or o.get("type"):
            if o.get("slide") is not None:
                self._diapo(o["slide"])
            t = {"heading": "title", "paragraph": "text", "bullet": "text"}.get(o.get("type"), o.get("type"))
            cibles = [sh for k, sh, _ in self.num.values() if self._vivant(k, sh) and (o.get("slide") is None or k == int(o["slide"]) - 1) and (not t or self.genre(sh) == t)]
        else:
            raise DocumentError("dis quoi mettre en forme : ids, slide, type (title, text, table) ou all")
        n = sum(self._forme(sh, pr, o) for sh in cibles)
        if not n:
            raise DocumentError("rien à mettre en forme à cet endroit")
        return n

    def _forme(self, sh, pr: dict, o: dict) -> int:
        from pptx.dml.color import RGBColor
        n = 0
        if self.genre(sh) == "table":
            cel = [c for l, r in enumerate(sh.table.rows) for k, c in enumerate(r.cells)
                   if (o.get("row") is None or int(o["row"]) == l) and (o.get("col") is None or int(o["col"]) == k)]
            corps, fonds = [c._tc.get_or_add_txBody() for c in cel], [c.fill for c in cel]
        else:
            corps, fonds = self._corps(sh), [sh.fill] if hasattr(sh, "fill") else []
        if "fill" in pr:
            for f in fonds:
                if pr["fill"]:
                    f.solid(); f.fore_color.rgb = RGBColor.from_string(pr["fill"])
                else:
                    f.background()
                n += 1
            if pr["fill"] and "color" not in pr:        # le texte reste lisible sur le nouveau fond
                pr = {**pr, "color": "1F2430" if _clair(pr["fill"]) else "FFFFFF"}
        for tx in corps:
            base = 0
            for p in paras(tx):
                t = "".join(c[0] for c in _chars(p))
                base += _niveau(p)                      # positions comptées sur le texte affiché, tabulations comprises
                if o.get("text"):
                    zones = [(m.start(), m.end()) for m in re.finditer(re.escape(str(o["text"])), t)]
                elif o.get("from") is not None:
                    a, b = max(0, int(o["from"]) - base), min(len(t), (int(o["to"]) if o.get("to") is not None else 10 ** 9) - base)
                    zones = [(a, b)] if a < b else []
                else:
                    zones = [(0, len(t))]
                base += len(t) + 1
                for a, b in zones:
                    for r in _passage(p, a, b):
                        n += _caracteres(r, pr)
                if zones:
                    n += _paragraphe(p, pr)
        return n


def _caracteres(r, pr: dict) -> int:
    from pptx.dml.color import RGBColor
    from pptx.text.text import _Run
    from pptx.util import Pt
    f, rp = _Run(r, None).font, r.get_or_add_rPr()
    if pr.get("clear"):
        for k in ("b", "i", "u", "sz", "strike"):
            rp.attrib.pop(k, None)
        for x in list(rp):
            if x.tag != _q("a:hlinkClick"):
                rp.remove(x)
    if "font" in pr:
        f.name = pr["font"]
    if "size" in pr:
        f.size = Pt(pr["size"])
    if pr.get("color") == "auto":
        for x in rp.findall(_q("a:solidFill")):
            rp.remove(x)
    elif "color" in pr:
        f.color.rgb = RGBColor.from_string(pr["color"])
    for k in ("bold", "italic", "underline"):
        if k in pr:
            setattr(f, k, pr[k])
    if "strike" in pr:
        rp.set("strike", "sngStrike" if pr["strike"] else "noStrike")
    return 1


def _paragraphe(p, pr: dict) -> int:
    from pptx.enum.text import PP_ALIGN
    from pptx.text.text import _Paragraph
    from pptx.util import Pt
    pa = _Paragraph(p, None)
    if "align" in pr:
        pa.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT, "justify": PP_ALIGN.JUSTIFY}[pr["align"]]
    if "line" in pr:
        pa.line_spacing = pr["line"]
    if "before" in pr:
        pa.space_before = Pt(pr["before"])
    if "after" in pr:
        pa.space_after = Pt(pr["after"])
    return sum(k in pr for k in ("align", "line", "before", "after"))


def empreintes(w: Pptx) -> dict[int, str]:
    """Empreinte de chaque bloc, mise en forme et place comprises."""
    import hashlib

    from lxml import etree
    return {i: hashlib.sha256(etree.tostring(sh._element)).hexdigest()[:16] for i, (_, sh, _) in w.num.items()}


def plan(w: Pptx) -> list[dict]:
    """La présentation en blocs de document : un titre par diapositive, puis ses textes, tableaux et notes."""
    out, dia = [], w.diapositives()
    for b in w.blocs():
        if b["type"] == "table":
            out.append((b["slide"], 1, {"type": "table", "rows": b["rows"]}))
        elif b["type"] in ("title", "text", "shape") and b.get("text", "").strip() and b.get("fixe") != "champ":
            for l in b["text"].replace("\v", " ").split("\n"):
                t = l.strip()
                if t:
                    out.append((b["slide"], 0 if b["type"] == "title" else 1, {"type": "heading", "level": 1, "text": brut(t)} if b["type"] == "title" else {"type": "bullet", "text": t}))
    out += [(k, 2, {"type": "quote", "text": l}) for k, s in enumerate(dia, 1) for l in s["notes"].splitlines() if l.strip()]
    return [b for *_, b in sorted(out, key=lambda x: x[:2])]


_N, _T = {"type": "number"}, {"type": "string"}
OUTIL_OPS = {"type": "object", "required": ["op"], "properties": {
    "op": {"type": "string", "enum": ["replace", "find_replace", "insert_slide", "delete_slide", "move_slide", "duplicate_slide", "notes", "background", "add", "add_rows", "move", "delete", "format", "charte"]},
    # champs écrits dans cet ordre par le moteur : celui des exemples d'AIDE
    "id": {"type": "integer"}, "ids": {"type": "array", "items": {"type": "integer"}}, "all": {"type": "boolean"}, "slide": {"type": "integer"}, "after": {"type": "integer"},
    "kind": _T, "type": _T, "text": _T, "rows": {"type": "array", "items": {"type": "array", "items": _T}}, "slides": {"type": "array", "items": {"type": "object"}}, "find": _T, "replace": _T,
    "categories": {"type": "array", "items": _T}, "series": {"type": "array", "items": {"type": "object"}}, "title": _T,
    "x": _N, "y": _N, "w": _N, "h": _N, "row": {"type": "integer"}, "col": {"type": "integer"}, "fill": _T, "color": _T, "font": _T, "size": _N,
    "bold": {"type": "boolean"}, "italic": {"type": "boolean"}, "underline": {"type": "boolean"}, "align": _T, "line": _N}}
AIDE = (
    "Modifie la présentation PowerPoint ouverte à côté de la conversation (le reste est conservé). ops = liste de modifications, avec les numéros de bloc entre crochets et les numéros de diapositive : {\"op\":\"replace\",\"id\":3,\"text\":\"…\"} (une ligne par puce, une tabulation par sous-niveau) ou rows (toutes les lignes) pour un tableau ; {\"op\":\"add_rows\",\"id\":7,\"rows\":[[\"Avril\",\"12\"]]} ajoute des lignes au tableau 7 ; "
    "{\"op\":\"insert_slide\",\"after\":2,\"slides\":[{\"title\":\"…\",\"bullets\":[\"…\"],\"notes\":\"…\"}]} (mêmes champs que slides dans create_document : layout, title, subtitle, bullets, columns, rows, chart, notes ; after 0 : au début) ; "
    "{\"op\":\"delete_slide\",\"slide\":4} ; {\"op\":\"move_slide\",\"slide\":4,\"after\":1} ; {\"op\":\"duplicate_slide\",\"slide\":2} ; {\"op\":\"notes\",\"slide\":1,\"text\":\"…\"} ; "
    "{\"op\":\"background\",\"slide\":1,\"color\":\"#1F3864\"} ; {\"op\":\"add\",\"slide\":2,\"kind\":\"text\",\"text\":\"…\",\"x\":2,\"y\":5,\"w\":10,\"h\":3} (cm ; kind text, table ou chart) ; "
    "{\"op\":\"move\",\"id\":3,\"x\":2,\"y\":5} ; {\"op\":\"delete\",\"id\":3} ; {\"op\":\"find_replace\",\"find\":\"…\",\"replace\":\"…\"}. "
    "Mise en forme : {\"op\":\"format\",\"type\":\"title\",\"color\":\"#1F3864\",\"font\":\"Arial\"} tous les titres ; {\"op\":\"format\",\"ids\":[4],\"text\":\"ventes\",\"color\":\"#C00000\"} un mot du bloc 4 ; "
    "{\"op\":\"format\",\"slide\":2,\"size\":20} une diapositive ; all pour toutes ; row et col pour un tableau. "
    "N'écris que les réglages demandés : font, size (points), color, fill (fond), bold, italic, underline, align (left, center, right, justify), line. "
    "{\"op\":\"charte\"} applique la charte graphique de l'entreprise (couleurs, polices, logo) à toute la présentation. "
    "Une seule opération insert_slide peut ajouter plusieurs diapositives.")


def pour_modele(w: Pptx, nom: str, cur: int, debut: int = 1, fin: int | None = None, limite: int = 24000) -> str:
    """Les diapositives et leurs blocs numérotés ; debut et fin sont des numéros de diapositive."""
    noms = {"title": "titre", "text": "texte", "image": "image", "chart": "graphique", "shape": "forme", "table": "tableau"}
    bl, dia = w.blocs(), w.diapositives()
    out, taille = [f"Présentation ouverte « {nom} » ({len(dia)} diapositives, version {cur}) :"], 0
    for k, s in enumerate(dia, 1):
        if k < debut or (fin and k > fin):
            continue
        l = [f"── Diapositive {k} ──"]
        for b in bl:
            if b["slide"] != k or b.get("vide") or b["type"] == "footer" or (b["type"] == "shape" and not b.get("text")):
                continue
            c = "\n" + "\n".join("| " + " | ".join(x.replace("\n", " ") for x in r) + " |" for r in b["rows"]) if b["type"] == "table" else " " + (b.get("text") or b.get("nom") or "")
            l.append(f"[{b['id']}] ({noms[b['type']]}{', protégé' if b.get('fixe') else ''}){c}")
        if s["notes"]:
            l.append("(notes de l'orateur, à changer avec l'opération notes) " + s["notes"][:600])
        t = "\n".join(l)
        if taille + len(t) > limite:
            out.append(f"(présentation coupée à la diapositive {k} sur {len(dia)} : appelle read_document avec from={k} pour la suite)")
            break
        out.append(t); taille += len(t) + 1
    return "\n".join(out)
