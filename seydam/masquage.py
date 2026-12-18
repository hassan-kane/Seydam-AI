"""Masquage des données sensibles avant un envoi vers un modèle distant, et ré-injection dans la réponse affichée.

Tout se fait sur cette machine, sans modèle : expressions régulières, contrôles de validité (Luhn pour les cartes,
modulo 97 pour les IBAN et le numéro de sécurité sociale français) et entropie pour les clés et jetons. Chaque valeur
trouvée est remplacée par un jeton stable dans la conversation (« [EMAIL_1] », « [TEL_2] »…) : la même valeur garde le
même jeton d'un tour à l'autre, le modèle distant peut donc raisonner dessus sans jamais la voir. Les jetons présents
dans sa réponse sont remplacés par les valeurs d'origine avant affichage (ou avant d'exécuter un outil sur cette machine).

La table jeton → valeur ne vit qu'en mémoire, le temps de la réponse : elle n'est jamais écrite sur le disque ni dans
un journal (seuls des compteurs par type, sans valeur, sont journalisés).
"""
from __future__ import annotations

import ipaddress
import json
import math
import re
from collections import Counter

# Types détectés, dans l'ordre d'application (les plus spécifiques d'abord : une clé contient des chiffres, une IBAN aussi…)
TYPES = ("CLE", "EMAIL", "IBAN", "CARTE", "NIR", "TEL", "IP")
LIBELLES = {"CLE": "clé ou jeton", "EMAIL": "adresse e-mail", "IBAN": "IBAN", "CARTE": "numéro de carte", "NIR": "n° de sécurité sociale",
            "TEL": "téléphone", "IP": "adresse IP"}
JETON_RE = re.compile(r"\[(?:" + "|".join(TYPES) + r")_\d{1,4}\]")
# début de jeton en fin de morceau de flux (« [EMA », « [EMAIL_1 ») : retenu jusqu'au morceau suivant
_DEBUT_RE = re.compile(r"\[(?:[A-Z]{0,5}(?:_\d{0,4})?)?$")

# ── Motifs ────────────────────────────────────────────────────────────────────
_EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}(?![\w-])")
_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?(?![A-Za-z0-9])")
_CARTE = re.compile(r"(?<![\d.,])(?:\d[ -]?){12,18}\d(?![\d.,]\d)")
# NIR : sexe, année, mois (01-12, 20-42 ou 50-99 pour certains cas), département (2A/2B), commune, ordre, clé facultative
_NIR = re.compile(r"(?<![\d])[12][ .]?\d{2}[ .]?(?:0[1-9]|1[0-2]|[2-9]\d)[ .]?(?:\d{2}|2[AB])[ .]?\d{3}[ .]?\d{3}(?:[ .]?\d{2})?(?!\d)", re.I)
# téléphones : français (0X XX XX XX XX, +33 X XX…) et internationaux (+CC suivi de 7 à 14 chiffres groupés)
_TEL = re.compile(r"(?<![\w+])(?:(?:\+|00)33[ .-]?\(?0?\)?[ .-]?[1-9](?:[ .-]?\d{2}){4}|0[1-9](?:[ .-]?\d{2}){4}"
                  r"|\+(?!33)[1-9]\d{0,2}(?:[ .-]?\(?\d{1,4}\)?){2,5}\d)(?![\w])")
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.]*\d)")
_IPV6 = re.compile(r"(?<![:\w])(?=[0-9A-Fa-f:]*:[0-9A-Fa-f:]*:)[0-9A-Fa-f:]{3,39}(?![:\w])")  # validé ensuite (ipaddress)
# clés et jetons de formats connus, puis chaînes longues à forte entropie
_CLES_CONNUES = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"
    r"|\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"           # JWT
    r"|\b(?:sk|pk|rk)-(?:[A-Za-z0-9]+-)*[A-Za-z0-9_-]{16,}"                  # clés « sk-… »
    r"|\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}"
    r"|\bxox[abprs]-[A-Za-z0-9-]{10,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{30,}\b|\bglpat-[A-Za-z0-9_-]{20,}")
_LONGUE = re.compile(r"(?<![A-Za-z0-9_+/=-])[A-Za-z0-9_+/=-]{24,}(?![A-Za-z0-9_+/=-])")
# mot-clé suivi d'une valeur (« password: … », « token=… ») : la valeur est un secret quelle que soit son entropie
_SECRET_NOMME = re.compile(r"(?i)\b(?:password|passwd|mot de passe|mdp|secret|token|jeton|api[_ -]?key|cl[ée] d'api)\s*[:=]\s*[\"']?([^\s\"']{6,})")


def entropie(s: str) -> float:
    """Entropie de Shannon en bits par caractère."""
    if not s:
        return 0.0
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


def luhn(num: str) -> bool:
    """Contrôle de Luhn (numéros de carte bancaire)."""
    d = [int(c) for c in re.sub(r"\D", "", num)]
    if len(d) < 13 or len(d) > 19:
        return False
    total = 0
    for i, x in enumerate(reversed(d)):
        if i % 2:
            x *= 2
            if x > 9:
                x -= 9
        total += x
    return total % 10 == 0


def iban_ok(s: str) -> bool:
    """Contrôle modulo 97 d'un IBAN (ISO 13616)."""
    s = re.sub(r"\s", "", s).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", s):
        return False
    r = s[4:] + s[:4]
    return int("".join(str(int(c, 36)) for c in r)) % 97 == 1


def nir_ok(s: str) -> bool:
    """Numéro de sécurité sociale français : 13 chiffres (Corse : 2A → 19, 2B → 18), clé = 97 − (numéro mod 97)."""
    t = re.sub(r"[ .]", "", s).upper()
    if len(t) not in (13, 15):
        return False
    corps, cle = t[:13], t[13:]
    num = corps.replace("2A", "19").replace("2B", "18") if corps[5:7] in ("2A", "2B") else corps
    if not num.isdigit():
        return False
    if not cle:
        return True   # sans clé : la forme suffit (sexe, mois, département)
    return 97 - int(num) % 97 == int(cle)


def _ip_ok(s: str) -> bool:
    try:
        ip = ipaddress.ip_address(s)
    except ValueError:
        return False
    return not (ip.version == 4 and s.count(".") == 3 and s.startswith("0."))


def _cle_ok(s: str) -> bool:
    """Chaîne longue qui ressemble à un secret : lettres ET chiffres, forte entropie, pas un mot composé ni un chemin."""
    if len(s) < 24 or not re.search(r"\d", s) or not re.search(r"[A-Za-z]", s):
        return False
    if re.fullmatch(r"[a-z]+(?:[-_][a-z0-9]+)+", s):     # identifiant-avec-tirets
        return False
    if s.count("/") > 2:                                    # chemin
        return False
    seuil = 3.0 if re.fullmatch(r"[0-9a-fA-F]+", s) else 3.6   # hexadécimal : alphabet de 16 signes
    return entropie(s) >= seuil


def trouver(texte: str, types: tuple[str, ...] | None = None) -> list[tuple[int, int, str, str]]:
    """Données sensibles d'un texte : [(début, fin, type, valeur)], sans chevauchement (le premier type de TYPES l'emporte)."""
    types = tuple(types or TYPES)
    pris: list[tuple[int, int]] = []
    out: list[tuple[int, int, str, str]] = []

    def libre(a, b):
        return all(b <= x or a >= y for x, y in pris)

    def garder(a, b, t, v):
        if libre(a, b):
            pris.append((a, b)); out.append((a, b, t, v))

    if "CLE" in types:
        for m in _CLES_CONNUES.finditer(texte):
            garder(m.start(), m.end(), "CLE", m.group(0))
        for m in _SECRET_NOMME.finditer(texte):
            garder(m.start(1), m.end(1), "CLE", m.group(1))
    if "EMAIL" in types:
        for m in _EMAIL.finditer(texte):
            garder(m.start(), m.end(), "EMAIL", m.group(0))
    if "IBAN" in types:
        for m in _IBAN.finditer(texte):
            if iban_ok(m.group(0)):
                garder(m.start(), m.end(), "IBAN", m.group(0))
    if "CARTE" in types:
        for m in _CARTE.finditer(texte):
            v = m.group(0).strip(" -")
            if luhn(v) and len(set(re.sub(r"\D", "", v))) > 1:
                garder(m.start(), m.start() + len(v), "CARTE", v)
    if "NIR" in types:
        for m in _NIR.finditer(texte):
            if nir_ok(m.group(0)):
                garder(m.start(), m.end(), "NIR", m.group(0))
    if "TEL" in types:
        for m in _TEL.finditer(texte):
            if 8 <= len(re.sub(r"\D", "", m.group(0))) <= 15:
                garder(m.start(), m.end(), "TEL", m.group(0))
    if "IP" in types:
        for rx in (_IPV4, _IPV6):
            for m in rx.finditer(texte):
                if _ip_ok(m.group(0)):
                    garder(m.start(), m.end(), "IP", m.group(0))
    if "CLE" in types:
        for m in _LONGUE.finditer(texte):
            if _cle_ok(m.group(0)):
                garder(m.start(), m.end(), "CLE", m.group(0))
    return sorted(out)


class Table:
    """Correspondance jeton ↔ valeur pour une conversation (en mémoire seulement)."""

    def __init__(self):
        self.par_valeur: dict[str, str] = {}
        self.par_jeton: dict[str, str] = {}
        self.compte: Counter = Counter()

    def jeton(self, t: str, v: str) -> str:
        if v not in self.par_valeur:
            self.compte[t] += 1
            j = f"[{t}_{self.compte[t]}]"
            self.par_valeur[v], self.par_jeton[j] = j, v
        return self.par_valeur[v]

    def __len__(self):
        return len(self.par_jeton)


def masquer_texte(texte: str, table: Table, types: tuple[str, ...] | None = None) -> tuple[str, Counter]:
    """Remplace les données sensibles par des jetons. Renvoie (texte masqué, nombre d'éléments masqués par type)."""
    if not texte or not isinstance(texte, str):
        return texte, Counter()
    vus: Counter = Counter()
    parts, i = [], 0
    for a, b, t, v in trouver(texte, types):
        parts.append(texte[i:a]); parts.append(table.jeton(t, v)); i = b
        vus[t] += 1
    parts.append(texte[i:])
    return "".join(parts), vus


def masquer_corps(body: dict, table: Table, types: tuple[str, ...] | None = None) -> tuple[dict, Counter]:
    """Copie masquée d'un corps de requête /v1/chat/completions : contenu des messages (texte et parties texte), arguments
    des appels d'outils, « prompt » et « input ». Le corps d'origine n'est pas modifié."""
    b = json.loads(json.dumps(body))
    total: Counter = Counter()

    def m(s):
        out, c = masquer_texte(s, table, types)
        total.update(c)
        return out
    for msg in b.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        c = msg.get("content")
        if isinstance(c, str):
            msg["content"] = m(c)
        elif isinstance(c, list):
            for part in c:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    part["text"] = m(part["text"])
        for tc in msg.get("tool_calls") or []:
            fn = (tc or {}).get("function") or {}
            if isinstance(fn.get("arguments"), str):
                fn["arguments"] = m(fn["arguments"])
    for k in ("prompt", "input"):
        if isinstance(b.get(k), str):
            b[k] = m(b[k])
        elif isinstance(b.get(k), list):
            b[k] = [m(x) if isinstance(x, str) else x for x in b[k]]
    return b, total


def reinjecter(texte: str, table: Table | dict | None, json_echappe: bool = False) -> str:
    """Remplace les jetons par les valeurs d'origine. json_echappe : le texte est du JSON brut (relais /v1)."""
    if not texte or not table:
        return texte
    par_jeton = table.par_jeton if isinstance(table, Table) else table
    if not par_jeton:
        return texte

    def rep(m):
        v = par_jeton.get(m.group(0))
        if v is None:
            return m.group(0)
        return json.dumps(v, ensure_ascii=False)[1:-1] if json_echappe else v
    return JETON_RE.sub(rep, texte)


class Reinjecteur:
    """Ré-injection au fil d'un flux : un jeton coupé entre deux morceaux (« [EMA » puis « IL_1] ») est retenu."""

    def __init__(self, table: Table | None, json_echappe: bool = False):
        self.table, self.json, self.reste = table, json_echappe, ""

    def __call__(self, morceau: str) -> str:
        if not self.table or not len(self.table):
            return morceau
        txt = self.reste + (morceau or "")
        m = _DEBUT_RE.search(txt[-12:]) if "[" in txt[-12:] else None
        if m:
            cut = len(txt) - (len(txt[-12:]) - m.start())
            txt, self.reste = txt[:cut], txt[cut:]
        else:
            self.reste = ""
        return reinjecter(txt, self.table, self.json)

    def fin(self) -> str:
        r, self.reste = self.reste, ""
        return reinjecter(r, self.table, self.json)
