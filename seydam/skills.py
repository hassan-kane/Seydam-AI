"""Compétences : un savoir-faire décrit, sans réentraîner le modèle.

Une compétence = nom, description, consignes, exemples de référence (questions/réponses), sources de connaissances liées,
outils autorisés et tests d'évaluation (questions + critères de réussite). Elle s'améliore par ses exemples, par les
corrections de l'utilisateur (kits/learn.py, rangées par compétence) et se mesure avec ses tests (bouton « Évaluer »).

Dans la discussion, « @nom » appelle la compétence comme un agent : consignes et exemples en tête, sources liées consultées,
outils limités à ceux qu'elle autorise. Une compétence marquée « choix automatique » est aussi prise quand la question
correspond clairement à sa description et à ses exemples (seuil prudent, écart net avec la suivante).

Fichier : ~/.seydam-ai/skills.json. Chaque compétence a un propriétaire (« owner ») ; partage par compte ou visibilité « tous ».
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
import uuid

from . import fichiers
from . import knowledge
from .config import P
from .kits.retrieval import tokenize

_LOCK = threading.RLock()
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
MENTION_RE = re.compile(r"(?<![\w@./])@([a-z0-9][a-z0-9-]{1,31})\b", re.I)
# outils qu'une compétence peut autoriser (clés des capacités) ; « mcp » = tous les outils connectés, « mcp:<source> » = une source
TOOLS = {"web": "Recherche web", "docs": "Documents", "knowledge": "Encyclopédie", "code": "Code", "data": "Données",
         "memory": "Mémoire", "mcp": "Outils connectés"}
CRITERIA = {"contains": "contient", "absent": "ne contient pas", "regex": "expression régulière", "cites": "cite une source",
            "judge": "jugé par le modèle"}
LIMITS = {"examples": 20, "tests": 30, "criteria": 8}


class SkillError(Exception):
    pass


def _file():
    return P.home / "skills.json"


def load_all() -> list[dict]:
    try:
        return fichiers.lire_json(_file())
    except (OSError, ValueError):
        return []


def save_all(items: list[dict]) -> None:
    P.home.mkdir(parents=True, exist_ok=True)
    fichiers.ecrire(_file(), json.dumps(items, ensure_ascii=False, indent=1))


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:32].strip("-")
    return s if len(s) >= 2 else (s + "-competence")[:32]


def _text(v, n: int) -> str:
    return str(v or "").strip()[:n]


def validate(data: dict) -> dict:
    name = _text(data.get("name"), 60)
    if not name:
        raise SkillError("Donne un nom à la compétence.")
    slug = _text(data.get("slug"), 32).lower() or slugify(name)
    if not SLUG_RE.match(slug):
        raise SkillError("Le nom d'appel (@…) ne peut contenir que des lettres minuscules sans accent, des chiffres et des tirets (2 à 32).")
    examples = []
    for e in (data.get("examples") or [])[:LIMITS["examples"]]:
        q, a = _text(e.get("question"), 2000), _text(e.get("answer"), 4000)
        if q and a:
            examples.append({"question": q, "answer": a})
    tools = []
    for t in data.get("tools") or []:
        t = str(t)
        if t in TOOLS or re.fullmatch(r"mcp:[A-Za-z0-9_-]{1,32}", t):
            tools.append(t)
    sources = []
    for r in data.get("sources") or []:
        r = str(r)
        if r == "docs" or re.fullmatch(r"(collection|zim):[A-Za-z0-9_.-]{1,64}", r):
            sources.append(r)
    tests = []
    for t in (data.get("tests") or [])[:LIMITS["tests"]]:
        q = _text(t.get("question"), 2000)
        crit = []
        for c in (t.get("criteria") or [])[:LIMITS["criteria"]]:
            if c.get("type") in CRITERIA:
                v = _text(c.get("value"), 500)
                if c["type"] == "regex":
                    try:
                        re.compile(v)
                    except re.error as e:
                        raise SkillError(f"Expression régulière invalide « {v} » : {e}") from e
                if v or c["type"] == "cites":
                    crit.append({"type": c["type"], "value": v})
        if q and crit:
            tests.append({"question": q, "criteria": crit})
    return {"name": name, "slug": slug, "description": _text(data.get("description"), 400), "instructions": _text(data.get("instructions"), 8000),
            "examples": examples, "tools": list(dict.fromkeys(tools)), "sources": list(dict.fromkeys(sources)), "tests": tests,
            "auto": bool(data.get("auto", False)), "visibility": data.get("visibility") if data.get("visibility") in ("privé", "tous") else "privé",
            "icon": _text(data.get("icon"), 24) or "sparkles"}


# ── Droits ────────────────────────────────────────────────────────────────────
def visible(user) -> list[dict]:
    return [s for s in load_all() if knowledge.can(s, user)]


def get(sid: str) -> dict | None:
    return next((s for s in load_all() if s["id"] == sid), None)


def by_slug(slug: str, user) -> dict | None:
    """Ses propres compétences d'abord, puis celles partagées."""
    mine = [s for s in visible(user) if s["slug"] == slug.lower()]
    own = [s for s in mine if knowledge.can(s, user, "edit")]
    return (own or mine or [None])[0]


def _slug_taken(slug: str, owner: str | None, skip: str | None = None) -> bool:
    from . import auth
    uid = owner or auth.legacy_owner()
    return any(s["slug"] == slug and s["id"] != skip and auth.owner_of(s) == uid for s in load_all())


def create(data: dict, owner: str | None, kit: str | None = None) -> dict:
    v = validate(data)
    with _LOCK:
        base, n = v["slug"], 2
        while _slug_taken(v["slug"], owner):
            v["slug"] = f"{base[:29]}-{n}"; n += 1
        s = {"id": uuid.uuid4().hex[:12], **v, "owner": owner, "shares": {}, "created": time.time(), "updated": time.time(),
             "kit": kit, "evals": []}
        items = load_all(); items.append(s); save_all(items)
    return s


def update(sid: str, data: dict) -> dict:
    with _LOCK:
        items = load_all()
        s = next((x for x in items if x["id"] == sid), None)
        if not s:
            raise SkillError("Compétence introuvable.")
        v = validate({**s, **data})
        if _slug_taken(v["slug"], s.get("owner"), skip=sid):
            raise SkillError(f"Tu as déjà une compétence appelée @{v['slug']}.")
        s.update(v, updated=time.time())
        save_all(items)
        return s


def delete(sid: str) -> None:
    with _LOCK:
        items = load_all()
        if not any(x["id"] == sid for x in items):
            raise SkillError("Compétence introuvable.")
        save_all([x for x in items if x["id"] != sid])


def public(s: dict, user=None) -> dict:
    from .kits import learn
    last = (s.get("evals") or [None])[-1]
    return {**{k: v for k, v in s.items() if k != "evals"}, "lastEval": last and {k: last[k] for k in ("score", "passed", "total", "ts")},
            "evalHistory": [{"score": e["score"], "ts": e["ts"]} for e in (s.get("evals") or [])[-10:]],
            "learned": len(learn.for_skill(s["id"])), "mine": user is None or knowledge.can(s, user, "edit"),
            "sourceNames": {r: knowledge.describe_ref(r) for r in s.get("sources") or []}}


# ── Dans la discussion ────────────────────────────────────────────────────────
def find_mention(text: str, user) -> tuple[dict | None, str]:
    """« @nom » dans le message : (compétence, texte sans la mention)."""
    for m in MENTION_RE.finditer(text or ""):
        s = by_slug(m[1], user)
        if s:
            clean = (text[:m.start()] + text[m.end():]).strip()
            return s, re.sub(r"\s{2,}", " ", clean)
    return None, text


def strip_mention(text: str, skill: dict) -> str:
    return re.sub(rf"(?<![\w@./])@{re.escape(skill['slug'])}\b\s*", "", text or "", flags=re.I).strip() or text


def _keywords(s: dict) -> list[str]:
    return [s["name"] + ". " + s.get("description", ""), *[e["question"] for e in s.get("examples") or []],
            *[t["question"] for t in s.get("tests") or []]]


def score(question: str, s: dict) -> float:
    """Pertinence d'une compétence pour une question, entre 0 et 1 (mots communs, et sens si le modèle d'embeddings est là)."""
    q = set(tokenize(question))
    if len(q) < 2:
        return 0.0
    nom, dit = tokenize(s.get("name") or "")[:2], tokenize(question)
    if len(nom) == 2 and any(dit[i:i + 2] == nom for i in range(len(dit))):   # « Fais le compte rendu… » et la compétence « Compte rendu en trois parties »
        return 0.9
    texts = _keywords(s)
    lex = max((len(q & set(tokenize(t))) / len(q) for t in texts), default=0.0)
    common = max((len(q & set(tokenize(t))) for t in texts), default=0)
    if common < 2:
        lex = 0.0
    sem = 0.0
    try:
        from .kits import embedder
        vecs = embedder.embed([f"task: search result | query: {question}", *[f"title: none | text: {t}" for t in texts]])
        if vecs is not None:
            sem = float(max(vecs[1:] @ vecs[0]))
    except Exception:  # noqa: BLE001 — le choix automatique ne doit jamais bloquer une réponse
        sem = 0.0
    return max(lex, (sem - 0.35) / 0.45 if sem > 0.35 else 0.0)


def auto_pick(question: str, user, threshold: float = 0.6, margin: float = 0.15) -> tuple[dict | None, float]:
    """Compétence choisie d'office seulement si elle est clairement pertinente (seuil, et écart avec la deuxième)."""
    cands = sorted(((score(question, s), s) for s in visible(user) if s.get("auto")), key=lambda x: -x[0])
    if not cands or cands[0][0] < threshold:
        return None, 0.0
    if len(cands) > 1 and cands[0][0] - cands[1][0] < margin:
        return None, 0.0
    return cands[0][1], round(cands[0][0], 2)


def prompt(s: dict) -> str:
    """Consignes ajoutées au message système quand la compétence est active."""
    parts = [f"Compétence active : « {s['name']} »" + (f" — {s['description']}" if s.get("description") else "") + "."]
    if s.get("instructions"):
        parts.append("Consignes de la compétence (à suivre en priorité) :\n" + s["instructions"])
    if s.get("examples"):
        ex = "\n\n".join(f"Question : {e['question']}\nRéponse attendue : {e['answer']}" for e in s["examples"][:8])
        parts.append("Exemples de référence (imite leur forme, leur ton et leur niveau de détail ; ne les recopie pas s'ils ne répondent pas à la question) :\n" + ex)
    if s.get("sources"):
        parts.append("Sources de connaissances de la compétence : " + ", ".join(knowledge.describe_ref(r) for r in s["sources"])
                     + ". Appuie-toi sur leurs passages et cite-les [n].")
    return "\n\n".join(parts)


def allowed_kits(s: dict, kits: dict) -> dict:
    """Capacités utilisables pendant la compétence : celles activées ET autorisées par la compétence (vision, voix et
    apprentissage ne sont pas des outils et restent comme réglés)."""
    allow = set(s.get("tools") or [])
    return {k: bool(v) and (k in allow or k in ("vision", "voice", "learn")) for k, v in kits.items()}


def mcp_allowed(s: dict, fname: str) -> bool:
    tools = set(s.get("tools") or [])
    if "mcp" in tools:
        return True
    parts = fname.split("__")
    return len(parts) >= 3 and f"mcp:{parts[1]}" in tools


# ── Évaluation ────────────────────────────────────────────────────────────────
def _norm(t: str) -> str:
    t = unicodedata.normalize("NFD", (t or "").lower())
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn"))


JUDGE = ("Tu évalues la réponse d'un assistant. Critère : {crit}\n\nQuestion : {q}\n\nRéponse :\n{a}\n\n"
         "La réponse respecte-t-elle le critère ? Réponds uniquement OUI ou NON.")


async def check(criteria: list[dict], question: str, answer: str, sources: list[dict], judge) -> list[dict]:
    """Vérifie chaque critère ; « judge » est une fonction asynchrone (prompt → texte) qui interroge le modèle."""
    out = []
    from .agent import strip_think
    ans = strip_think(answer)
    for c in criteria:
        t, v = c["type"], c.get("value") or ""
        if t == "contains":
            ok = _norm(v) in _norm(ans)
        elif t == "absent":
            ok = _norm(v) not in _norm(ans)
        elif t == "regex":
            ok = bool(re.search(v, ans, re.I | re.S))
        elif t == "cites":
            ok = bool(sources) and bool(re.search(r"\[\d+\]", ans))
        else:
            verdict = await judge(JUDGE.format(crit=v, q=question[:1500], a=ans[:6000]))
            ok = _norm(verdict).strip().startswith("oui")
        out.append({**c, "ok": ok})
    return out


async def evaluate(s: dict, ask, judge, on_progress=None) -> dict:
    """Lance chaque test : ask(question) → (réponse, sources). Score = tests réussis / tests (tous critères vérifiés)."""
    results = []
    for i, t in enumerate(s.get("tests") or []):
        try:
            answer, sources = await ask(t["question"])
            checks = await check(t["criteria"], t["question"], answer, sources, judge)
            err = None
        except Exception as e:  # noqa: BLE001
            answer, checks, err = "", [{**c, "ok": False} for c in t["criteria"]], str(e)
        r = {"question": t["question"], "answer": answer[:4000], "checks": checks, "ok": all(c["ok"] for c in checks), "error": err}
        results.append(r)
        if on_progress:
            await on_progress(i, r)
    passed = sum(r["ok"] for r in results)
    total = len(results)
    return {"score": round(100 * passed / total) if total else 0, "passed": passed, "total": total, "results": results, "ts": time.time()}


def record_eval(sid: str, result: dict) -> None:
    with _LOCK:
        items = load_all()
        s = next((x for x in items if x["id"] == sid), None)
        if s:
            s["evals"] = (s.get("evals") or [])[-19:] + [result]
            save_all(items)


def last_eval(sid: str) -> dict | None:
    s = get(sid)
    return (s.get("evals") or [None])[-1] if s else None
