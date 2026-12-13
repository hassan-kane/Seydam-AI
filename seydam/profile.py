"""Profil de la machine, en langage courant : ce que l'ordinateur sait faire et en combien de temps.

Tout repose sur le matériel détecté à l'installation et sur les vitesses MESURÉES des modèles installés
(state["plans"][id]["measured"] = {"tg": tok/s génération, "pp": tok/s lecture}). Aucune exploration du disque :
les outils de développement sont seulement cherchés dans le PATH.
"""
from __future__ import annotations

import shutil
import subprocess

from .util import NO_WINDOW

from .router import roles

GB = 1024 ** 3

TIERS = [  # (clé, nom, description)
    ("essentiel", "Essentiel", "Discussion, scripts et petites pages ; projets courts dans le Studio."),
    ("confort", "Confort", "Sites et applis web, outils, jeux 2D simples."),
    ("avance", "Avancé", "Tout le Studio : maquettes, jeux 2D, applications complètes en plusieurs tâches."),
    ("expert", "Expert", "Projets longs, grands contextes, gros modèles."),
]

# Volume de texte produit (tokens) et lu (tokens de contexte) pour des travaux types ; 1 tâche = 1 aller-retour d'agent.
WORKS = [
    # id, libellé, rôle, tokens produits, tokens lus, nb d'échanges
    ("answer", "Une réponse de discussion", "general", 400, 2_000, 1),
    ("script", "Un script de 100 lignes", "code", 1_500, 4_000, 2),
    ("page", "Une page web complète", "code", 3_500, 6_000, 3),
    ("game", "Un petit jeu 2D jouable", "code", 30_000, 120_000, 20),
    ("app", "Une petite application (5 à 8 écrans)", "code", 60_000, 260_000, 40),
    ("spec", "Un cahier des charges", "reasoning", 3_000, 6_000, 3),
    ("image", "Analyser une image ou un croquis", "vision", 500, 1_500, 1),
]

TOOLCHAINS = [  # (id, nom, exécutables possibles)
    ("python", "Python", ["python", "python3", "py"]),
    ("node", "Node.js", ["node"]),
    ("npm", "npm", ["npm"]),
    ("dotnet", ".NET", ["dotnet"]),
    ("git", "Git", ["git"]),
    ("java", "Java", ["java"]),
    ("go", "Go", ["go"]),
    ("cargo", "Rust", ["cargo"]),
    ("godot", "Godot", ["godot", "godot4"]),
    ("flutter", "Flutter", ["flutter"]),
]


_TOOL_CACHE: dict = {}


def _works(exe: str, tid: str) -> str | None:
    """Vrai test : l'outil répond-il à --version ? (sous Windows, « python » peut n'être qu'un raccourci vers le Store)."""
    path = shutil.which(exe)
    if not path:
        return None
    try:
        r = subprocess.run([path, "-version" if tid == "java" else "--version"], capture_output=True, timeout=8,
                           creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    out = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    if r.returncode != 0 or "was not found" in out or "Microsoft Store" in out:
        return None
    return out.splitlines()[0][:80] if out else "ok"


def toolchains(refresh: bool = False) -> list[dict]:
    """Outils cherchés UNIQUEMENT dans le PATH, puis vérifiés en leur demandant leur version (résultat gardé en mémoire)."""
    if _TOOL_CACHE.get("list") and not refresh:
        return _TOOL_CACHE["list"]
    out = []
    for tid, name, exes in TOOLCHAINS:
        hit = next(((e, v) for e in exes for v in [_works(e, tid)] if v), None)
        out.append({"id": tid, "name": name, "available": bool(hit), "cmd": hit[0] if hit else None, "version": hit[1] if hit else None})
    _TOOL_CACHE["list"] = out
    return out


def python_cmd() -> str | None:
    return next((t["cmd"] for t in toolchains() if t["id"] == "python" and t["available"]), None)


def _speed(state: dict, mid: str) -> dict:
    m = (state.get("plans") or {}).get(mid, {}).get("measured") or {}
    return {"tg": float(m.get("tg") or 0), "pp": float(m.get("pp") or 0)}


def assign_roles(state: dict) -> dict:
    """Pour chaque rôle, le modèle installé le plus adapté (le plus rapide parmi ceux qui ont ce rôle)."""
    installed = state.get("models") or []
    active = state.get("active")
    chosen = (state.get("choice") or {}).get("roles") or {}  # choix automatique (autopick) ou imposé par l'utilisateur
    out = {}
    for role in ("general", "reasoning", "code", "vision"):
        c = chosen.get(role) or {}
        pick = next((m for m in installed if m["id"] == c.get("id")), None)
        if pick:
            out[role] = {"id": pick["id"], "name": pick.get("name", pick["id"]), **_speed(state, pick["id"]), "fallback": bool(c.get("fallback"))}
            continue
        cands = [m for m in installed if role in roles(m)]
        if not cands:
            # repli : le modèle actif fait tout (une machine modeste évite ainsi les rechargements)
            cands = [m for m in installed if m["id"] == active] or installed[:1]
            fallback = True
        else:
            fallback = False
        if not cands:
            continue
        best = max(cands, key=lambda m: _speed(state, m["id"])["tg"])
        out[role] = {"id": best["id"], "name": best.get("name", best["id"]), **_speed(state, best["id"]), "fallback": fallback}
    return out


def estimate(seconds_tokens: tuple[int, int, int], speed: dict) -> float | None:
    """Durée (s) pour produire `out` tokens et lire `inp` tokens en `turns` échanges."""
    out, inp, turns = seconds_tokens
    if not speed.get("tg"):
        return None
    pp = speed.get("pp") or speed["tg"] * 20
    # le cache de prompt du moteur évite de relire le préfixe stable : on compte ~40 % du contexte relu par échange.
    # Prudence : +50 % de texte pour les corrections, ~5 s par échange (outils, vérifications) au-delà du premier.
    return out * 1.5 / speed["tg"] + inp * 0.4 / pp + max(0, turns - 1) * 5 + 1.5


def human(sec: float | None) -> str:
    if sec is None:
        return "non mesuré"
    if sec < 60:
        return f"~{max(5, round(sec / 5) * 5)} s"
    if sec < 3600:
        return f"~{round(sec / 60)} min"
    h = sec / 3600
    return f"~{h:.1f} h".replace(".0 h", " h")


def tier(state: dict, rl: dict) -> str:
    hw = state.get("hardware") or {}
    vram = max([g.get("vram", 0) for g in hw.get("gpus", []) if not g.get("integrated")] or [0]) / GB
    # Niveau = ce que la MACHINE sait faire : le modèle de code le plus rapide installé, pas celui choisi en ce moment
    # (sinon choisir un modèle plus capable mais plus lent ferait « descendre » la machine d'un niveau).
    installed = state.get("models") or []
    coders = [m for m in installed if "code" in roles(m)] or installed
    code = max([_speed(state, m["id"]).get("tg") or 0 for m in coders] + [(rl.get("code") or rl.get("general") or {}).get("tg", 0)])
    ctx = max([(p.get("ctx") or 0) for p in (state.get("plans") or {}).values()] or [0])
    if code >= 40 and vram >= 22 and ctx >= 65536:
        return "expert"
    if code >= 25 and ctx >= 32768:
        return "avance"
    if code >= 12 and ctx >= 16384:
        return "confort"
    return "essentiel"


def verdict(sec: float | None, ok: float, slow: float) -> str:
    if sec is None:
        return "unknown"
    return "ok" if sec <= ok else "slow" if sec <= slow else "no"


LIMITS = {  # au-delà de « ok » c'est long, au-delà de « slow » c'est déconseillé sur cette machine
    "answer": (20, 90), "script": (90, 400), "page": (240, 900), "game": (3600, 4 * 3600),
    "app": (2 * 3600, 8 * 3600), "spec": (120, 600), "image": (30, 120),
}


def build(state: dict) -> dict:
    hw = state.get("hardware") or {}
    rl = assign_roles(state)
    t = tier(state, rl)
    works = []
    for wid, label, role, out, inp, turns in WORKS:
        r = rl.get(role)
        if role == "vision" and not (r and not r["fallback"]):
            works.append({"id": wid, "label": label, "verdict": "no", "time": "aucun modèle vision installé", "model": None})
            continue
        sec = estimate((out, inp, turns), r or {})
        works.append({"id": wid, "label": label, "verdict": verdict(sec, *LIMITS[wid]), "time": human(sec),
                      "seconds": sec, "model": (r or {}).get("name")})
    gpus = [g for g in hw.get("gpus", []) if not g.get("integrated")]
    name, desc = next((n, d) for k, n, d in TIERS if k == t)
    return {
        "tier": t, "tierName": name, "tierText": desc, "tiers": [{"id": k, "name": n} for k, n, _ in TIERS],
        "machine": {
            "cpu": (hw.get("cpu") or {}).get("name"),
            "ram": round((hw.get("ram") or {}).get("total", 0) / GB),
            "gpu": gpus[0]["name"] if gpus else None,
            "vram": round(gpus[0]["vram"] / GB) if gpus else 0,
            "disk": round((hw.get("disk") or {}).get("free", 0) / GB),
        },
        "roles": rl,
        "works": works,
        "toolchains": toolchains(),
    }


def project_time(state: dict, tasks: int, role: str = "code") -> dict:
    """Estimation d'un projet du Studio à partir du nombre de tâches du plan."""
    r = assign_roles(state).get(role) or {}
    sec = estimate((1_500 * tasks, 6_000 * tasks, 2 * tasks), r)
    return {"seconds": sec, "text": human(sec), "model": r.get("name")}
