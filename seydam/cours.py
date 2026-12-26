"""Apprendre dans une discussion : un plan de chapitres et de leçons, puis des exercices corrigés en les exécutant.

Un cours appartient à une conversation (cours/<conversation>.json). Le modèle propose le plan et les exercices avec deux
outils, et Seydam demande lui-même les exercices après chaque leçon (donner), car un modèle local oublie souvent l'outil et les écrit
en toutes lettres. Seydam vérifie : la solution d'un exercice de code est exécutée dans le laboratoire (labo.py) avant de le montrer,
et la réponse de la personne est jugée par l'exécution, pas par l'avis du modèle. Solutions et tests ne quittent le serveur
qu'à la demande."""
from __future__ import annotations

import ast
import json
import re
import threading
import time
import uuid

from . import labo
from .config import P

NIVEAUX = ("debutant", "intermediaire", "avance")
_verrou = threading.RLock()


class CoursError(ValueError):
    pass


# ── Rangement ─────────────────────────────────────────────────────────────────
def _fichier(cid: str):
    if not re.fullmatch(r"[\w-]{1,64}", cid or ""):
        raise CoursError("Ce cours n'existe pas.")
    return P.home / "cours" / f"{cid}.json"


def lire(cid: str) -> dict | None:
    try:
        return json.loads(_fichier(cid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _ecrire(cid: str, c: dict) -> None:
    f = _fichier(cid)
    f.parent.mkdir(parents=True, exist_ok=True)
    c["maj"] = time.time()
    neuf = f.with_suffix(f".{uuid.uuid4().hex[:6]}.neuf")
    neuf.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    neuf.replace(f)


def supprimer(cid: str) -> None:
    try:
        _fichier(cid).unlink(missing_ok=True)
    except CoursError:
        pass


def _lecons(c: dict):
    for i, ch in enumerate(c["chapitres"], 1):
        for j, l in enumerate(ch["lecons"], 1):
            yield f"{i}.{j}", l


def _exos(c: dict, n: str) -> list[dict]:
    return [e for e in c["exercices"].values() if e["lecon"] == n]


def _acquise(c: dict, n: str, l: dict) -> bool:
    x = _exos(c, n)
    return bool(l.get("faite") or (x and all(e["etat"] == "reussi" for e in x)))


CACHES = ("solution", "tests", "attendu", "bonne", "entree")


def _public(e: dict) -> dict:
    return {k: v for k, v in e.items() if k not in CACHES} | ({"solution": solution(e)} if e["etat"] in ("reussi", "vu") else {})


def solution(e: dict) -> str:
    return e["choix"][e["bonne"]] if e["genre"] == "choix" else e.get("solution") or e.get("attendu") or ""


# ── Cours de langue : pratique en conversation ────────────────────────────────
_LANGUES = {   # langues que le mode conversation sait pratiquer, nommées dans les 13 langues de l'interface
    "en": "anglais|english|englisch|inglés|inglês|inglese|engels|ingilizce|angielski|английский|英语|英語|الإنجليزية",
    "es": "espagnol|spanish|spanisch|español|espanhol|spagnolo|spaans|ispanyolca|hiszpański|испанский|西班牙语|スペイン語|الإسبانية",
    "de": "allemand|german|deutsch|alemán|alemão|tedesco|duits|almanca|niemiecki|немецкий|德语|ドイツ語|الألمانية",
    "it": "italien|italian|italienisch|italiano|italiaans|italyanca|włoski|итальянский|意大利语|イタリア語|الإيطالية",
    "pt": "portugais|portuguese|portugiesisch|portugués|português|portoghese|portugees|portekizce|portugalski|португальский|葡萄牙语|ポルトガル語|البرتغالية",
    "fr": "français|french|französisch|francés|francês|francese|frans|fransızca|francuski|французский|法语|フランス語|الفرنسية",
    "ar": "arabe|arabic|arabisch|árabe|arabo|arapça|arabski|арабский|阿拉伯语|アラビア語|العربية"}
# ce qui peut accompagner le nom de la langue dans la matière : « Italian cooking » ou « Histoire de l'arabe » ne sont pas des cours de langue
_AUTOUR = re.compile(r"^(apprendre|cours|langue|l|le|la|d|de|du|des|les|bases?|initiation|introduction|à|au|en|a|pour|débutants?|intermédiaire|avancé|affaires|professionnel|courant|voyage|conversation|parlé|moderne|standard|"
                     r"learn(ing)?|the|language|course|basics?|of|to|for|beginners?|intermediate|advanced|business|everyday|spoken|modern|"
                     r"lernen|sprache|kurs|für|anfänger|fortgeschrittene|aprender|idioma|curso|básico|principiantes|iniciantes|negocios|negócios|imparare|lingua|corso|base|principianti|affari|per|"
                     r"leren|taal|cursus|voor|beginners|öğren(mek|iyorum)?|dersi|başlangıç|język|nauka|kurs|dla|początkujących|язык|курс|для|начинающих|[abc][0-2]|\d+)$")


def langue_apprise(c: dict) -> str | None:
    """Langue enseignée par ce cours, si la conversation sait la pratiquer."""
    m = c["matiere"].lower().replace("i̇", "i")
    for code, noms in _LANGUES.items():
        for nom in noms.split("|"):
            if not nom.isascii() and not re.search(r"[a-z]", nom) and nom in m and len(m) <= len(nom) + 8:
                return code
            reste = re.sub(rf"(?<!\w){re.escape(nom)}(?!\w)", " ", m)
            if reste != m and all(_AUTOUR.match(x) for x in re.findall(r"\w+", reste)):
                return code
    return None


def pratique(c: dict, n: str) -> dict:
    """Conversations faites sur la leçon n. Rangées par titre : un plan refait les garde."""
    l = dict(_lecons(c)).get(n)
    return (c.get("pratiques") or {}).get(l["titre"].lower(), {}) if l else {}


def noter_pratique(cid: str, n: str, tours: int, erreurs: list[dict], mots: list[dict]) -> dict | None:
    with _verrou:
        c = lire(cid)
        l = c and dict(_lecons(c)).get(n)
        if not l or not tours:
            return c
        p = c.setdefault("pratiques", {}).setdefault(l["titre"].lower(), {"tours": 0, "erreurs": [], "mots": []})
        vues = {e["said"].lower() for e in erreurs}
        p.update(tours=p["tours"] + tours, date=time.time(), erreurs=([e for e in p["erreurs"] if e["said"].lower() not in vues] + erreurs)[-20:],
                 mots=(p["mots"] + [m["word"] for m in mots if m["word"] not in p["mots"]])[-40:])
        _ecrire(cid, c)
        return c


def retirer_erreur(cid: str, dit: str) -> None:
    """« J'avais dit autre chose » : la phrase a été mal reconnue, elle ne revient pas dans les exercices."""
    with _verrou:
        c = lire(cid)
        for p in ((c or {}).get("pratiques") or {}).values():
            p["erreurs"] = [e for e in p["erreurs"] if e["said"].lower() != dit.lower()]
        if c:
            _ecrire(cid, c)


def _consigne_langue(c: dict, n: str) -> str:
    """Pour un cours de langue : de vraies questions de langue, qui reprennent les fautes faites en conversation."""
    if not langue_apprise(c):
        return ""
    e = pratique(c, n).get("erreurs") or []
    return ("\n\nC'est un cours de langue : kind est obligatoirement \"choice\". Un seul de ces formats : une phrase à trou notée ___ (les réponses sont les mots du trou, un seul est correct), "
            "le sens d'un mot ou d'une phrase, ou la réplique qui répond à une question donnée. Trois réponses : la bonne, et deux clairement fausses (faute de grammaire nette ou sens tout autre), jamais une variante acceptable. "
            "Si deux réponses se disent mais que l'une est plus polie ou plus naturelle, l'énoncé précise ce qu'on cherche (« la plus polie »). N'écris pas la bonne réponse dans l'énoncé."
            + (" En conversation, la personne a fait ces fautes ; construis la question sur l'une d'elles, avec une autre phrase : "
               + " ; ".join(f"« {x['said'][:120]} » au lieu de « {x['fix'][:120]} »" for x in e[-6:]) if e else ""))


def vue(c: dict) -> dict:
    """Le cours pour l'écran, sans les réponses."""
    ls = list(_lecons(c))
    return {"matiere": c["matiere"], "niveau": c["niveau"], "but": c["but"], "courante": c.get("courante"), "prerequis": c.get("prerequis"), "langue": langue_apprise(c),
            "chapitres": [{"titre": ch["titre"], "lecons": [{"n": f"{i}.{j}", "titre": l["titre"], "vue": bool(l.get("vue")), "acquise": _acquise(c, f"{i}.{j}", l), "pratique": pratique(c, f"{i}.{j}").get("tours", 0),
                                                            "exercices": len(_exos(c, f"{i}.{j}")), "reussis": sum(e["etat"] == "reussi" for e in _exos(c, f"{i}.{j}"))}
                                                           for j, l in enumerate(ch["lecons"], 1)]} for i, ch in enumerate(c["chapitres"], 1)],
            "faites": sum(_acquise(c, n, l) for n, l in ls), "total": len(ls), "exercices": {k: _public(e) for k, e in c["exercices"].items()}}


def lister(owner: str | None) -> list[dict]:
    out = []
    for f in (P.home / "cours").glob("*.json"):
        c = lire(f.stem)
        if c and c.get("owner") == owner:
            v = vue(c)
            out.append({"id": f.stem, "maj": c.get("maj", 0), **{k: v[k] for k in ("matiere", "niveau", "faites", "total")}})
    return sorted(out, key=lambda x: -x["maj"])


# ── Plan ──────────────────────────────────────────────────────────────────────
def _t(v, n: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _titre(l: str) -> str:
    """Titre de leçon seul : sans numéro (mis par l'écran), sans la phrase que certains modèles ajoutent après deux-points."""
    l = re.sub(r"^((leçon|lesson|lección|lektion|lezione|lição)\s*)?\d+(\.\d+)*\s*[.):–-]?\s+", "", l, flags=re.I) or l
    tete, sep, _reste = l.partition(" : ") if " : " in l else l.partition(": ")
    return tete if sep and len(l) > 60 and len(tete) > 3 else l


def _prerequis(v) -> list[dict]:
    """Notions à connaître avant le cours : [{"titre", "pourquoi", "etat"}] (etat : None, « connu » ou « revu »)."""
    out, vus = [], set()
    for x in (v if isinstance(v, list) else [])[:10]:
        t = _titre(_t(x.get("title") if isinstance(x, dict) else x, 100))
        if t and t.lower() not in vus:
            vus.add(t.lower())
            out.append({"titre": t, "pourquoi": _t(x.get("why"), 200) if isinstance(x, dict) else "", "etat": None})
    return out[:6]


def _deja_su(owner: str | None, l: list[dict]) -> list[dict]:
    """Notion validée par un examen passé (cours entier ou une de ses leçons) : cochée d'avance."""
    from . import examen
    su = {t.lower() for x in examen.acquis(owner) for t in (x["matiere"], *x["notions"])}
    for x in l:
        if any(re.search(rf"\b{re.escape(s)}\b", x["titre"].lower()) for s in su if len(s) > 2):
            x["etat"] = "connu"
    return l


def prerequis(cid: str, i: int, etat: str | None) -> dict:
    """La personne connaît déjà cette notion, ou vient d'en demander le rappel."""
    with _verrou:
        c = lire(cid)
        l = (c or {}).get("prerequis") or []
        if not 0 <= i < len(l) or etat not in (None, "connu", "revu"):
            raise CoursError("Notion introuvable.")
        l[i]["etat"] = etat
        _ecrire(cid, c)
    return c


def creer(cid: str, owner: str | None, a: dict) -> dict:
    chapitres = []
    for ch in (a.get("chapters") if isinstance(a.get("chapters"), list) else [])[:20]:
        if not isinstance(ch, dict):
            continue
        ls = [_t(l.get("title") if isinstance(l, dict) else l, 200) for l in (ch.get("lessons") if isinstance(ch.get("lessons"), list) else [])[:15]]
        ls = [_titre(l) for l in ls if l and not re.match(r"(exercices?|exercises?|ejercicios?|exercícios?|esercizi|übung(en)?)\b", _titre(l), re.I)]   # chaque leçon a déjà les siens
        if ls and _t(ch.get("title"), 120):
            chapitres.append({"titre": re.sub(r"^((chapitre|chapter)\s*)?\d+\s*[.):–-]?\s*", "", _t(ch["title"], 120), flags=re.I) or _t(ch["title"], 120), "lecons": [{"titre": l} for l in ls]})
    if not _t(a.get("subject"), 80) or sum(len(c["lecons"]) for c in chapitres) < 3:
        raise CoursError("Plan incomplet : donne la matière et au moins 3 leçons, rangées en chapitres.")
    c = {"owner": owner, "matiere": _t(a["subject"], 80), "niveau": a.get("level") if a.get("level") in NIVEAUX else "debutant", "but": _t(a.get("goal"), 300),
         "chapitres": chapitres, "prerequis": _deja_su(owner, _prerequis(a.get("prerequisites"))), "exercices": {}, "courante": None, "cree": time.time()}
    with _verrou:
        ancien = lire(cid)
        if ancien and ancien.get("pratiques"):
            c["pratiques"] = ancien["pratiques"]
        if ancien:   # plan refait : ce qui est déjà acquis sous le même titre le reste
            etats = {x["titre"].lower(): x["etat"] for x in ancien.get("prerequis") or []}
            for x in c["prerequis"]:
                x["etat"] = etats.get(x["titre"].lower()) or x["etat"]
            faits = {l["titre"].lower(): l for n, l in _lecons(ancien) if _acquise(ancien, n, l) or l.get("vue")}
            for _n, l in _lecons(c):
                if (v := faits.get(l["titre"].lower())):
                    l.update({k: v[k] for k in ("vue", "faite") if k in v})
        _ecrire(cid, c)
    if ancien and [l["titre"] for _n, l in _lecons(ancien)] != [l["titre"] for _n, l in _lecons(c)]:
        from . import examen
        examen.supprimer(cid)   # plan changé : l'examen repart de zéro, les notions déjà acquises restent au profil
    return c


def plan_ecrit(texte: str) -> tuple[dict | None, str]:
    """Plan que le modèle a écrit en toutes lettres au lieu d'appeler l'outil → (arguments, texte sans le plan)."""
    fin = texte.find('"chapters"')
    for i in [m.start() for m in re.finditer(r"\{", texte[:max(fin, 0)])]:
        try:
            a, j = json.JSONDecoder(strict=False).raw_decode(texte, i)
        except ValueError:
            continue
        a = a["arguments"] if isinstance(a.get("arguments"), dict) else a
        if isinstance(a.get("chapters"), list):
            reste = re.sub(r"```\w*\s*$", "", texte[:i]).rstrip() + "\n\n" + re.sub(r"^[\s}\]]*(```)?", "", texte[j:])
            return a, re.sub(r"\n{3,}", "\n\n", reste).strip()
    return None, texte


async def planifier(cid: str, owner: str | None, runtime: dict, demande: str, texte: str):
    """Aucun cours créé alors que la personne en ouvre un : le plan écrit dans la réponse, sinon demandé directement. Événements d'outil."""
    import asyncio

    from . import contexte, router
    yield {"type": "tool_start", "name": "create_course", "args": {}}
    a, reste = plan_ecrit(texte)
    c, pourquoi = None, ""
    for _essai in range(3):
        try:
            if a is None:
                f = OUTIL_PLAN["function"]["parameters"]["properties"]
                brut = await contexte._demander(runtime, {"messages": [{"role": "user", "content": "Prépare le plan d'un cours complet pour la demande ci-dessous. Réponds par un seul objet JSON, sans rien autour, dans la langue de la demande : "
                    'subject (la matière, courte), level (debutant, intermediaire ou avance), goal, prerequisites (liste de {"title", "why"}), chapters (liste de {"title", "lessons": [titres]}). prerequisites : ' + f["prerequisites"]["description"] + ". chapters : " + f["chapters"]["description"] + "\n\n[Demande]\n" + demande[:3000]
                    + (f"\n\nTon premier plan a été refusé : {pourquoi}" if pourquoi else "")}], "max_tokens": 3500, "temperature": 0.3, "chat_template_kwargs": router.reasoning_kwargs(runtime.get("model"), False)})
                a = plan_ecrit(brut)[0]
            c = await asyncio.to_thread(creer, cid, owner, a or {})
            break
        except CoursError as x:
            a, pourquoi = None, str(x)
        except Exception as x:  # noqa: BLE001 - la réponse reste telle quelle
            pourquoi = str(x)
            break
    if c:
        yield {"type": "tool_end", "name": "create_course", "summary": f"{c['matiere']} · {sum(len(x['lecons']) for x in c['chapitres'])} leçons", "cours": True}
        if reste != texte:
            yield {"type": "replace", "text": reste}
    else:
        yield {"type": "tool_end", "name": "create_course", "summary": "aucun plan utilisable", "stderr": pourquoi[:1500]}


def ouvrir(cid: str, n: str) -> dict | None:
    """La personne commence (ou reprend) la leçon n."""
    with _verrou:
        c = lire(cid)
        l = c and dict(_lecons(c)).get(n)
        if not l:
            return None
        c["courante"] = n
        l["vue"] = True
        _ecrire(cid, c)
        return c


def oublier_exercices(cid: str, ids: list[str]) -> None:
    """Réponse régénérée : ses exercices partent avec elle, sauf ceux déjà réussis."""
    with _verrou:
        c = lire(cid)
        if c and any(c["exercices"].get(i, {}).get("etat", "reussi") != "reussi" for i in ids):
            c["exercices"] = {k: e for k, e in c["exercices"].items() if k not in ids or e["etat"] == "reussi"}
            _ecrire(cid, c)


def marquer(cid: str, n: str, faite: bool) -> dict:
    with _verrou:
        c = lire(cid)
        l = c and dict(_lecons(c)).get(n)
        if not l:
            raise CoursError("Cette leçon n'existe pas.")
        l["faite"] = bool(faite)
        _ecrire(cid, c)
        return c


# ── Exercices ─────────────────────────────────────────────────────────────────
_CALCUL = r'''
import json, re, sys
from sympy import simplify, N, S
from sympy.parsing.sympy_parser import parse_expr, standard_transformations, implicit_multiplication_application, convert_xor
d = json.loads(sys.stdin.read())
def lire(t):
    t = re.sub(r"(?<=\d),(?=\d)", ".", t.strip().strip("$")).replace("−", "-").replace("×", "*").replace("·", "*").replace("÷", "/").replace("π", "pi").replace("√", "sqrt").replace("²", "**2").replace("³", "**3")
    if "=" in t: t = t.split("=")[-1]
    return parse_expr(t, transformations=standard_transformations + (implicit_multiplication_application, convert_xor))
try:
    a, b = lire(d["reponse"]), lire(d["attendu"])
    ok = a == b or simplify(a - b) == 0
    if not ok and not (a.free_symbols or b.free_symbols):
        x, y = complex(N(a)), complex(N(b))
        ok = abs(x - y) <= d["tolerance"] * max(abs(y), 1e-12)
    print("OUI" if ok else "NON")
except Exception:
    print("ILLISIBLE")
'''


def _nombre(t: str) -> float | None:
    try:
        return float(re.sub(r"(?<=\d),(?=\d)", ".", t.strip().replace("−", "-")).replace(" ", ""))
    except ValueError:
        return None


def _juger_calcul(reponse: str, attendu: str, tolerance: float) -> bool | None:
    """None : réponse illisible."""
    a, b = _nombre(reponse), _nombre(attendu)
    if a is not None and b is not None:
        return abs(a - b) <= tolerance * max(abs(b), 1e-12)
    if not labo.prete("python"):
        return re.sub(r"\s", "", reponse).lower() == re.sub(r"\s", "", attendu).lower()
    r = labo.executer("python", _CALCUL, json.dumps({"reponse": reponse[:500], "attendu": attendu, "tolerance": tolerance}), duree=30, qui="cours")
    m = re.findall(r"^(OUI|NON|ILLISIBLE)$", "\n".join(e["x"] for e in r["elements"] if e["t"] == "out"), re.M)
    return {"OUI": True, "NON": False}.get(m[-1]) if m else None


def _sortie(r: dict) -> str:
    t = "\n".join(e["x"] for e in r["elements"] if e["t"] in ("out", "latex"))
    t += "".join("\n" + "|".join(e["cols"]) + "\n" + "\n".join("|".join(map(str, l)) for l in e["lignes"]) for e in r["elements"] if e["t"] == "table")
    return "\n".join(l.rstrip() for l in t.strip().splitlines())


def _juger_code(e: dict, code: str) -> tuple[bool, dict]:
    """Avec des tests : ils sont ajoutés au code et doivent passer. Sans : la sortie doit être celle de la solution."""
    r = labo.executer(e["langue"], code + ("\n\n" + e["tests"] if e.get("tests") else ""), e.get("entree") or "", duree=30, qui="cours")
    return r["ok"] and (bool(e.get("tests")) or _sortie(r) == e["attendu"]), r


def _md(v, n: int) -> str:
    """Texte du modèle ; certains écrivent les retours à la ligne deux fois échappés."""
    t = str(v or "").strip()
    return (t if "\n" in t else re.sub(r"\\n(?![a-z])", "\n", t))[:n]


def _noms_caches(e: dict) -> list[str]:
    """Noms exigés par les tests Python que ni l'énoncé ni le départ n'annoncent : la personne ne pourrait pas les deviner."""
    import builtins
    try:
        arbre = ast.parse(e["tests"])
    except SyntaxError:
        return []
    noms = [n for n in ast.walk(arbre) if isinstance(n, ast.Name)]
    connus = {n.id for n in noms if not isinstance(n.ctx, ast.Load)} | set(dir(builtins)) | {(a.asname or a.name).split(".")[0] for n in ast.walk(arbre) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names} \
        | {n.name for n in ast.walk(arbre) if isinstance(n, (ast.FunctionDef, ast.ClassDef))} | {n.arg for n in ast.walk(arbre) if isinstance(n, ast.arg)}
    dit = set(re.findall(r"\w+", e["enonce"] + "\n" + e["depart"]))
    return sorted({n.id for n in noms} - connus - dit)


def ranger(cid: str, e: dict) -> None:
    with _verrou:
        c = lire(cid)
        if c:
            c["exercices"][e["id"]] = e
            _ecrire(cid, c)


_LETTRE = re.compile(r"^\W*(?:(?:option|choix|réponse|answer|choice)\s+)?([A-H])\s*[).:]\s*", re.I)


def _sans_lettres(a: dict) -> None:
    """« A) 20 », « Option B : … » : la page mélange les réponses, leurs lettres et leur copie dans l'énoncé partent."""
    choix = a.get("choices")
    if a.get("kind") != "choice" or not isinstance(choix, list) or not all(isinstance(x, str) for x in choix):
        return
    lettres = [m.group(1).upper() if (m := _LETTRE.match(x)) else "" for x in choix]
    if len(choix) > 1 and lettres == list("ABCDEFGH"[:len(choix)]):
        nus, rep = [_LETTRE.sub("", x).strip() for x in choix], str(a.get("answer") or "").strip()
        if rep in [x.strip() for x in choix]:
            a["answer"] = nus[[x.strip() for x in choix].index(rep)]
        elif re.fullmatch(r"\W*[A-H]\W*", rep, re.I) and (k := "ABCDEFGH".find(re.sub(r"\W", "", rep).upper())) < len(nus):
            a["answer"] = nus[k]
        a["choices"] = choix = nus
    if isinstance(a.get("statement"), str):
        lignes = a["statement"].split("\n")
        copie = [i for i, x in enumerate(lignes) if _LETTRE.sub("", re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", x)).strip() in {y.strip() for y in choix}]
        if len(copie) == len(choix):
            a["statement"] = "\n".join(x for i, x in enumerate(lignes) if i not in copie).strip()


def _sans_reponse(enonce: str) -> str:
    """Retire de l'énoncé la ligne « Réponse attendue : 60 % (arrondi à l'entier) » : seule la précision entre parenthèses reste."""
    def un(m):
        p = re.search(r"\(([^()]*)\)", m[0].split(":", 1)[1])
        return f"Réponse : {p[1].strip()}." if p and not re.fullmatch(r"[\d\s.,%€$/=+-]*", p[1]) else ""
    return re.sub(r"(?im)^[\W_]*(?:réponse|solution(?=[ \t]+(?:attendue|correcte|exacte|finale))|answer|expected answer|respuesta|lösung)(?:[ \t]+(?:attendue|correcte|exacte|finale))?[\W_]*?:.*\d.*$", un, enonce).strip()


def exercice(cid: str, a: dict, garder: bool = True, lecon: str | None = None) -> dict:
    """Vérifie l'exercice proposé par le modèle, puis le range. Une erreur revient au modèle, qui le corrige."""
    c = lire(cid)
    if not c:
        raise CoursError("Il n'y a pas encore de cours dans cette conversation.")
    genre = {"code": "code", "calculation": "calcul", "choice": "choix"}.get(a.get("kind"))
    _sans_lettres(a)
    enonce = _sans_reponse(_md(a.get("statement"), 6000))
    if not genre or not enonce:
        raise CoursError("Exercice incomplet : donne kind (code, calculation ou choice) et statement.")
    e = {"id": uuid.uuid4().hex[:10], "genre": genre, "titre": _t(a.get("title"), 120), "enonce": enonce, "indice": _md(a.get("hint"), 1500),
         "explication": "", "lecon": lecon or c.get("courante") or "1.1", "etat": "a_faire", "essais": 0}
    if not e["titre"]:
        raise CoursError("Il manque title : un titre court.")
    if any(x["titre"].lower() == e["titre"].lower() or x["enonce"] == enonce for x in _exos(c, e["lecon"])):
        raise CoursError(f"L'exercice « {e['titre']} » existe déjà : propose une autre idée, avec un autre titre.")
    if genre == "choix":
        choix = [_t(x, 400) for x in a.get("choices") or [] if _t(x, 400)][:8]
        bonne = a.get("answer")
        i = choix.index(_t(bonne, 400)) if _t(bonne, 400) in choix else None
        if i is None or len(choix) < 2 or len(set(choix)) != len(choix):
            raise CoursError("choices doit contenir 2 à 8 réponses différentes, et answer recopier exactement la bonne.")
        if langue_apprise(c):
            nus = [re.sub(r"[\W_]+", " ", x).strip().casefold() for x in choix]
            if len(set(nus)) != len(nus):
                raise CoursError("Des réponses ne diffèrent que par la ponctuation ou les majuscules : fais-les différer par les mots.")
            if len(nus[i]) > 12 and nus[i] in re.sub(r"[\W_]+", " ", enonce).casefold():
                raise CoursError("L'énoncé contient déjà la bonne réponse : retire-la, avec un trou ou une situation à la place.")
        e.update(choix=choix, bonne=i)
    elif genre == "calcul":
        e["attendu"] = str(a.get("answer") if a.get("answer") is not None else "").strip()[:500]
        try:
            e["tolerance"] = min(max(float(a.get("tolerance") or 0.01), 0), 0.2)
        except (TypeError, ValueError):
            e["tolerance"] = 0.01
        if not e["attendu"] or not _juger_calcul(e["attendu"], e["attendu"], e["tolerance"]):
            raise CoursError("answer doit être un nombre ou une expression lisible par sympy (ex. 3*x**2, sqrt(2)/2), sans unité.")
        e["solution"] = str(a.get("solution") or "").strip()[:4000]
    else:
        langue = labo.ALIAS.get(str(a.get("language") or "").lower(), str(a.get("language") or "").lower())
        if not labo.prete(langue):
            raise CoursError("Ce langage n'est pas installé dans le laboratoire : " + (", ".join(labo.langues_pretes()) or "aucun ne l'est, propose plutôt un exercice choice ou calculation") + ".")
        e.update(langue=langue, depart=str(a.get("starter") or "")[:20_000], solution=str(a.get("solution") or "").strip()[:20_000], tests=str(a.get("tests") or "").strip()[:20_000],
                 entree=str(a.get("input") or "")[:20_000])
        if not e["solution"]:
            raise CoursError("Donne solution : elle est exécutée pour vérifier que l'exercice est faisable.")
        if langue == "python" and (caches := _noms_caches(e)):
            raise CoursError("tests utilise des noms que l'énoncé n'annonce pas : " + ", ".join(caches) + ". Donne ces noms dans statement ou dans starter.")
        r = labo.executer(langue, e["solution"] + ("\n\n" + e["tests"] if e["tests"] else ""), e["entree"], duree=30, qui="cours")
        if not r["ok"]:
            raise CoursError("Ta solution ne passe pas : corrige-la ou corrige tests, puis repropose l'exercice.\n" + labo.texte(r, 1500))
        e["attendu"] = _sortie(r)
        if not e["tests"] and not e["attendu"]:
            raise CoursError("Sans tests, la solution doit afficher un résultat à comparer.")
        if e["depart"].strip() and _juger_code(e, e["depart"])[0]:
            e["depart"] = ""   # il contenait la réponse : la personne part d'une page blanche
            if langue == "python" and (caches := _noms_caches(e)):
                raise CoursError("Le code de départ réussit déjà : retire ce que la personne doit trouver, et annonce ces noms dans statement : " + ", ".join(caches) + ".")
    if garder:
        ranger(cid, e)
    return e


def essayer(cid: str, eid: str, reponse) -> dict:
    """→ {reussi, resultat (laboratoire) ou None, illisible, exercice, cours}"""
    c = lire(cid)
    e = c and c["exercices"].get(eid)
    if not e:
        raise CoursError("Cet exercice n'existe pas.")
    r, ok = None, False
    if e["genre"] == "choix":
        ok = reponse == e["bonne"]
    elif not str(reponse or "").strip():
        raise CoursError("Écris d'abord ta réponse.")
    elif e["genre"] == "calcul":
        ok = _juger_calcul(str(reponse), e["attendu"], e["tolerance"])
        if ok is None:
            return {"reussi": False, "illisible": True, "resultat": None, "exercice": _public(e), "cours": vue(c)}
    else:
        ok, r = _juger_code(e, str(reponse))
    with _verrou:
        c = lire(cid)
        e = c["exercices"][eid]
        e["essais"] += e["etat"] != "reussi"
        e["dernier"] = reponse if isinstance(reponse, int) else str(reponse)[:20_000]
        if ok and e["etat"] == "a_faire":
            e["etat"] = "reussi"
        _ecrire(cid, c)
    return {"reussi": bool(ok), "illisible": False, "resultat": r, "exercice": _public(e), "cours": vue(c)}


def reveler(cid: str, eid: str) -> dict:
    with _verrou:
        c = lire(cid)
        e = c and c["exercices"].get(eid)
        if not e:
            raise CoursError("Cet exercice n'existe pas.")
        if e["etat"] == "a_faire":
            e["etat"] = "vu"
            _ecrire(cid, c)
        return {"exercice": _public(e), "cours": vue(c)}


# ── Ce que le modèle reçoit ───────────────────────────────────────────────────
OUTIL_PLAN = {"type": "function", "function": {"name": "create_course", "description":
    "Crée un cours suivi dans cette conversation : un sommaire de chapitres et de leçons, où la personne avance à son rythme avec des exercices corrigés. "
    "Appelle-le quand elle veut apprendre une matière (« je veux apprendre Python », « apprends-moi les probabilités »), pas pour une simple question ni une explication ponctuelle.",
    "parameters": {"type": "object", "properties": {
        "subject": {"type": "string"}, "level": {"type": "string", "enum": list(NIVEAUX)}, "goal": {"type": "string", "description": "ce que la personne veut savoir faire, si elle l'a dit"},
        "prerequisites": {"type": "array", "description": "Notions que les leçons supposent connues et n'expliquent pas elles-mêmes, 6 au plus, de la plus importante à la moins importante (pour l'intelligence artificielle : fonctions, vecteurs et matrices, probabilités de base, bases de Python). why : à quoi elle sert dans CE cours, en une phrase simple. Liste vide si aucune n'est vraiment nécessaire",
                          "items": {"type": "object", "properties": {"title": {"type": "string"}, "why": {"type": "string"}}, "required": ["title", "why"]}},
        "chapters": {"type": "array", "description": "4 à 10 chapitres, des bases aux projets, 2 à 6 leçons par chapitre. Titres concrets qui disent ce qu'on saura faire, sans numéro. Aucune leçon sur l'installation ni sur l'histoire de la matière : tout s'exécute déjà ici, et la première leçon fait pratiquer. Aucune leçon « Exercices » : chaque leçon en a déjà",
                     "items": {"type": "object", "properties": {"title": {"type": "string"}, "lessons": {"type": "array", "items": {"type": "string"}}}, "required": ["title", "lessons"]}}},
        "required": ["subject", "level", "prerequisites", "chapters"]}}}
OUTIL_EXO = {"type": "function", "function": {"name": "create_exercise", "description":
    "Donne un exercice interactif de la leçon en cours. Seydam l'affiche, corrige la réponse en l'exécutant et note le résultat : n'écris ni l'énoncé ni la solution dans ta réponse. "
    "kind=code : la personne complète un programme ; solution est exécutée d'abord. tests : lignes ajoutées après son code, dans le même langage (en Python, des assert avec un message utile) ; "
    "sans tests, sa sortie doit être identique à celle de solution, donc précise dans l'énoncé ce qu'il faut afficher. kind=calculation : answer est un nombre ou une expression (syntaxe sympy), sans unité ; "
    "dis l'unité et l'arrondi dans l'énoncé. kind=choice : choices, et answer recopie la bonne réponse.",
    "parameters": {"type": "object", "properties": {
        "kind": {"type": "string", "enum": ["code", "calculation", "choice"]}, "title": {"type": "string"}, "statement": {"type": "string", "description": "énoncé en Markdown"},
        "language": {"type": "string"}, "starter": {"type": "string", "description": "code de départ à compléter"}, "tests": {"type": "string"}, "input": {"type": "string", "description": "entrée standard"},
        "choices": {"type": "array", "items": {"type": "string"}}, "answer": {"type": "string"}, "tolerance": {"type": "number", "description": "écart relatif accepté, 0.01 par défaut"},
        "solution": {"type": "string", "description": "code : programme complet ; calcul : raisonnement"}, "hint": {"type": "string"}}, "required": ["kind", "title", "statement"]}}}


def outils(c: dict | None, lecon: bool = False) -> list[dict]:
    if not c:
        return [OUTIL_PLAN]
    if lecon:   # leçon : du texte seulement, les exercices viennent après
        return []
    o = json.loads(json.dumps(OUTIL_EXO))
    pretes = [l for l in labo.langues_pretes() if l != "smiles"]
    if pretes:
        o["function"]["parameters"]["properties"]["language"]["enum"] = pretes
    else:   # rien à exécuter : calculs et choix seulement
        o["function"]["parameters"]["properties"]["kind"]["enum"] = ["calculation", "choice"]
    return [o, OUTIL_PLAN]


def consigne(c: dict) -> str:
    """Ne change pas d'un message à l'autre : le moteur local garde ses calculs. Ce qui bouge est dans situation()."""
    niveau = {"debutant": "débutant", "intermediaire": "intermédiaire", "avance": "avancé"}[c["niveau"]]
    plan = "\n".join(f"{i}. {ch['titre']} : " + " ; ".join(f"{i}.{j} {l['titre']}" for j, l in enumerate(ch["lecons"], 1)) for i, ch in enumerate(c["chapitres"], 1))
    return (f"[Cours suivi] Tu es le professeur de cette conversation. Matière : {c['matiere']}. Niveau : {niveau}." + (f" But : {c['but']}." if c["but"] else "") + f"\nPlan :\n{plan}\n"
            "Quand une leçon commence : 1) dis en une phrase à quoi elle sert ; 2) explique une idée à la fois, avec des mots simples et un exemple concret par idée ; "
            "3) mets les exemples de code dans des blocs complets et courts, avec leur langage : la personne les modifie et les exécute sur place ; les formules en LaTeX ; "
            "4) signale une erreur fréquente ; 5) termine par « À retenir » en 2 ou 3 points. Une leçon tient en 250 à 500 mots, sans déborder sur la suivante. Tutoie la personne si vous parlez français. "
            "Les exemples de code s'exécutent tels quels, sans Internet, sans fichier et sans rien installer. Pas de dates ni d'anecdotes historiques dont tu n'es pas certain. "
            "N'écris aucun exercice dans la leçon : Seydam les affiche juste après, sous ton texte. Hors leçon, si la personne demande un exercice, appelle create_exercise. "
            "Après une erreur, ne donne pas la solution : pointe l'endroit précis et pose une question ou un indice. Après deux échecs, réexplique autrement avec un exemple plus simple. "
            "Ne dis jamais qu'une réponse est juste ou fausse de tête : fie-toi au résultat de Seydam, ou vérifie avec run_code. "
            "Rappel rapide d'une notion préalable : 120 à 200 mots, seulement l'essentiel utile à ce cours, un exemple concret, puis une question courte pour vérifier que c'est compris. "
            "Si une leçon s'appuie sur une notion que la personne n'a pas vue, dis-le en une phrase et propose ce rappel. "
            "Si la personne pose une question, réponds-y, puis propose de reprendre là où elle en était.")


def situation(c: dict) -> str:
    n, v = c.get("courante"), vue(c)
    ls = dict(_lecons(c))
    x = [e for e in c["exercices"].values() if e["lecon"] == n]
    dit = {"a_faire": "pas encore réussi", "reussi": "réussi", "vu": "solution regardée"}
    durs = [e["titre"] for e in c["exercices"].values() if e["lecon"] != n and (e["etat"] == "vu" or e["essais"] > 2)][-4:]
    return (f"[Cours : {v['faites']}/{v['total']} leçons acquises. " + (f"Leçon en cours : {n} {ls[n]['titre']}." if n in ls else "Aucune leçon commencée : invite à commencer la 1.1.")
            + (" Exercices : " + " ; ".join(f"« {e['titre']} » {dit[e['etat']]}, {e['essais']} essai(s)" for e in x) + "." if x else "")
            + (" Notions préalables : " + " ; ".join(f"{p['titre']} ({ {'connu': 'connue', 'revu': 'revue'}.get(p['etat'], 'pas encore vue') })" for p in c["prerequis"]) + "." if c.get("prerequis") else "")
            + (" A eu du mal avec : " + ", ".join(durs) + "." if durs else "") + "]")


# ── Exercices demandés par Seydam ─────────────────────────────────────────────
def _consigne_exo(c: dict, texte: str, deja: list[dict], rang: int) -> str:
    pretes = [l for l in labo.langues_pretes() if l != "smiles"]
    niveau = {"debutant": "débutant", "intermediaire": "intermédiaire", "avance": "avancé"}[c["niveau"]]
    code = ('- "code" : un programme à compléter. Champs : language (' + ", ".join(pretes) + "), starter (départ à compléter, avec un commentaire là où il faut écrire), solution (programme complet et juste), "
            "tests (lignes ajoutées après le code : en Python des assert, chacun avec un message qui aide). Si l'exercice demande d'afficher, laisse tests vide : la sortie sera comparée à celle de solution. "
            "Pas d'aléatoire, pas de fichier, pas d'Internet.\n") if pretes else ""
    return ("Tu prépares UN exercice interactif sur la leçon ci-dessous. Réponds par un seul objet JSON, sans rien autour, écrit dans la langue de la leçon (tutoiement en français).\n"
            'Champs communs, tous obligatoires : kind, title (court), statement (énoncé en Markdown, complet, sans la réponse ; il donne les noms des variables et fonctions attendus), hint (un indice, sans la réponse).\nkind, au choix :\n' + code +
            '- "calculation" : une valeur ou une formule à trouver. Champs : answer (nombre ou expression en syntaxe sympy, sans unité, ex. "3*x**2" ou "0.25"), solution (le raisonnement). L\'énoncé dit l\'unité et l\'arrondi attendus. Une seule question.\n'
            '- "choice" : 3 ou 4 réponses. Champs : choices (liste), answer (copie exacte de la bonne), solution (pourquoi).\n'
            "Préfère " + ("code pour la programmation, calculation pour les sciences" if pretes else "calculation") + " ; choice seulement pour une notion sans calcul ni code.\n"
            f"Matière : {c['matiere']}. Niveau : {niveau}. " + ("Exercice facile : une seule idée, tout de suite faisable. " if rang == 1 else "Exercice un peu plus exigeant : il combine deux idées de la leçon. ") + "N'utilise que ce que la leçon a expliqué."
            + ("\nÀ ne pas refaire : " + " ; ".join(f"{e['titre']} ({e['enonce'][:160]})" for e in deja[-6:]) if deja else "") + "\n\n[Leçon]\n" + texte[:9000])


async def _relire(runtime: dict, a: dict, demander) -> None:
    """Deuxième avis : le modèle résout l'exercice sans voir la réponse. En désaccord, l'exercice est refusé (énoncé ambigu ou réponse fausse).
    Le code n'en a pas besoin : sa solution est exécutée."""
    import asyncio
    genre, enonce = a.get("kind"), _md(a.get("statement"), 6000)
    if genre == "choice":
        choix = [_t(x, 400) for x in a["choices"]]
        brut = await demander(enonce + "\n\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(choix, 1)) + "\n\nRésous d'abord, brièvement. Puis, sur la dernière ligne : REPONSE: suivi de tous les numéros "
                              "exacts, séparés par des virgules (plusieurs si plusieurs choix sont vrais ou équivalents, 0 si aucun).", 1200)
        m = re.findall(r"R[ÉE]PONSE\W*([\d, ]+)", brut, re.I)
        if m and {int(x) for x in re.findall(r"\d+", m[-1])} != {choix.index(_t(a["answer"], 400)) + 1}:
            raise CoursError(f"À la relecture, les choix justes sont : {m[-1].strip()}. Il en faut un seul, celui d'answer : corrige answer, ou les choix équivalents.")
    elif genre == "calculation":
        brut = await demander(enonce + "\n\nRésous d'abord, brièvement. Puis, sur la dernière ligne : REPONSE: suivi du seul résultat en syntaxe sympy, sans unité ni texte.", 1200)
        m = re.findall(r"R[ÉE]PONSE[*\s]*:[*\s]*([^\n]+)", brut, re.I)
        if m and await asyncio.to_thread(_juger_calcul, m[-1].strip(" *`$.")[:300], str(a["answer"]), 0.02) is False:
            raise CoursError(f"À la relecture, le résultat trouvé est {m[-1].strip()[:200]} et non {a['answer']}. Vérifie le calcul, et que l'énoncé ne pose qu'une question précise.")


def _format(genre: str | None) -> dict:
    """Forme imposée à la réponse par le moteur local : un objet JSON complet, du genre voulu."""
    t = {"type": "string"}
    champs = {"kind": {"enum": [genre] if genre else ["code", "calculation", "choice"] if [l for l in labo.langues_pretes() if l != "smiles"] else ["calculation", "choice"]}, "title": t, "statement": t}
    if genre != "choice":
        champs |= {"language": t, "starter": t, "tests": t}
    champs |= {"choices": {"type": "array", "items": t, **({"minItems": 3, "maxItems": 4} if genre == "choice" else {"maxItems": 4})}, "answer": t, "solution": t, "hint": t}
    return {"type": "json_schema", "json_schema": {"name": "exercice", "schema": {"type": "object", "properties": champs, "required": ["kind", "title", "statement", "answer", "solution", *(["choices"] if genre else [])]}}}


async def fabriquer(cid: str, runtime: dict, consigne: str, lecon: str, genre: str | None = None) -> tuple[dict | None, str]:
    """Un exercice demandé au modèle, vérifié puis relu, sans le ranger → (exercice ou None, pourquoi). Trois essais au plus."""
    import asyncio

    import httpx

    from . import contexte, router
    messages, pourquoi = [{"role": "user", "content": consigne}], ""
    forme = {} if runtime.get("remote") else {"response_format": _format(genre)}

    async def demander(quoi, jetons, chaleur=0.1, **plus):
        return await contexte._demander(runtime, {"messages": [{"role": "user", "content": quoi}] if isinstance(quoi, str) else quoi, "max_tokens": jetons, "temperature": chaleur, **plus,
                                                  "chat_template_kwargs": router.reasoning_kwargs(runtime.get("model"), False)})
    for _essai in range(3):
        try:
            brut = await demander(messages, 2500, 0.4 + 0.2 * _essai, **forme)
        except Exception as x:  # noqa: BLE001 - la leçon reste, sans exercice
            return None, str(x)
        i, j = brut.find("{"), brut.rfind("}")
        try:
            a = json.loads(brut[i:j + 1], strict=False)
            e = await asyncio.to_thread(exercice, cid, a if isinstance(a, dict) else {}, False, lecon)
            try:
                await _relire(runtime, a, demander)
            except httpx.HTTPError:   # relecture impossible : l'exercice a déjà passé les contrôles
                pass
            return e, ""
        except (CoursError, labo.LaboError) as x:
            pourquoi = str(x)
        except ValueError:
            pourquoi = "Ce n'est pas un objet JSON valide."
        messages = [messages[0], {"role": "assistant", "content": brut[:6000]}, {"role": "user", "content": f"Refusé : {pourquoi}\nRenvoie l'objet JSON corrigé, seul."}]
    return None, pourquoi


async def donner(cid: str, runtime: dict, texte: str, combien: int):
    """Demande au modèle `combien` exercices sur la leçon, un par un, et garde ceux qui passent la vérification. Événements d'outil."""
    import asyncio
    for k in range(combien):
        c = lire(cid)
        if not c:
            return
        n = c.get("courante") or "1.1"
        yield {"type": "tool_start", "name": "create_exercise", "args": {}}
        e, pourquoi = await fabriquer(cid, runtime, _consigne_exo(c, texte, _exos(c, n), 1 if combien > 1 and k == 0 else 2) + _consigne_langue(c, n), n, "choice" if langue_apprise(c) else None)
        if e:
            await asyncio.to_thread(ranger, cid, e)
        yield {"type": "tool_end", "name": "create_exercise", "summary": e["titre"] if e else "aucun exercice fiable trouvé", **({"exercice": e["id"]} if e else {"stderr": pourquoi[:1500]})}
