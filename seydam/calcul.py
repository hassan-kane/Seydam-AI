"""Calcul des formules d'un classeur Excel, sans Excel : assez pour montrer le résultat dès qu'une cellule change.

Les fonctions courantes sont couvertes (FONCTIONS). Une formule qui en utilise une autre lève Inconnue : l'appelant garde alors
la dernière valeur connue et Excel recalcule tout à l'ouverture. Les dates sont des numéros de série, comme dans Excel.
"""
from __future__ import annotations

import datetime as dt
import math
import re
import statistics
from typing import Callable

ORIGINE = dt.datetime(1899, 12, 30)
MAX_PLAGE = 400_000


class Inconnue(Exception):
    """Formule que ce moteur ne sait pas calculer."""


class Erreur(Exception):
    """Erreur de cellule : #DIV/0!, #N/A…"""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def serie(d) -> float:
    if isinstance(d, dt.time):
        return (d.hour * 3600 + d.minute * 60 + d.second) / 86400
    if isinstance(d, dt.timedelta):
        return d.total_seconds() / 86400
    if not isinstance(d, dt.datetime):
        d = dt.datetime(d.year, d.month, d.day)
    n = (d.replace(tzinfo=None) - ORIGINE).total_seconds() / 86400
    return int(n) if n == int(n) else n


def date(n) -> dt.datetime:
    try:
        return ORIGINE + dt.timedelta(days=float(n))
    except OverflowError as e:
        raise Erreur("#NUM!") from e


# ── Lecture d'une formule ─────────────────────────────────────────────────────
_REF = r"\$?[A-Za-z]{1,3}\$?[0-9]{1,7}"
_JETONS = re.compile(r"""\s*(?:
    (?P<texte>"(?:[^"]|"")*") |
    (?P<erreur>\#(?:DIV/0!|N/A|NAME\?|NULL!|NUM!|REF!|VALUE!)) |
    (?P<ref>(?:(?:'(?:[^']|'')+'|[^\W\d][\w.]*)!)?(?:""" + _REF + r"(?::" + _REF + r""")?|\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}|\$?[0-9]{1,7}:\$?[0-9]{1,7})(?![\w(.!])) |
    (?P<nombre>(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?) |
    (?P<nom>[^\W\d][\w.]*) |
    (?P<op><=|>=|<>|[-+*/^&=<>%(),;{}])
)""", re.X)


def jetons(f: str) -> list[tuple[str, str]]:
    out, i, f = [], 0, f.rstrip()
    while i < len(f):
        m = _JETONS.match(f, i)
        if not m:
            raise Inconnue(f[i:i + 12])
        out.append((m.lastgroup, m.group(m.lastgroup)))
        i = m.end()
    return out


def colonne(s: str) -> int:
    n = 0
    for c in s.upper():
        n = n * 26 + ord(c) - 64
    return n


class Plage:
    """Rectangle de cellules d'une feuille."""
    __slots__ = ("f", "r1", "c1", "r2", "c2", "cl")

    def __init__(self, cl, f, r1, c1, r2, c2):
        self.cl, self.f = cl, f
        self.r1, self.r2, self.c1, self.c2 = min(r1, r2), max(r1, r2), min(c1, c2), max(c1, c2)

    def lignes(self) -> list[list]:
        if (self.r2 - self.r1 + 1) * (self.c2 - self.c1 + 1) > MAX_PLAGE:
            raise Inconnue("plage trop grande")
        v = self.cl.valeur
        return [[v(self.f, r, c) for c in range(self.c1, self.c2 + 1)] for r in range(self.r1, self.r2 + 1)]


class _Lecteur:
    """Analyse par descente : chaque nœud devient une fonction sans argument, évaluée à la demande (SI ne calcule que sa branche)."""

    def __init__(self, cl: "Classeur", feuille: str, f: str, ici: tuple[int, int]):
        self.cl, self.feuille, self.ici = cl, feuille, ici
        self.j, self.i = jetons(f), 0

    def vu(self, *ops) -> str | None:
        if self.i < len(self.j) and self.j[self.i][0] == "op" and self.j[self.i][1] in ops:
            self.i += 1
            return self.j[self.i - 1][1]
        return None

    def faut(self, op: str) -> None:
        if not self.vu(op):
            raise Inconnue("syntaxe")

    def tout(self) -> Callable:
        n = self.compare()
        if self.i != len(self.j):
            raise Inconnue("syntaxe")
        return n

    def _gauche(self, suivant, ops, fn) -> Callable:
        a = suivant()
        while o := self.vu(*ops):
            a = (lambda a, b, o: lambda: fn(o, a(), b()))(a, suivant(), o)
        return a

    def compare(self): return self._gauche(self.colle, ("=", "<>", "<", ">", "<=", ">="), _comparer)
    def colle(self): return self._gauche(self.somme, ("&",), lambda o, a, b: diffuse(lambda x, y: txt(x) + txt(y), a, b))
    def somme(self): return self._gauche(self.produit, ("+", "-"), _arith)
    def produit(self): return self._gauche(self.puissance, ("*", "/"), _arith)
    def puissance(self): return self._gauche(self.signe, ("^",), _arith)

    def signe(self):
        if o := self.vu("-", "+"):
            a = self.signe()
            return (lambda: diffuse(lambda x: -num(x), a())) if o == "-" else a
        a = self.atome()
        while self.vu("%"):
            a = (lambda a: lambda: diffuse(lambda x: num(x) / 100, a()))(a)
        return a

    def atome(self):
        if self.vu("("):
            a = self.compare()
            self.faut(")")
            return a
        if self.vu("{"):
            lignes = [[]]
            while True:
                lignes[-1].append(self.signe()())
                o = self.vu(",", ";", "}")
                if not o:
                    raise Inconnue("syntaxe")
                if o == "}":
                    return lambda: lignes
                if o == ";":
                    lignes.append([])
        if self.i >= len(self.j):
            raise Inconnue("syntaxe")
        g, t = self.j[self.i]
        self.i += 1
        if g == "nombre":
            v = float(t) if re.search(r"[.eE]", t) else int(t)
            return lambda: v
        if g == "texte":
            return lambda: t[1:-1].replace('""', '"')
        if g == "erreur":
            def leve():
                raise Erreur(t)
            return leve
        if g == "ref":
            p = self.ref(t)
            return lambda: p
        if g == "nom":
            return self.nom(t)
        raise Inconnue("syntaxe")

    def ref(self, t: str) -> Plage:
        f, _, r = t.rpartition("!")
        f = (f[1:-1].replace("''", "'") if f.startswith("'") else f) or self.feuille
        f = self.cl.feuille(f)
        a, _, b = r.replace("$", "").partition(":")
        if a.isalpha():
            return Plage(self.cl, f, 1, colonne(a), self.cl.taille(f)[0], colonne(b))
        if a.isdigit():
            return Plage(self.cl, f, int(a), 1, int(b), self.cl.taille(f)[1])
        p = [(int(m[2]), colonne(m[1])) for m in (re.match(r"([A-Za-z]+)(\d+)", x) for x in (a, b or a))]
        return Plage(self.cl, f, *p[0], *p[1])

    def nom(self, t: str) -> Callable:
        u = t.upper().removeprefix("_XLFN.").removeprefix("_XLWS.")
        if not self.vu("("):
            if u in ("TRUE", "FALSE"):
                return lambda: u == "TRUE"
            d = self.cl.nom(t, self.feuille)
            if d is None:
                def leve():
                    raise Erreur("#NAME?")
                return leve
            return _Lecteur(self.cl, self.feuille, d, self.ici).tout()
        args = []
        if not self.vu(")"):
            while True:
                if self.i < len(self.j) and self.j[self.i] in (("op", ","), ("op", ")")):
                    args.append(lambda: None)
                else:
                    args.append(self.compare())
                if self.vu(")"):
                    break
                self.faut(",")
        if u in ("ROW", "COLUMN"):
            k = u == "ROW"
            return lambda: (lambda p: p.r1 if k else p.c1)(args[0]()) if args else self.ici[0 if k else 1]
        if u in ("SUBTOTAL", "AGGREGATE"):
            n = {1: "AVERAGE", 2: "COUNT", 3: "COUNTA", 4: "MAX", 5: "MIN", 9: "SUM"}
            if u == "AGGREGATE":
                raise Inconnue(u)
            return lambda: FONCTIONS[n[int(num(args[0]())) % 100]](*args[1:])
        fn = FONCTIONS.get(u)
        if not fn:
            raise Inconnue(u)
        return lambda: fn(*args)


# ── Valeurs ───────────────────────────────────────────────────────────────────
def un(v):
    """Une seule valeur : une plage d'une cellule donne son contenu."""
    if isinstance(v, Plage):
        v = v.lignes()
    if isinstance(v, list):
        v = v[0][0]
    if isinstance(v, Erreur):
        raise v
    return v


def num(v) -> float:
    v = un(v)
    if v is None or v == "":
        if v == "":
            raise Erreur("#VALUE!")
        return 0
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return v
    try:
        s = v.strip().replace("\xa0", "").replace(" ", "")
        return float(s[:-1]) / 100 if s.endswith("%") else float(s)
    except ValueError as e:
        raise Erreur("#VALUE!") from e


def txt(v) -> str:
    v = un(v)
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return f"{v:.15g}"
    return str(v)


def vrai(v) -> bool:
    v = un(v)
    if isinstance(v, str):
        if v.upper() in ("TRUE", "FALSE"):
            return v.upper() == "TRUE"
        raise Erreur("#VALUE!")
    return bool(v)


def grille(v) -> list[list]:
    if isinstance(v, Plage):
        return v.lignes()
    return v if isinstance(v, list) else [[v]]


def diffuse(fn, *vs):
    """Applique fn cellule par cellule dès qu'un des termes est une plage (=SOMMEPROD(A1:A3*B1:B3))."""
    gs = [grille(v) if isinstance(v, (list, Plage)) else None for v in vs]
    grands = [g for g in gs if g is not None and (len(g) > 1 or len(g[0]) > 1)]
    if not grands:
        return fn(*vs)
    h, l = max(len(g) for g in grands), max(len(g[0]) for g in grands)

    def en(g, v, r, c):
        if g is None:
            return v
        r, c = 0 if len(g) == 1 else r, 0 if len(g[0]) == 1 else c
        return g[r][c] if r < len(g) and c < len(g[0]) else Erreur("#N/A")
    out = []
    for r in range(h):
        out.append([])
        for c in range(l):
            try:
                out[-1].append(fn(*(en(g, v, r, c) for g, v in zip(gs, vs))))
            except Erreur as e:
                out[-1].append(e)
    return out


def _arith(o, a, b):
    def f(x, y):
        x, y = num(x), num(y)
        if o == "+":
            return x + y
        if o == "-":
            return x - y
        if o == "*":
            return x * y
        if o == "/":
            if not y:
                raise Erreur("#DIV/0!")
            return x / y
        try:
            r = x ** y
        except (OverflowError, ZeroDivisionError) as e:
            raise Erreur("#NUM!") from e
        if isinstance(r, complex):
            raise Erreur("#NUM!")
        return r
    return diffuse(f, a, b)


def _rang(v) -> tuple:
    return (2, v) if isinstance(v, bool) else (0, v) if isinstance(v, (int, float)) else (1, str(v).casefold())


def _comparer(o, a, b):
    def f(x, y):
        x, y = un(x), un(y)
        x = ({str: "", bool: False}.get(type(y), 0)) if x is None else x
        y = ({str: "", bool: False}.get(type(x), 0)) if y is None else y
        p, q = _rang(x), _rang(y)
        if p[0] == q[0] == 0 and p != q and math.isclose(x, y, rel_tol=1e-14):
            q = p
        return {"=": p == q, "<>": p != q, "<": p < q, ">": p > q, "<=": p <= q, ">=": p >= q}[o]
    return diffuse(f, a, b)


def _plates(args) -> list:
    """Toutes les valeurs des arguments, avec True si elles viennent d'une plage."""
    out = []
    for a in args:
        v = a()
        if isinstance(v, (Plage, list)):
            out += [(x, True) for l in grille(v) for x in l]
        else:
            out.append((v, False))
    return out


def nombres(args) -> list[float]:
    out = []
    for v, plage in _plates(args):
        if isinstance(v, Erreur):
            raise v
        if plage:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(v)
        else:
            out.append(num(v))
    return out


def critere(c) -> Callable:
    """Condition de NB.SI, SOMME.SI… : "<5", "<>x", "Dup*", 12."""
    c = un(c)
    if not isinstance(c, str):
        c = 0 if c is None else c
        return lambda v: not isinstance(v, (str, Erreur)) and v is not None and v == c
    m = re.match(r"(<=|>=|<>|=|<|>)?(.*)", c, re.S)
    o, t = m[1] or "=", m[2]
    try:
        n = num(t) if t else None
    except Erreur:
        n = None
    if n is not None:
        def f(v):
            if isinstance(v, str) and o in ("=", "<>"):
                try:
                    v = num(v)
                except Erreur:
                    return o == "<>"
            if not isinstance(v, (int, float)):
                return o == "<>"
            return _comparer(o, v, n)
        return f
    if o in ("=", "<>"):
        if not t:
            return lambda v: (v in (None, "")) == (o == "=")
        r = re.compile("".join(".*" if x == "*" else "." if x == "?" else re.escape(x[-1]) for x in re.findall(r"~[*?~]|.", t, re.S)), re.I | re.S)
        return lambda v: bool(isinstance(v, str) and r.fullmatch(v)) == (o == "=")
    return lambda v: isinstance(v, str) and _comparer(o, v, t)


def _filtre(args) -> list[tuple[int, int]]:
    """Positions où toutes les conditions (plage, critère, plage, critère…) sont vraies."""
    g = [(grille(args[k]()), critere(args[k + 1]())) for k in range(0, len(args), 2)]
    if any((len(x), len(x[0])) != (len(g[0][0]), len(g[0][0][0])) for x, _ in g):
        raise Erreur("#VALUE!")
    return [(r, c) for r in range(len(g[0][0])) for c in range(len(g[0][0][0])) if all(f(x[r][c]) for x, f in g)]


def _pris(plage, ou) -> list[float]:
    g = grille(plage)
    v = [g[r][c] for r, c in ou if r < len(g) and c < len(g[0])]
    for x in v:
        if isinstance(x, Erreur):
            raise x
    return [x for x in v if isinstance(x, (int, float)) and not isinstance(x, bool)]


def _somme(l):
    return math.fsum(l) if any(isinstance(x, float) for x in l) else sum(l)


def _moy(l):
    if not l:
        raise Erreur("#DIV/0!")
    return math.fsum(l) / len(l)


def _cherche(v, liste, mode) -> int:
    """Position (0…) de v : mode 0 exact (avec jokers), 1 plus grande valeur ≤ v, -1 plus petite valeur ≥ v."""
    v = un(v)
    if mode == 0:
        f = critere("=" + re.sub(r"^([<>=])", r"\1", v)) if isinstance(v, str) and re.search(r"[*?~]", v) else lambda x: x is not None and not isinstance(x, Erreur) and _rang(x) == _rang(v)
        k = next((i for i, x in enumerate(liste) if f(x)), None)
    else:
        l = [(i, x) for i, x in enumerate(liste) if x is not None and not isinstance(x, Erreur) and _rang(x)[0] == _rang(v)[0]]
        bons = [i for i, x in l if (_rang(x) <= _rang(v) if mode > 0 else _rang(x) >= _rang(v))]
        k = (max if mode > 0 else min)(bons, key=lambda i: (_rang(liste[i])[1], i if mode > 0 else -i)) if bons else None
    if k is None:
        raise Erreur("#N/A")
    return k


def _o(args, i, defaut=None):
    return un(args[i]()) if i < len(args) else defaut


def _vh(args, vertical):
    g = grille(args[1]())
    g = g if vertical else [list(x) for x in zip(*g)]
    k = int(num(args[2]())) - 1
    if k < 0:
        raise Erreur("#VALUE!")
    if k >= len(g[0]):
        raise Erreur("#REF!")
    m = _o(args, 3, True)
    return un([[g[_cherche(args[0](), [l[0] for l in g], 1 if m or m is None and len(args) < 4 else 0)][k]]])


def _index(*a):
    v = a[0]()
    h, l = (v.r2 - v.r1 + 1, v.c2 - v.c1 + 1) if isinstance(v, Plage) else (len(grille(v)), len(grille(v)[0]))
    r, c = int(num(_o(a, 1, 0) or 0)), int(num(_o(a, 2, 0) or 0))
    if len(a) < 3 and h == 1:
        r, c = 1, r
    if len(a) < 3 and l == 1 and h > 1:
        c = 1
    if not 0 <= r <= h or not 0 <= c <= l:
        raise Erreur("#REF!")
    if isinstance(v, Plage):
        return Plage(v.cl, v.f, v.r1 + (r - 1 if r else 0), v.c1 + (c - 1 if c else 0), v.r1 + r - 1 if r else v.r2, v.c1 + c - 1 if c else v.c2)
    g = grille(v)
    return [x[c - 1:c] if c else x for x in (g[r - 1:r] if r else g)]


def _xlookup(*a):
    cle, res = grille(a[1]()), grille(a[2]())
    vert = len(cle) > 1 or len(cle[0]) == 1
    m = int(num(_o(a, 4, 0) or 0))
    try:
        k = _cherche(a[0](), [l[0] for l in cle] if vert else cle[0], 0 if m in (0, 2) else -m)
    except Erreur:
        if len(a) > 3 and a[3]() is not None:
            return a[3]()
        raise
    return [res[k]] if vert else [[l[k]] for l in res]


def _arrondi(x, n, sens):
    x, n = num(x), int(num(n or 0))
    p = 10 ** n
    v = abs(x) * p
    v = math.floor(v + 0.5 + 1e-9 * (v < 1e6)) if sens == 0 else math.ceil(v - 1e-9) if sens > 0 else math.floor(v + 1e-9)
    r = math.copysign(v / p, x)
    return int(r) if n <= 0 else r


def _mois(d, n, fin=False):
    d = date(num(d))
    m = d.month - 1 + int(num(n))
    a, m = d.year + m // 12, m % 12 + 1
    dernier = (dt.date(a + m // 12, m % 12 + 1, 1) - dt.timedelta(1)).day
    return serie(dt.datetime(a, m, dernier if fin else min(d.day, dernier)))


def _ouvres(a, b, feries):
    s = {int(x) for x in feries}
    a, b, sg = (a, b, 1) if a <= b else (b, a, -1)
    return sg * sum(1 for n in range(int(a), int(b) + 1) if date(n).weekday() < 5 and n not in s)


def _ouvre_apres(d, n, feries):
    s, d, n = {int(x) for x in feries}, int(d), int(n)
    while n:
        d += 1 if n > 0 else -1
        if date(d).weekday() < 5 and d not in s:
            n -= 1 if n > 0 else -1
    return d


def _datedif(a, b, u):
    a, b, u = date(num(a)), date(num(b)), txt(u).upper()
    if a > b:
        raise Erreur("#NUM!")
    m = (b.year - a.year) * 12 + b.month - a.month - (b.day < a.day)
    if u in ("Y", "M", "D", "YM"):
        return {"Y": m // 12, "M": m, "D": (b - a).days, "YM": m % 12}[u]
    raise Inconnue("DATEDIF " + u)


def _vpm(t, n, va, vc=0, ty=0):
    t, n, va, vc, ty = (num(x or 0) for x in (t, n, va, vc, ty))
    if not n:
        raise Erreur("#NUM!")
    return -(va + vc) / n if not t else -(va * (1 + t) ** n + vc) * t / ((1 + t * ty) * ((1 + t) ** n - 1))


def _vc(t, n, pmt, va=0, ty=0):
    t, n, pmt, va, ty = (num(x or 0) for x in (t, n, pmt, va, ty))
    return -(va + pmt * n) if not t else -(va * (1 + t) ** n + pmt * (1 + t * ty) * ((1 + t) ** n - 1) / t)


def _va(t, n, pmt, vc=0, ty=0):
    t, n, pmt, vc, ty = (num(x or 0) for x in (t, n, pmt, vc, ty))
    return -(vc + pmt * n) if not t else -(vc + pmt * (1 + t * ty) * ((1 + t) ** n - 1) / t) / (1 + t) ** n


def _tri(flux):
    f = lambda t: sum(x / (1 + t) ** i for i, x in enumerate(flux))
    if not (any(x > 0 for x in flux) and any(x < 0 for x in flux)):
        raise Erreur("#NUM!")
    a, b = -0.99, 10.0
    if f(a) * f(b) > 0:
        raise Erreur("#NUM!")
    for _ in range(200):
        m = (a + b) / 2
        a, b = (m, b) if f(a) * f(m) > 0 else (a, m)
    return (a + b) / 2


def _amort(t, per, n, va, vc=0, ty=0, interet=True):
    t, per, p = num(t), num(per), _vpm(t, n, va, vc, ty)
    if num(ty or 0):
        raise Inconnue("IPMT type 1")
    i = _vc(t, per - 1, p, va) * t
    return i if interet else p - i


def _rang_eq(*a):
    x, l = num(a[0]()), nombres(a[1:2])
    if x not in l:
        raise Erreur("#N/A")
    return 1 + sum(1 for y in l if (y < x if num(_o(a, 2, 0) or 0) else y > x))


def _kieme(args, grand):
    l, k = sorted(nombres(args[:1]), reverse=grand), int(num(args[1]()))
    if not 1 <= k <= len(l):
        raise Erreur("#NUM!")
    return l[k - 1]


def _centile(l, k):
    if not l or not 0 <= k <= 1:
        raise Erreur("#NUM!")
    l = sorted(l); p = (len(l) - 1) * k; i = int(p)
    return l[i] + (p - i) * (l[min(i + 1, len(l) - 1)] - l[i])


def _stat(fn, mini):
    def f(*a):
        l = nombres(a)
        if len(l) < mini:
            raise Erreur("#DIV/0!")
        return fn(l)
    return f


def _si_erreur(codes):
    def f(*a):
        try:
            v = a[0]()
            return v if isinstance(v, list) else un(v)
        except Erreur as e:
            if codes and e.code not in codes:
                raise
            return a[1]()
    return f


def _est(test):
    def f(a):
        try:
            return test(un(a()), None)
        except Erreur as e:
            return test(None, e)
    return f


def _logique(fn):
    def f(*a):
        l = []
        for v, plage in _plates(a):
            if isinstance(v, Erreur):
                raise v
            if v is not None and not (plage and isinstance(v, str)):
                l.append(vrai(v))
        if not l:
            raise Erreur("#VALUE!")
        return fn(l)
    return f


def _si_multiple(*a):
    for k in range(0, len(a) - 1, 2):
        if vrai(a[k]()):
            return a[k + 1]()
    raise Erreur("#N/A")


def _selon(*a):
    v, k = un(a[0]()), 1
    while k + 1 < len(a):
        if _comparer("=", v, un(a[k]())):
            return a[k + 1]()
        k += 2
    if k < len(a):
        return a[k]()
    raise Erreur("#N/A")


def _sommeprod(*a):
    gs = [grille(x()) for x in a]
    if any((len(g), len(g[0])) != (len(gs[0]), len(gs[0][0])) for g in gs):
        raise Erreur("#VALUE!")
    t = 0
    for r in range(len(gs[0])):
        for c in range(len(gs[0][0])):
            p = 1
            for g in gs:
                v = g[r][c]
                if isinstance(v, Erreur):
                    raise v
                p *= v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
            t += p
    return t


def _texte_position(casse):
    def f(*a):
        q, t, d = txt(a[0]()), txt(a[1]()), int(num(_o(a, 2, 1)))
        if casse:
            i = t.find(q, d - 1)
        else:
            m = re.compile("".join(".*?" if x == "*" else "." if x == "?" else re.escape(x[-1]) for x in re.findall(r"~[*?~]|.", q, re.S)), re.I | re.S).search(t, d - 1)
            i = m.start() if m else -1
        if i < 0:
            raise Erreur("#VALUE!")
        return i + 1
    return f


def _joindre(*a):
    vides = vrai(a[1]())
    l = [txt(v) for v, _ in _plates(a[2:])]
    return txt(a[0]()).join(x for x in l if x or not vides)


def _substituer(*a):
    t, x, y = (txt(a[i]()) for i in range(3))
    if len(a) < 4 or not x:
        return t.replace(x, y) if x else t
    n, p = int(num(a[3]())), t.split(x)
    return t if n >= len(p) else x.join(p[:n]) + y + x.join(p[n:])


def _mod(x, y):
    if not num(y):
        raise Erreur("#DIV/0!")
    return num(x) - num(y) * math.floor(num(x) / num(y))


def _date(a, m, j):
    a, m, j = int(num(a)), int(num(m)) - 1, int(num(j))
    a += (1900 if a < 1900 else 0) + m // 12
    try:
        return serie(dt.datetime(a, m % 12 + 1, 1)) + j - 1
    except ValueError as e:
        raise Erreur("#NUM!") from e


def _lire_date(t):
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return serie(dt.datetime.strptime(txt(t).strip(), f))
        except ValueError:
            continue
    raise Erreur("#VALUE!")


def _plancher(sens):
    def f(*a):
        x, p = num(a[0]()), num(_o(a, 1, 1)) or 1
        return (math.ceil if sens > 0 else math.floor)(round(x / abs(p), 12)) * abs(p)
    return f


def _unique(a):
    vus, out = set(), []
    for l in grille(a()):
        k = tuple(_rang(x) if x is not None else None for x in l)
        if k not in vus:
            vus.add(k)
            out.append(l)
    return out


def _texte_format(v, f):
    from .tableur import formater
    return formater(un(v()), txt(f()))


def _s(fn):
    """Fonction d'une valeur, appliquée à chaque cellule si on lui donne une plage."""
    return lambda *a: diffuse(fn, *(x() for x in a))


def _d(quoi):
    return _s(lambda v: getattr(date(num(v)), quoi))


def _math(fn):
    def f(v):
        try:
            return fn(num(v))
        except (ValueError, OverflowError) as e:
            raise Erreur("#NUM!") from e
    return _s(f)


FONCTIONS: dict[str, Callable] = {
    "SUM": lambda *a: _somme(nombres(a)),
    "AVERAGE": lambda *a: _moy(nombres(a)), "MIN": lambda *a: min(nombres(a), default=0), "MAX": lambda *a: max(nombres(a), default=0),
    "COUNT": lambda *a: sum(1 for v, _ in _plates(a) if isinstance(v, (int, float)) and not isinstance(v, bool)),
    "COUNTA": lambda *a: sum(1 for v, _ in _plates(a) if v is not None), "COUNTBLANK": lambda a: sum(1 for l in grille(a()) for v in l if v in (None, "")),
    "PRODUCT": lambda *a: math.prod(nombres(a)), "SUMPRODUCT": _sommeprod, "SUMSQ": lambda *a: sum(x * x for x in nombres(a)),
    "MEDIAN": _stat(statistics.median, 1), "STDEV": _stat(statistics.stdev, 2), "STDEV.S": _stat(statistics.stdev, 2), "STDEVP": _stat(statistics.pstdev, 1),
    "STDEV.P": _stat(statistics.pstdev, 1), "VAR": _stat(statistics.variance, 2), "VAR.S": _stat(statistics.variance, 2), "VAR.P": _stat(statistics.pvariance, 1),
    "LARGE": lambda *a: _kieme(a, True), "SMALL": lambda *a: _kieme(a, False), "RANK": _rang_eq, "RANK.EQ": _rang_eq,
    "PERCENTILE": lambda a, k: _centile(nombres([a]), num(k())), "PERCENTILE.INC": lambda a, k: _centile(nombres([a]), num(k())),
    "QUARTILE": lambda a, k: _centile(nombres([a]), num(k()) / 4), "QUARTILE.INC": lambda a, k: _centile(nombres([a]), num(k()) / 4),
    "SUMIF": lambda *a: sum(_pris((a[2] if len(a) > 2 else a[0])(), _filtre(a[:2]))), "SUMIFS": lambda *a: sum(_pris(a[0](), _filtre(a[1:]))),
    "COUNTIF": lambda *a: len(_filtre(a)), "COUNTIFS": lambda *a: len(_filtre(a)),
    "AVERAGEIF": lambda *a: _moy(_pris((a[2] if len(a) > 2 else a[0])(), _filtre(a[:2]))), "AVERAGEIFS": lambda *a: _moy(_pris(a[0](), _filtre(a[1:]))),
    "MAXIFS": lambda *a: max(_pris(a[0](), _filtre(a[1:])), default=0), "MINIFS": lambda *a: min(_pris(a[0](), _filtre(a[1:])), default=0),
    "IF": lambda *a: (a[1]() if vrai(a[0]()) else a[2]() if len(a) > 2 else False), "IFS": _si_multiple, "SWITCH": _selon,
    "IFERROR": _si_erreur(None), "IFNA": _si_erreur(("#N/A",)), "AND": _logique(all), "OR": _logique(any), "XOR": _logique(lambda l: sum(l) % 2 == 1),
    "NOT": _s(lambda v: not vrai(v)), "TRUE": lambda: True, "FALSE": lambda: False,
    "ISERROR": _est(lambda v, e: e is not None), "ISNA": _est(lambda v, e: e is not None and e.code == "#N/A"), "ISERR": _est(lambda v, e: e is not None and e.code != "#N/A"),
    "ISBLANK": _est(lambda v, e: v is None and e is None), "ISNUMBER": _est(lambda v, e: isinstance(v, (int, float)) and not isinstance(v, bool)),
    "ISTEXT": _est(lambda v, e: isinstance(v, str)), "ISLOGICAL": _est(lambda v, e: isinstance(v, bool)), "NA": lambda: (_ for _ in ()).throw(Erreur("#N/A")),
    "ABS": _math(abs), "INT": _math(math.floor), "SQRT": _math(math.sqrt), "EXP": _math(math.exp), "LN": _math(math.log), "LOG10": _math(math.log10),
    "LOG": lambda *a: _math(lambda x: math.log(x, num(_o(a, 1, 10))))(a[0]), "SIGN": _math(lambda x: (x > 0) - (x < 0)), "PI": lambda: math.pi,
    "SIN": _math(math.sin), "COS": _math(math.cos), "TAN": _math(math.tan), "ATAN": _math(math.atan), "RADIANS": _math(math.radians), "DEGREES": _math(math.degrees),
    "ROUND": _s(lambda x, n=0: _arrondi(x, n, 0)), "ROUNDUP": _s(lambda x, n=0: _arrondi(x, n, 1)), "ROUNDDOWN": _s(lambda x, n=0: _arrondi(x, n, -1)),
    "TRUNC": _s(lambda x, n=0: _arrondi(x, n, -1)), "MOD": _s(_mod), "POWER": _s(lambda x, y: _arith("^", x, y)), "QUOTIENT": _s(lambda x, y: int(_arith("/", x, y))),
    "CEILING": _plancher(1), "CEILING.MATH": _plancher(1), "FLOOR": _plancher(-1), "FLOOR.MATH": _plancher(-1),
    "VLOOKUP": lambda *a: _vh(a, True), "HLOOKUP": lambda *a: _vh(a, False), "INDEX": _index, "XLOOKUP": _xlookup,
    "MATCH": lambda *a: 1 + _cherche(a[0](), [x for l in grille(a[1]()) for x in l], int(num(_o(a, 2, 1) or 0))),
    "CHOOSE": lambda *a: a[int(num(a[0]()))]() if 1 <= num(a[0]()) < len(a) else (_ for _ in ()).throw(Erreur("#VALUE!")),
    "ROWS": lambda a: len(grille(a())), "COLUMNS": lambda a: len(grille(a())[0]), "UNIQUE": _unique, "TRANSPOSE": lambda a: [list(x) for x in zip(*grille(a()))],
    "CONCATENATE": lambda *a: "".join(txt(x()) for x in a), "CONCAT": lambda *a: "".join(txt(v) for v, _ in _plates(a)), "TEXTJOIN": _joindre,
    "LEFT": _s(lambda t, n=1: txt(t)[:int(num(n))]), "RIGHT": _s(lambda t, n=1: txt(t)[-int(num(n)):] if num(n) else ""), "MID": _s(lambda t, d, n: txt(t)[int(num(d)) - 1:int(num(d)) - 1 + int(num(n))]),
    "LEN": _s(lambda t: len(txt(t))), "UPPER": _s(lambda t: txt(t).upper()), "LOWER": _s(lambda t: txt(t).lower()), "PROPER": _s(lambda t: txt(t).title()),
    "TRIM": _s(lambda t: " ".join(txt(t).split(" ")) if "  " not in txt(t) and txt(t) == txt(t).strip() else re.sub(" +", " ", txt(t)).strip(" ")),
    "SUBSTITUTE": _substituer, "REPLACE": lambda t, d, n, x: (lambda s, i, k: s[:i - 1] + txt(x()) + s[i - 1 + k:])(txt(t()), int(num(d())), int(num(n()))),
    "REPT": _s(lambda t, n: txt(t) * min(int(num(n)), 32767)), "FIND": _texte_position(True), "SEARCH": _texte_position(False), "EXACT": _s(lambda a, b: txt(a) == txt(b)),
    "VALUE": _s(num), "TEXT": _texte_format, "T": _s(lambda v: v if isinstance(v, str) else ""), "N": _s(lambda v: 0 if isinstance(un(v), str) else num(v)),
    "CHAR": _s(lambda n: chr(int(num(n)))), "CODE": _s(lambda t: ord(txt(t)[0]) if txt(t) else (_ for _ in ()).throw(Erreur("#VALUE!"))),
    "TODAY": lambda: serie(dt.date.today()), "NOW": lambda: serie(dt.datetime.now()), "DATE": _s(_date), "TIME": _s(lambda h, m, s: (num(h) * 3600 + num(m) * 60 + num(s)) / 86400 % 1),
    "YEAR": _d("year"), "MONTH": _d("month"), "DAY": _d("day"), "HOUR": _d("hour"), "MINUTE": _d("minute"), "SECOND": _d("second"),
    "WEEKDAY": _s(lambda d, t=1: {1: (date(num(d)).weekday() + 1) % 7 + 1, 2: date(num(d)).weekday() + 1, 3: date(num(d)).weekday()}[int(num(t))]),
    "ISOWEEKNUM": _s(lambda d: date(num(d)).isocalendar()[1]), "EDATE": _s(_mois), "EOMONTH": _s(lambda d, n: _mois(d, n, True)), "DATEVALUE": _s(_lire_date),
    "DAYS": _s(lambda a, b: int(num(a)) - int(num(b))), "DATEDIF": _s(_datedif),
    "NETWORKDAYS": lambda *a: _ouvres(num(a[0]()), num(a[1]()), nombres(a[2:3])), "WORKDAY": lambda *a: _ouvre_apres(num(a[0]()), num(a[1]()), nombres(a[2:3])),
    "PMT": _s(_vpm), "FV": _s(_vc), "PV": _s(_va), "IPMT": _s(_amort), "PPMT": _s(lambda *a: _amort(*a, interet=False)),
    "NPV": lambda *a: (lambda t: sum(x / (1 + t) ** (i + 1) for i, x in enumerate(nombres(a[1:]))))(num(a[0]())), "IRR": lambda *a: _tri(nombres(a[:1])),
}


# ── Classeur ──────────────────────────────────────────────────────────────────
class Classeur:
    """Valeurs d'un classeur openpyxl. `avant` : dernières valeurs connues {(feuille, ligne, colonne): valeur}, pour ce qui ne se calcule pas ici."""

    def __init__(self, wb, avant: dict | None = None):
        self.wb, self.avant = wb, avant or {}
        self.noms = {n.casefold(): n for n in wb.sheetnames}
        self.memo: dict = {}
        self.encours: set = set()
        self.inconnues: set = set()
        self._cells = {ws.title: ws._cells for ws in wb.worksheets}
        self._taille = {ws.title: (ws.max_row, ws.max_column) for ws in wb.worksheets}

    def feuille(self, n: str) -> str:
        if n.casefold() not in self.noms:
            raise Erreur("#REF!")
        return self.noms[n.casefold()]

    def taille(self, f: str) -> tuple[int, int]:
        return self._taille.get(f, (1, 1))

    def nom(self, n: str, feuille: str) -> str | None:
        for d in (self.wb[feuille].defined_names, self.wb.defined_names):
            for k, v in d.items():
                if k.casefold() == n.casefold():
                    return v.attr_text
        return None

    def valeur(self, f: str, r: int, c: int):
        """Valeur calculée ; une erreur est rendue comme un objet Erreur, jamais levée."""
        cel = self._cells.get(f, {}).get((r, c))
        if cel is None:
            return None
        v = cel.value
        if cel.data_type != "f":
            if isinstance(v, (dt.date, dt.time, dt.timedelta)):
                return serie(v)
            if cel.data_type == "e":
                return Erreur(str(v))
            return v if v is None or isinstance(v, (int, float, bool)) else str(v)
        k = (f, r, c)
        if k in self.memo:
            return self.memo[k]
        if k in self.encours:
            return Erreur("#REF!")                      # référence circulaire
        self.encours.add(k)
        try:
            if not isinstance(v, str):
                raise Inconnue("matricielle") if not hasattr(v, "text") else Inconnue("matricielle")
            x = un(_Lecteur(self, f, v[1:], (r, c)).tout()())
            x = 0 if x is None else x
            if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
                x = Erreur("#NUM!")
        except Erreur as e:
            x = e
        except (Inconnue, RecursionError, KeyError, IndexError, TypeError, ValueError, AttributeError):
            self.inconnues.add(k)
            x = self.avant.get(k)
            if isinstance(x, (dt.date, dt.time, dt.timedelta)):
                x = serie(x)
            elif isinstance(x, str) and re.fullmatch(r"#[A-Z0-9/]+[!?]?", x):
                x = Erreur(x)
        finally:
            self.encours.discard(k)
        self.memo[k] = x
        return x
