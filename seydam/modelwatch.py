"""Veille des modèles : une fois par jour (désactivable), regarde les nouveaux GGUF publiés sur Hugging Face par des
organisations fiables (liste modifiable) et les modèles en tendance, et propose ceux qui tiennent sur CETTE machine et
apportent quelque chose par rapport aux modèles installés. Ne télécharge jamais rien : l'utilisateur clique sur Installer.
Requêtes publiques et anonymes uniquement (aucune donnée sur l'utilisateur).

Règle « apporte quelque chose » (fonction pure `assess`, testée) — un candidat doit d'abord :
  - tenir sur la machine : l'optimiseur trouve une disposition (VRAM, hybride ou CPU) pour au moins une quantification,
    avec une vitesse estimée ≥ max(2 tok/s, moitié de la vitesse visée par l'objectif) et assez d'espace disque ;
  - être chargeable : architecture connue du moteur installé, ou d'une version plus récente de llama.cpp (« mise à jour ») ;
  - ne pas être déjà installé (même dépôt ou même modèle de base), ni écarté par l'utilisateur.
Puis apporter au moins une de ces choses, dans cet ordre (la première trouvée est la raison affichée) :
  1. nouveau rôle   : il couvre la vision, le code ou le raisonnement, qu'aucun modèle installé (utilisable) ne couvre ;
  2. plus récent    : même famille qu'un modèle installé (ex. LFM2 → LFM3, Qwen3 → Qwen4), version plus élevée que tous
                      les modèles installés de cette famille, et qualité estimée au moins égale au meilleur d'entre eux − 6 ;
  3. plus rapide    : pour un rôle qu'il partage avec un modèle installé, qualité estimée ≥ celle du meilleur installé − 2
                      et vitesse estimée ≥ 1,5 × la sienne (meilleur rapport vitesse/taille) ;
  4. contexte long  : pour un rôle partagé, contexte maximal ≥ 2 × celui du meilleur installé, qualité ≥ la sienne − 5.
La qualité estimée est celle du catalogue pour ses modèles, sinon 25 + 14 × log2(paramètres en milliards), un MoE comptant
pour √(total × actifs) ; elle sert à comparer des tailles, pas à classer finement des modèles proches.
"""
from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import hub
from .config import P

ROLES = ("general", "code", "reasoning", "vision")
DEFAULTS = {"enabled": True, "periodH": 24, "orgs": list(hub.TRUSTED), "trending": True, "windowDays": 90, "max": 8}
START_DELAY_S = 600       # première vérification au plus tôt 10 min après le lancement de Seydam
MIN_TPS = 2.0
PER_ORG = 15              # derniers dépôts GGUF regardés par organisation
TRENDING = 40             # dépôts en tendance regardés
TRENDING_MIN_LIKES = 100  # tendance d'un compte non listé : seulement si le modèle de base vient d'une organisation fiable
MAX_DETAILS = 24          # fiches complètes lues par passage (requêtes légères, en parallèle)
SKIP_RE = re.compile(r"embed|rerank|\btts\b|audio|omni|whisper|asr|vocoder|lora|guard|reward|-draft\b|eagle", re.I)
_LOCK = threading.Lock()
STARTED = time.time()


# ── Réglages et résultats (fichier séparé de state.json : la veille dure, l'état est écrit ailleurs pendant ce temps) ──
def _file():
    return P.home / "model-watch.json"


def load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d["settings"] = {**DEFAULTS, **(d.get("settings") or {})}
    for k, v in (("lastRun", None), ("results", []), ("dismissed", []), ("notified", []), ("error", None)):
        d.setdefault(k, v)
    return d


def save(d: dict) -> None:
    P.home.mkdir(parents=True, exist_ok=True)
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(_file())


def update_settings(patch: dict) -> dict:
    with _LOCK:
        d = load()
        s = d["settings"]
        if "enabled" in patch:
            s["enabled"] = bool(patch["enabled"])
        if "trending" in patch:
            s["trending"] = bool(patch["trending"])
        if "periodH" in patch:
            h = int(patch["periodH"])
            if not 1 <= h <= 24 * 30:
                raise ValueError("fréquence : de 1 h à 30 jours")
            s["periodH"] = h
        if "orgs" in patch:
            raw = patch["orgs"] if isinstance(patch["orgs"], list) else re.split(r"[\s,;]+", str(patch["orgs"]))
            orgs = [o.strip() for o in raw if o and o.strip()]
            bad = [o for o in orgs if not re.fullmatch(r"[\w.-]{1,96}", o)]
            if bad:
                raise ValueError(f"organisation invalide : {bad[0]}")
            s["orgs"] = list(dict.fromkeys(orgs))[:80]
        save(d)
        return d


def dismiss(repo: str) -> dict:
    with _LOCK:
        d = load()
        d["dismissed"] = list(dict.fromkeys([*d["dismissed"], hub.check_repo(repo)]))[-500:]
        d["results"] = [r for r in d["results"] if r["repo"] != repo]
        save(d)
        return d


def due(now: float | None = None) -> bool:
    now = time.time() if now is None else now
    d = load()
    s = d["settings"]
    if not s["enabled"] or now - STARTED < START_DELAY_S:
        return False
    return not d["lastRun"] or now - d["lastRun"] >= s["periodH"] * 3600


# ── Familles et versions ──────────────────────────────────────────────────────
_SIZE = re.compile(r"^\d+(?:\.\d+)?[bm]$|^a\d+(?:\.\d+)?b$|^\d+x\d+(?:\.\d+)?b$", re.I)


def family(name: str) -> tuple[str | None, float | None]:
    """(famille, version) d'après le nom : « LFM2.5-24B-A2B » → ("lfm", 2.5) ; « Qwen3-VL-8B » → ("qwen", 3) ;
    « Mistral-Small-3.2-24B » → ("mistral-small", 3.2) ; « gpt-oss-20b » → ("gpt-oss", None)."""
    n = re.sub(r"^.*/", "", name or "").lower()
    n = re.sub(r"^(?:[a-z0-9]+_)(?=[a-z])", "", n) if "_" in n.split("-")[0] else n  # « LiquidAI_LFM2 » (bartowski)
    words = []
    for tok in re.split(r"[-_\s]+", n):
        if not tok:
            continue
        if _SIZE.match(tok):
            break
        m = re.match(r"^([a-z]*?)v?(\d+(?:\.\d+)?)", tok)
        if m and re.search(r"\d", tok):
            if m[1]:
                words.append(m[1])
            fam = "-".join(words) or None
            return fam, float(m[2]) if fam else None
        words.append(tok)
        if len(words) > 3:
            break
    return ("-".join(words[:2]) or None), None


# ── Règle « apporte quelque chose » ───────────────────────────────────────────
def assess(c: dict, installed: list[dict], min_tps: float) -> dict | None:
    """c, installed : {"name", "family", "version", "roles", "quality", "tps", "ctxMax"} ; c a aussi "quant", "support".
    Renvoie la raison {"code": newRole|newer|faster|longerCtx, …} ou None (voir la règle en tête du module)."""
    if not c.get("quant") or (c.get("tps") or 0) < max(MIN_TPS, min_tps / 2):
        return None
    if c.get("support") == "unsupported":
        return None
    usable = [i for i in installed if (i.get("tps") or 0) > 0]
    cover = {r: [i for i in usable if r in i["roles"]] for r in ROLES}
    for r in ("vision", "code", "reasoning"):
        if r in c["roles"] and not cover[r]:
            return {"code": "newRole", "role": r}
    fam = [i for i in installed if c.get("family") and i.get("family") == c["family"]]
    if c.get("version") is not None and fam and all(i.get("version") is not None and c["version"] > i["version"] for i in fam):
        top = max(fam, key=lambda i: i["quality"])
        if c["quality"] >= top["quality"] - 6:
            return {"code": "newer", "than": max(fam, key=lambda i: i["version"])["name"]}
    for r in c["roles"]:
        best = max(cover.get(r) or [], key=lambda i: i["quality"], default=None)
        if best and c["quality"] >= best["quality"] - 2 and c["tps"] >= 1.5 * best["tps"]:
            return {"code": "faster", "role": r, "than": best["name"], "tps": round(c["tps"]), "thanTps": round(best["tps"])}
    for r in c["roles"]:
        best = max(cover.get(r) or [], key=lambda i: i["quality"], default=None)
        if best and c.get("ctxMax") and best.get("ctxMax") and c["ctxMax"] >= 2 * best["ctxMax"] and c["quality"] >= best["quality"] - 5:
            return {"code": "longerCtx", "role": r, "than": best["name"], "ctx": c["ctxMax"], "thanCtx": best["ctxMax"]}
    return None


ROLE_FR = {"general": "généraliste", "code": "code", "reasoning": "raisonnement", "vision": "vision"}


def why_fr(r: dict) -> str:
    return {"newRole": lambda: f"couvre un rôle qu'aucun modèle installé ne couvre : {ROLE_FR.get(r.get('role'), r.get('role'))}",
            "newer": lambda: f"version plus récente de la famille de {r.get('than')}",
            "faster": lambda: f"aussi capable que {r.get('than')} en {ROLE_FR.get(r.get('role'))}, ~{r.get('tps')} tok/s au lieu de ~{r.get('thanTps')}",
            "longerCtx": lambda: f"contexte de {r.get('ctx')} tokens au lieu de {r.get('thanCtx')} ({r.get('than')})"}[r["code"]]()


PRIORITY = {"newRole": 0, "newer": 1, "faster": 2, "longerCtx": 3}


# ── Profil des modèles installés ──────────────────────────────────────────────
def pick(results: list[dict], n: int, per_reason: int = 3) -> list[dict]:
    """Ordre : raison (nouveau rôle, plus récent, plus rapide, contexte), puis qualité estimée, puis date ; au plus
    `per_reason` propositions pour une même raison (ex. trois modèles de vision), pour garder une liste variée."""
    out, seen = [], {}
    for r in sorted(results, key=lambda r: (PRIORITY[r["reason"]["code"]], -(r.get("quality") or 0), -_ts(r.get("created")))):
        k = (r["reason"]["code"], r["reason"].get("role"))
        if seen.get(k, 0) < per_reason:
            seen[k] = seen.get(k, 0) + 1
            out.append(r)
    return out[:n]


def installed_profiles(state: dict) -> list[dict]:
    from . import autopick, router
    from .catalog import by_id
    out = []
    for e in state.get("models") or []:
        m = autopick.metrics(state, e)
        cat = by_id(e["id"]) if e.get("catalog") else None
        fam, ver = family(e.get("name") or e["id"])
        out.append({"id": e["id"], "name": e.get("name") or e["id"], "family": fam, "version": ver, "roles": sorted(router.roles(e)),
                    "quality": autopick._quality(e), "tps": (m or {}).get("tps") or 0,
                    "ctxMax": (cat or e.get("meta") or {}).get("ctxMax") or 0,
                    "repo": e.get("repo") or (cat or {}).get("repo")})
    return out


# ── Collecte ──────────────────────────────────────────────────────────────────
def _prefer(rows: list[dict]) -> dict:
    """Parmi les dépôts d'un même modèle : celui de l'éditeur, puis ggml-org, unsloth, bartowski, lmstudio-community."""
    def rank(r):
        base_org = (r.get("base") or "").split("/")[0].lower()
        if r["author"].lower() == base_org:
            return 0
        a = [q.lower() for q in hub.QUANTIZERS]
        return 1 + (a.index(r["author"].lower()) if r["author"].lower() in a else len(a))
    return sorted(rows, key=rank)[0]


def collect(s: dict, now: float) -> list[dict]:
    """Dépôts candidats (résumés), un par modèle de base, du plus récent au plus ancien."""
    trusted = {o.lower() for o in s["orgs"]}
    rows, seen = [], set()

    def add(x):
        if x["repo"] not in seen:
            seen.add(x["repo"]); rows.append(x)
    cutoff = now - s["windowDays"] * 86400
    for org in s["orgs"]:
        try:
            for x in hub.search("", "recent", PER_ORG, author=org):
                if _ts(x.get("created")) >= cutoff:
                    add(x)
        except Exception:  # noqa: BLE001 - une organisation injoignable ne bloque pas les autres
            continue
    if s.get("trending"):
        try:
            for x in hub.search("", "trending", TRENDING):
                base_org = (x.get("base") or "").split("/")[0].lower()
                if x["author"].lower() in trusted or (base_org in trusted and x["likes"] >= TRENDING_MIN_LIKES):
                    add(x)
        except Exception:  # noqa: BLE001
            pass
    rows = [x for x in rows if x["pipeline"] in hub.TEXT_PIPELINES and not x["altered"] and not SKIP_RE.search(x["repo"]) and reliable(x, trusted)]
    groups: dict[str, list] = {}
    for x in rows:
        groups.setdefault((x.get("base") or x["repo"]).lower(), []).append(x)
    out = [_prefer(g) for g in groups.values()]
    return sorted(out, key=lambda x: -_ts(x.get("created")))


def _bare(repo: str) -> str:
    """Nom du modèle sans organisation, préfixe de quantificateur ni suffixe GGUF : « bartowski/Qwen_Qwen3-8B-GGUF » → « qwen3-8b »."""
    n = re.sub(r"[-_.]gguf$", "", repo.split("/")[-1], flags=re.I).lower()
    return n.split("_", 1)[1] if "_" in n.split("-")[0] else n


def reliable(x: dict, trusted: set[str]) -> bool:
    """Publié par l'éditeur lui-même, ou quantification d'un modèle dont l'éditeur est dans la liste. Un quantificateur
    reconnu (bartowski, unsloth…) publie aussi des dérivés de particuliers : ils ne sont pas proposés. Les modèles « base »
    (pré-entraînés, sans réglage pour la conversation) non plus."""
    quantizers = {q.lower() for q in hub.QUANTIZERS}
    author = x["author"].lower()
    base_org = (x.get("base") or "").split("/")[0].lower()
    if BASE_RE.search(_bare(x["repo"])):
        return False
    if author in quantizers or author not in trusted:  # simple quantification d'un modèle publié par une organisation fiable
        return x.get("baseRel") == "quantized" and base_org in trusted and base_org not in quantizers
    return True


BASE_RE = re.compile(r"(?:^|[-_])base(?:[-_]|$)", re.I)


def _ts(iso: str | None) -> float:
    if not iso:
        return 0
    try:
        from datetime import datetime
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def run(state: dict | None = None, now: float | None = None) -> dict:
    """Une passe de veille. Écrit les résultats dans model-watch.json ; renvoie {"count", "new", "error"}."""
    from . import config
    from .optimizer import GOALS
    now = time.time() if now is None else now
    state = state or config.load()
    d = load()
    s = d["settings"]
    inst = installed_profiles(state)
    have_repos = {(i.get("repo") or "").lower() for i in inst}
    have_bases = {_bare(i.get("repo") or "") for i in inst}
    dismissed = {x.lower() for x in d["dismissed"]}
    try:
        cands = [x for x in collect(s, now) if x["repo"].lower() not in have_repos | dismissed
                 and _bare(x.get("base") or x["repo"]) not in have_bases][:MAX_DETAILS]
    except Exception as e:  # noqa: BLE001
        d.update(lastRun=now, error=str(e)); save(d)
        return {"count": len(d["results"]), "new": 0, "error": str(e)}
    min_tps = (GOALS.get(state.get("goal")) or GOALS["balanced"])["minTps"]

    def one(x):
        try:
            return x, hub.details(x["repo"], state, header=True)
        except Exception:  # noqa: BLE001 - un dépôt illisible est ignoré
            return x, None
    with ThreadPoolExecutor(4) as ex:
        fiches = list(ex.map(one, cands))
    results = []
    for x, f in fiches:
        if not f or not f.get("recommended"):
            continue
        v = next(q for q in f["quants"] if q["quant"] == f["recommended"])
        fam, ver = family(f["name"])
        c = {"name": f["name"], "family": fam, "version": ver, "roles": f["roles"], "quality": f["meta"]["quality"], "tps": v.get("tps") or 0,
             "ctxMax": f["ctxMax"], "quant": f["recommended"], "support": f["support"]["status"]}
        reason = assess(c, inst, min_tps)
        if not reason:
            continue
        results.append({"repo": f["repo"], "name": f["name"], "author": f["author"], "trusted": f["trusted"], "quant": v["quant"],
                        "bytes": v["bytes"] + ((f.get("mmproj") or {}).get("bytes") or 0), "mode": v.get("mode"), "tps": v.get("tps"),
                        "ctx": v.get("ctx"), "ctxMax": f["ctxMax"], "roles": f["roles"], "license": f["license"], "arch": f["arch"],
                        "support": f["support"]["status"], "created": f.get("created"), "reason": reason, "why": why_fr(reason),
                        "quality": c["quality"]})
    results = pick(results, s["max"])
    with _LOCK:
        d = load()
        new = [r["repo"] for r in results if r["repo"] not in d["notified"]]
        d.update(lastRun=now, results=results, error=None, notified=list(dict.fromkeys([*d["notified"], *new]))[-500:])
        save(d)
    return {"count": len(results), "new": len(new), "error": None}


def public() -> dict:
    d = load()
    return {k: d[k] for k in ("settings", "lastRun", "results", "error")} | {"dismissed": len(d["dismissed"]), "trustedDefault": hub.TRUSTED}
