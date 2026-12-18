"""Conseiller de modèles : toujours proposer un ensemble complet adapté à CETTE machine, jamais l'appliquer sans accord.

Un ensemble couvre la discussion, le code, le raisonnement, la vision, la voix (dictée et synthèse) et la recherche dans
les documents (embeddings). Il est calculé à partir de mesures réelles, pas d'une liste figée :
- le matériel détecté (mémoire graphique libre, bande passante mesurée ou connue, RAM, cœurs, espace disque libre) ;
- l'optimiseur (optimizer.make_plan : quantification, contexte, répartition GPU/CPU, vitesse estimée pour CE matériel) ;
- un étalonnage par les vitesses réellement mesurées des modèles installés (seydam tune, « Mesurer ») : si la machine
  va 30 % moins vite que l'estimation, toutes les estimations sont corrigées d'autant ;
- les candidats du catalogue ET ceux trouvés par la veille des modèles (modelwatch : dépôts récents de Hugging Face,
  verdicts déjà calculés pour cette machine).

Pour chaque élément : taille à télécharger, place disque, gain attendu (vitesse, qualité) par rapport à ce qui est
installé, licence et usage commercial. Installation en un clic par les routes existantes (catalogue, hub.py, dictée,
voix, embeddings) ; aucune suppression, jamais rien d'automatique.

Quand proposer : au premier lancement, quand le matériel change (détection au démarrage comparée à la dernière
proposition vue), et quand la veille trouve mieux. État : <dossier Seydam>/conseiller.json.
"""
from __future__ import annotations

import copy
import json
import math
import os
import shutil
import statistics
import threading
import time
from pathlib import Path

from .catalog import CATALOG, penalty
from .config import P

SLOTS = ("general", "code", "reasoning", "vision", "voix", "documents")
LLM_SLOTS = ("general", "code", "reasoning", "vision")
MIN_TPS = 4.0              # en dessous, un modèle n'est pas proposé (inutilisable en pratique)
KEEP_MARGIN = 3.0          # un modèle installé presque aussi bon est gardé (rien à télécharger)
REUSE_MARGIN = 5.0         # un modèle déjà proposé pour un autre rôle, presque aussi bon, sert aussi pour celui-ci (sobriété)
WHISPER = {"ggml-large-v3-turbo-q5_0.bin": 574_000_000, "ggml-small-q8_0.bin": 264_000_000, "ggml-base-q8_0.bin": 82_000_000}
EMBED_BYTES = 329_000_000
_LOCK = threading.Lock()


# ── Licences ──────────────────────────────────────────────────────────────────
def commercial(lic: str | None) -> dict:
    """Usage commercial d'après la licence : {"ok": True|False|None, "note"}."""
    s = (lic or "").lower()
    if not s:
        return {"ok": None, "note": "licence inconnue : à vérifier"}
    if "-nc" in s or "non-commercial" in s or "noncommercial" in s or "research" in s:
        return {"ok": False, "note": "usage non commercial seulement"}
    if any(k in s for k in ("apache", "mit", "bsd", "cc0", "domaine public", "public domain", "openrail")):
        return {"ok": True, "note": "usage commercial permis"}
    if "cc-by" in s:
        return {"ok": True, "note": "usage commercial permis, mention de l'auteur requise"}
    if any(k in s for k in ("llama", "gemma", "qwen", "mistral research", "other")):
        return {"ok": True, "note": "usage commercial permis sous conditions de la licence"}
    return {"ok": None, "note": "licence à vérifier"}


# ── Machine ───────────────────────────────────────────────────────────────────
def signature(hw: dict | None) -> str:
    """Empreinte du matériel qui compte pour le choix des modèles (GPU, mémoire graphique, RAM, cœurs)."""
    hw = hw or {}
    gpus = sorted(f"{g.get('vendor')}:{g.get('name')}:{round((g.get('vram') or 0) / 2 ** 30)}" for g in hw.get("gpus") or [] if not g.get("integrated"))
    ram = round(((hw.get("ram") or {}).get("total") or 0) / 2 ** 30)
    return "|".join([*gpus, f"ram{ram}", f"cpu{(hw.get('cpu') or {}).get('physicalCores')}"])


def resume_machine(hw: dict | None) -> dict:
    hw = hw or {}
    gpu = next((g for g in hw.get("gpus") or [] if not g.get("integrated")), None)
    return {"gpu": gpu and {"name": gpu.get("name"), "vram": gpu.get("vram"), "vendor": gpu.get("vendor"), "unified": bool(gpu.get("unified"))},
            "ram": (hw.get("ram") or {}).get("total"), "cores": (hw.get("cpu") or {}).get("physicalCores"), "cpu": (hw.get("cpu") or {}).get("name")}


def disque_libre() -> int | None:
    for d in (P.models, P.home, Path.home()):
        try:
            if d.exists():
                return shutil.disk_usage(d).free
        except OSError:
            continue
    return None


def etalonnage(state: dict) -> dict:
    """Rapport vitesse mesurée / vitesse estimée des modèles installés (médiane, bornée) : corrige les estimations."""
    ratios = []
    for mid, p in (state.get("plans") or {}).items():
        tg = (p.get("measured") or {}).get("tg")
        est = (p.get("estimates") or {}).get("tps")
        if tg and est:
            ratios.append(float(tg) / float(est))
    if not ratios:
        return {"ratio": 1.0, "mesures": 0}
    return {"ratio": round(max(0.3, min(2.0, statistics.median(ratios))), 2), "mesures": len(ratios)}


# ── Candidats ─────────────────────────────────────────────────────────────────
def roles_catalogue(m: dict) -> set[str]:
    explicit = set(m.get("roles") or [])
    tags = set(m.get("tags") or [])
    r = set(explicit)
    if "code" in tags:
        r.add("code")
    if "raisonnement" in tags or m.get("reasoning"):
        r.add("reasoning")
    if m.get("vision"):
        r.add("vision")
    if not explicit or "general" in explicit:
        r.add("general")
    return r


def _plan(hw: dict, goal: str, m: dict) -> dict | None:
    from .optimizer import make_plan
    try:
        p = make_plan(hw, goal=goal, model_id=m["id"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    return None if p.get("error") else p


def capacite(hw: dict) -> dict:
    """Matériel « au repos » : le conseil porte sur ce que la machine peut faire, pas sur la mémoire libre à l'instant
    (un modèle déjà chargé, un jeu ou un autre programme occupent souvent la carte graphique)."""
    hw = copy.deepcopy(hw or {})
    for g in hw.get("gpus") or []:
        if g.get("vram") and not g.get("unified"):
            g["freeVram"] = max(g.get("freeVram") or 0, int(g["vram"] * 0.95))
    r = hw.get("ram") or {}
    if r.get("total"):
        r["free"] = max(r.get("free") or 0, int(r["total"] * 0.6))
    return hw


def candidats(state: dict, hw: dict, ratio: float, watch: list[dict] | None = None) -> list[dict]:
    goal = state.get("goal") or "balanced"
    hw = capacite(hw)
    out = []
    for m in CATALOG:
        p = _plan(hw, goal, m)
        if not p:
            continue
        tps = round(p["estimates"]["tps"] * ratio, 1)
        mm = int((m.get("mmproj") or {}).get("gb", 0) * 1e9)
        out.append({"id": m["id"], "name": m["name"], "source": "catalogue", "repo": m.get("repo"), "quant": p["quant"],
                    "bytes": int(p["fileBytes"]) + mm, "tps": tps, "ctx": p["ctx"], "mode": p["mode"], "quality": float(m["quality"]),
                    "penalty": penalty(p["quant"]), "roles": sorted(roles_catalogue(m)), "declared": list(m.get("roles") or []),
                    "license": m.get("license"), "action": {"url": "/api/models/install", "body": {"id": m["id"]}}})
    for w in watch or []:  # la veille a déjà calculé le verdict pour cette machine (hub.details)
        if not w.get("quant") or not w.get("tps"):
            continue
        out.append({"id": "hf:" + w["repo"], "name": w.get("name") or w["repo"], "source": "veille", "repo": w["repo"], "quant": w["quant"],
                    "bytes": int(w.get("bytes") or 0), "tps": round(float(w["tps"]) * ratio, 1), "ctx": w.get("ctx"), "mode": w.get("mode"),
                    "quality": float(w.get("quality") or 50), "penalty": penalty(w["quant"]), "roles": sorted(set(w.get("roles") or ["general"])),
                    "declared": [r for r in w.get("roles") or [] if r != "general"], "license": w.get("license"),
                    "action": {"url": "/api/hub/install", "body": {"repo": w["repo"], "quant": w["quant"], "roles": w.get("roles") or ["general"]}}})
    return out


def installes(state: dict) -> list[dict]:
    """Modèles installés vus comme des candidats (vitesse mesurée si elle existe, sinon estimée)."""
    from . import autopick, router
    from .catalog import by_id
    out = []
    for e in state.get("models") or []:
        m = autopick.metrics(state, e) or {}
        cat = by_id(e["id"]) if e.get("catalog") else None
        out.append({"id": e["id"], "name": e.get("name") or e["id"], "source": "installe", "repo": e.get("repo") or (cat or {}).get("repo"),
                    "quant": e.get("quant"), "bytes": 0, "tps": m.get("tps") or 0, "measured": bool(m.get("measured")),
                    "ctx": ((state.get("plans") or {}).get(e["id"]) or {}).get("ctx"), "quality": autopick._quality(e),
                    "penalty": penalty(e.get("quant") or ""), "roles": sorted(router.roles(e)), "declared": autopick._declared(e),
                    "license": e.get("license") or (cat or {}).get("license"), "installed": True})
    return out


def score(c: dict, role: str, goal: str) -> float:
    from .optimizer import GOALS
    g = GOALS.get(goal) or GOALS["balanced"]
    tps = max(float(c.get("tps") or 0), 0.1)
    s = c["quality"] - c.get("penalty", 0) + 10 * max(-3.0, min(1.0, math.log2(tps / g["minTps"]))) - (15 if tps < g["minTps"] else 0)
    if role != "general" and role in (c.get("declared") or []):
        s += 5
    if role == "general" and c.get("declared") and "general" not in c["declared"]:
        s -= 6
    if c.get("mode") == "cpu" and role == "general":
        s -= 3  # discussion : la réactivité compte
    return s


def _meilleur(cands: list[dict], role: str, goal: str) -> dict | None:
    ok = [c for c in cands if role in c["roles"] and (c.get("tps") or 0) >= MIN_TPS]
    return max(ok, key=lambda c: score(c, role, goal), default=None)


# ── Proposition ───────────────────────────────────────────────────────────────
def proposer(state: dict, hw: dict | None = None, watch: list[dict] | None = None, voice_installed: bool | None = None,
             tts_langs: list[str] | None = None, embedder_installed: bool | None = None, free: int | None = None) -> dict:
    """Ensemble complet proposé pour la machine `hw` (par défaut : celle détectée). Rien n'est installé ici."""
    hw = hw or state.get("hardware") or {}
    if not hw:
        return {"error": "Matériel inconnu : lance d'abord « seydam setup ».", "elements": []}
    goal = state.get("goal") or "balanced"
    cal = etalonnage(state)
    inst = installes(state)
    cands = candidats(state, hw, cal["ratio"], watch)
    elements, retenus = [], []
    for role in LLM_SLOTS:
        best_new = _meilleur(cands, role, goal)
        best_inst = _meilleur(inst, role, goal)
        # un généraliste déjà retenu sait aussi coder et raisonner : gardé s'il est presque aussi bon (un seul téléchargement)
        reuse = _meilleur([{**r, "roles": sorted({*r["roles"], role})} if role in ("code", "reasoning") and "general" in r["roles"] else r
                           for r in retenus], role, goal)
        if best_new and reuse and score(reuse, role, goal) >= score(best_new, role, goal) - REUSE_MARGIN:
            best_new = reuse
        pick = best_new
        if best_inst and (not best_new or score(best_inst, role, goal) >= score(best_new, role, goal) - KEEP_MARGIN
                          or any(i["repo"] and i["repo"] == best_new.get("repo") for i in inst)):
            pick = best_inst
        if pick and not pick.get("installed") and pick not in retenus:
            retenus.append(pick)
        if not pick:
            elements.append({"slot": role, "id": None, "name": None, "note": "aucun modèle adapté ne tient sur cette machine"})
            continue
        gain = None
        if not pick.get("installed") and best_inst:
            gain = {"vitesse": round(pick["tps"] / best_inst["tps"], 2) if best_inst.get("tps") else None,
                    "qualite": round(pick["quality"] - pick.get("penalty", 0) - best_inst["quality"] + best_inst.get("penalty", 0), 1),
                    "remplace": best_inst["name"]}
        elif not pick.get("installed"):
            gain = {"vitesse": None, "qualite": None, "remplace": None, "nouveau": True}
        lic = pick.get("license")
        elements.append({"slot": role, "id": pick["id"], "name": pick["name"], "source": pick["source"], "repo": pick.get("repo"),
                         "quant": pick.get("quant"), "bytes": 0 if pick.get("installed") else pick["bytes"], "tps": pick.get("tps"),
                         "ctx": pick.get("ctx"), "mode": pick.get("mode"), "installed": bool(pick.get("installed")), "gain": gain,
                         "license": lic, "commercial": commercial(lic), "action": None if pick.get("installed") else pick.get("action")})
    # voix : dictée (whisper.cpp, choisi selon le processeur) et voix de synthèse (français, anglais)
    from .kits import voice as voicekit
    wmodel = voicekit.pick_model(hw)
    if voice_installed is None:
        voice_installed = bool((state.get("voice") or {}).get("installed"))
    elements.append({"slot": "voix", "id": "whisper", "name": f"Dictée locale · {wmodel.replace('ggml-', '').replace('.bin', '')}", "source": "voix",
                     "model": wmodel.replace("ggml-", "").replace(".bin", ""),
                     "bytes": 0 if voice_installed else WHISPER.get(wmodel, 300_000_000) + 15_000_000, "installed": voice_installed,
                     "license": "MIT", "commercial": commercial("MIT"), "action": None if voice_installed else {"url": "/api/voice/install", "body": {}},
                     "mode": "cpu"})
    if tts_langs is None:
        try:
            from .kits import tts
            tts_langs = tts.installed_langs()
        except Exception:  # noqa: BLE001
            tts_langs = []
    want = [x for x in ("fr", "en") if x not in tts_langs]
    from .kits.tts import VOICES
    elements.append({"slot": "voix", "id": "tts", "name": "Voix de synthèse (" + ", ".join(VOICES[x]["name"] for x in ("fr", "en")) + ")",
                     "voices": ", ".join(VOICES[x]["name"] for x in ("fr", "en")),
                     "source": "voix", "bytes": sum(VOICES[x]["mb"] for x in want) * 1_000_000, "installed": not want,
                     "license": "; ".join(VOICES[x]["license"] for x in ("fr", "en")), "commercial": commercial("cc-by"),
                     "action": {"url": "/api/voice/tts/install", "body": {"langs": want}} if want else None, "mode": "cpu"})
    if embedder_installed is None:
        from .kits import embedder
        embedder_installed = embedder.installed()
    elements.append({"slot": "documents", "id": "embeddinggemma-300m", "name": "EmbeddingGemma 300M (recherche dans les documents)", "source": "documents",
                     "bytes": 0 if embedder_installed else EMBED_BYTES, "installed": embedder_installed, "license": "Gemma",
                     "commercial": commercial("Gemma"), "action": None if embedder_installed else {"url": "/api/embedder/install", "body": {}},
                     "mode": "cpu"})
    # un même modèle peut couvrir plusieurs rôles : téléchargé une seule fois
    uniq, total = {}, 0
    for e in elements:
        if e.get("id") and not e.get("installed") and e["id"] not in uniq:
            uniq[e["id"]] = e
            total += e.get("bytes") or 0
    free = disque_libre() if free is None else free
    return {"machine": resume_machine(hw), "signature": signature(hw), "etalonnage": cal, "goal": goal, "elements": elements,
            "telechargement": total, "disqueLibre": free, "disqueApres": (free - total) if free is not None else None,
            "assezDePlace": free is None or free - total > 2 * 2 ** 30, "aInstaller": len(uniq), "date": time.time()}


# ── Quand proposer ────────────────────────────────────────────────────────────
def _file() -> Path:
    return P.home / "conseiller.json"


def etat() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    with _LOCK:
        P.home.mkdir(parents=True, exist_ok=True)
        tmp = _file().with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, _file())


def materiel(state: dict) -> dict:
    """Matériel à utiliser : celui détecté au dernier démarrage s'il diffère de l'état (changement de carte, de RAM…)."""
    return etat().get("materiel") or state.get("hardware") or {}


def detecter(state: dict, detect=None) -> bool:
    """Au démarrage (en arrière-plan) : détecte le matériel et le garde s'il a changé. Renvoie True si changement."""
    try:
        from . import hardware
        hw = (detect or hardware.detect)()
    except Exception:  # noqa: BLE001 - détection impossible : on garde le matériel connu
        return False
    d = etat()
    changed = signature(hw) != signature(state.get("hardware"))
    if changed:
        d["materiel"] = hw
    else:
        d.pop("materiel", None)
    d["detecte"] = time.time()
    _save(d)
    return changed


def raison(state: dict, watch_run: float | None = None) -> str | None:
    """Pourquoi proposer maintenant : « premier », « materiel », « veille », sinon None."""
    d = etat()
    if not d.get("vu"):
        return "premier"
    if signature(materiel(state)) != d.get("signatureVue"):
        return "materiel"
    if watch_run and watch_run > (d.get("veilleVue") or 0):
        return "veille"
    return None


def marquer_vu(state: dict, watch_run: float | None = None) -> dict:
    d = etat()
    d.update(vu=time.time(), signatureVue=signature(materiel(state)), veilleVue=watch_run or d.get("veilleVue") or 0)
    _save(d)
    return d


def vue(state: dict) -> dict:
    """Proposition complète pour l'interface (Modèles → Conseiller, carte de l'accueil)."""
    from . import modelwatch
    w = modelwatch.public()
    hw = materiel(state)
    prop = proposer(state, hw=hw, watch=w.get("results") or [])
    r = raison(state, w.get("lastRun"))
    return {**prop, "raison": r, "carte": bool(r) and prop.get("aInstaller", 0) > 0, "materielChange": bool(etat().get("materiel"))}
