"""Choix du backend, du modèle, de la quantification, du contexte et de la répartition GPU/CPU.

Principe : la génération est limitée par la bande passante mémoire
(vitesse ≈ bande passante / octets lus par token). Pour chaque (modèle × quantification
× contexte) on cherche une disposition qui tient en mémoire — tout GPU, couches GPU/CPU,
ou experts MoE en RAM — on estime la vitesse, et on garde le meilleur compromis.
"""
from __future__ import annotations

import math

from .catalog import CATALOG, QUANTS, file_size, penalty
from .util import GiB

GOALS = {
    "speed": {"minTps": 35, "minCtx": 4096, "speedW": 8, "label": "vitesse"},
    "balanced": {"minTps": 15, "minCtx": 8192, "speedW": 3, "label": "équilibré"},
    "quality": {"minTps": 6, "minCtx": 8192, "speedW": 1, "label": "qualité"},
}
CTX_OPTIONS = [65536, 32768, 16384, 8192, 4096]
KV_BYTES = {"f16": 2, "q8_0": 1.0625, "q4_0": 0.5625}
EFF_GPU, EFF_CPU, HYBRID_SYNC_S = 0.7, 0.45, 0.005


def choose_backend(hw: dict) -> tuple[str, dict | None]:
    g = next((x for x in hw["gpus"] if not x["integrated"]), None)
    if g and g["vendor"] == "nvidia" and g["vram"] >= 2 * GiB:
        return "cuda", g
    if g and g["vendor"] == "apple":
        return "metal", g
    if g and g["vendor"] in ("amd", "intel") and g["vram"] >= 2 * GiB:
        return "vulkan", g
    return "cpu", None


def budgets(hw: dict, backend: str, gpu: dict | None) -> dict:
    reserve = max(0.4 * GiB, gpu["vram"] * 0.04) if gpu else 0
    return {
        "gpu": max(0, (gpu.get("freeVram") or gpu["vram"]) - reserve) if gpu else 0,
        # RAM : on laisse ~35 % + 2 Go au système et aux applications ouvertes
        "ram": 0 if backend == "metal" else max(0, hw["ram"]["total"] * 0.65 - 2 * GiB),
        "gpuBW": gpu.get("bandwidthGBs", 0) if gpu else 0,
        "cpuBW": hw["ram"].get("bandwidthGBs") or 50,
    }


def kv_bytes(m: dict, ctx: float, kv_type: str = "q8_0") -> float:
    per = KV_BYTES[kv_type] * 2 * m["kvHeads"] * m["headDim"]
    layers = m.get("attnLayers") or m["layers"]  # modèles hybrides : seules les couches d'attention ont un cache
    if m.get("swa"):
        g = math.ceil(layers / m["swa"]["globalEvery"])
        return per * (g * ctx + (layers - g) * min(ctx, m["swa"]["window"] + 512))
    return per * layers * ctx


def _compute_buf(m: dict, ub: int) -> float:
    return m["vocab"] * ub * 4 + 0.2 * GiB


def fit(m: dict, size: float, ctx: int, backend: str, b: dict, ub: int = 512, kv_type: str = "q8_0") -> dict | None:
    """Disposition mémoire + vitesse estimée, ou None si ça ne tient pas."""
    kv, cb = kv_bytes(m, ctx, kv_type), _compute_buf(m, ub)
    active = size * m["activeParams"] / m["params"] if m.get("moe") else size
    kv_read = kv_bytes(m, ctx / 4, kv_type)
    gbw, cbw = b["gpuBW"] * 1e9 * EFF_GPU, b["cpuBW"] * 1e9 * EFF_CPU

    if backend == "cpu":
        if size + kv + 0.5 * GiB > b["ram"]:
            return None
        return {"mode": "cpu", "ngl": 0, "nCpuMoe": 0, "gpuBytes": 0, "ramBytes": size + kv, "tps": cbw / (active + kv_read)}
    full = size + kv + cb
    if full <= b["gpu"]:
        return {"mode": "gpu", "ngl": 999, "nCpuMoe": 0, "gpuBytes": full, "ramBytes": 0, "tps": gbw / (active + kv_read), "headroom": b["gpu"] - full}
    if backend == "metal":
        return None
    if m.get("moe"):
        dense = size * m["denseFraction"]
        per_layer = (size - dense) / m["layers"]
        free = b["gpu"] - dense - kv - cb
        if free > 0:
            on_gpu = min(m["layers"], int(free // per_layer))
            n_cpu = m["layers"] - on_gpu
            ram = n_cpu * per_layer
            if ram <= b["ram"]:
                act_exp = max(active - dense, 0)
                gpu_read = dense + act_exp * on_gpu / m["layers"] + kv_read
                cpu_read = act_exp * n_cpu / m["layers"]
                return {"mode": "moe-hybrid", "ngl": 999, "nCpuMoe": n_cpu, "gpuBytes": dense + on_gpu * per_layer + kv + cb, "ramBytes": ram,
                        "tps": 1 / (gpu_read / gbw + cpu_read / cbw + HYBRID_SYNC_S)}
    per_layer = size * 0.95 / m["layers"]
    kv_layer = kv / m["layers"]
    ngl = min(m["layers"], int((b["gpu"] - cb) // (per_layer + kv_layer)))
    if ngl < 1:
        return None
    ram = size - ngl * per_layer + (m["layers"] - ngl) * kv_layer
    if ram > b["ram"]:
        return None
    frac = ngl / m["layers"]
    gpu_read = ngl * per_layer + kv_read * frac
    cpu_read = active - ngl * per_layer + kv_read * (1 - frac)
    return {"mode": "hybrid", "ngl": ngl, "nCpuMoe": 0, "gpuBytes": ngl * (per_layer + kv_layer) + cb, "ramBytes": ram,
            "tps": 1 / (gpu_read / gbw + max(cpu_read, 0) / cbw + HYBRID_SYNC_S)}


MARGE_LIBRE = 0.6 * GiB   # gardée pour le navigateur et les autres logiciels, qui prennent aussi de la mémoire graphique


def selon_libre(m: dict, plan: dict, libre: float | None) -> dict:
    """Le plan, ajusté à la mémoire graphique libre au moment du chargement. Un modèle qui dépasse ne provoque pas d'erreur
    sous Windows : le pilote le fait déborder dans la mémoire du PC, et la vitesse est divisée par quatre ou cinq. Mieux vaut
    confier d'avance quelques couches au processeur. Ne fait jamais que réduire la part de la carte."""
    size, layers = plan.get("fileBytes") or m.get("fileBytes") or 0, m.get("layers") or 0
    if not libre or not size or not layers or plan.get("mode") not in ("gpu", "hybrid", "moe-hybrid") or plan.get("unifiedMemory"):
        return plan
    kv, cb = kv_bytes(m, int(plan.get("ctx") or 8192), plan.get("kvType") or "q8_0"), _compute_buf(m, int(plan.get("ubatch") or 512))
    mm = m.get("mmproj")
    place = libre - cb - (mm["gb"] * 1e9 if plan.get("mmprojPath") and isinstance(mm, dict) and mm.get("gb") else 0)
    if plan["mode"] == "gpu" and size + kv + 0.25 * GiB <= place:   # tout tient : rien à changer
        return plan
    place -= MARGE_LIBRE
    if m.get("moe"):
        par_couche = size * (1 - m["denseFraction"]) / layers
        n = min(layers, max(int(plan.get("nCpuMoe") or 0), math.ceil((size + kv - place) / par_couche)))
        return plan if n == (plan.get("nCpuMoe") or 0) else {**plan, "mode": "moe-hybrid", "ngl": 999, "nCpuMoe": n}
    ngl = max(0, min(layers, int(plan["ngl"]), int(place // ((size * 0.95 + kv) / layers))))
    return plan if ngl >= min(layers, int(plan["ngl"])) else {**plan, "mode": "hybrid", "ngl": ngl}


MIN_CTX_SLOT = 8192   # contexte minimal d'une réponse : en dessous, pas de réponses en parallèle
MAX_SLOTS = 4
SLOT_MARGIN = 0.5 * GiB  # marge gardée libre en plus des emplacements


def parallel_slots(m: dict, plan: dict, gpu: dict | None, free: float | None = None) -> int:
    """Réponses que le moteur peut servir en parallèle (--parallel N) sans réduire le contexte de chacune : chaque
    emplacement en plus coûte un cache KV entier. Seulement quand tout tient en mémoire graphique ; `free` est la mémoire
    graphique libre mesurée au moment du chargement (sinon celle du profil). Petite machine ou contexte court : 1."""
    ctx = int(plan.get("ctx") or 0)
    if plan.get("mode") != "gpu" or ctx < MIN_CTX_SLOT or not gpu or (gpu.get("vram") or 0) < 8 * GiB:
        return 1
    free = free if free is not None else (gpu.get("freeVram") or gpu["vram"])
    budget = free - max(0.4 * GiB, gpu["vram"] * 0.04)
    mm = m.get("mmproj")
    if plan.get("mmprojPath") and isinstance(mm, dict) and mm.get("gb"):
        budget -= mm["gb"] * 1e9 + 0.3 * GiB
    kvt = plan.get("kvType") or "q8_0"
    per = kv_bytes(m, ctx, kvt)
    need = (plan.get("fileBytes") or m.get("fileBytes") or 0) + per + _compute_buf(m, int(plan.get("ubatch") or 512))
    spare = budget - need - SLOT_MARGIN
    if per <= 0 or spare < per:
        return 1
    return int(min(MAX_SLOTS, 1 + spare // per))


def _threads(hw: dict, mode: str) -> int:
    phys = hw["cpu"]["physicalCores"] or 4
    if mode == "gpu":
        return min(8, phys)
    if hw["cpu"].get("hybrid"):
        return max(4, round(phys / 2))  # évite de saturer les cœurs E
    return phys


def _threads_batch(hw: dict, mode: str) -> int:
    """Lecture du prompt : jamais tous les cœurs, pour que le reste du PC (navigateur, etc.) reste fluide."""
    phys = hw["cpu"]["physicalCores"] or 4
    return max(_threads(hw, mode), min(phys - 4, round(phys * 2 / 3))) if phys > 6 else max(2, phys - 1)


def make_plan(hw: dict, goal: str = "balanced", model_id: str | None = None, quant: str | None = None,
              ctx: int | None = None, models: list[dict] | None = None) -> dict:
    goal = goal if goal in GOALS else "balanced"
    G = GOALS[goal]
    backend, gpu = choose_backend(hw)
    b = budgets(hw, backend, gpu)
    pool_models = [m for m in (models or CATALOG) if not model_id or m["id"] == model_id]

    cands = []
    for m in pool_models:
        if m.get("local"):
            quants = [(m["quant"], penalty(m["quant"]))]
        else:
            quants = [(q, p) for q, p in QUANTS if (not quant or q == quant) and (not m.get("quants") or q in m["quants"])]
        for q, pen in quants:
            size = m["fileBytes"] if m.get("local") else file_size(m, q)
            if not size:
                continue
            if m.get("engram"):  # table engram : reste sur le SSD (lecture à la demande), n'occupe ni RAM ni VRAM
                size = max(size - int(m["engram"]["gb"] * 1e9), int(size * 0.3))
            mm = (m["mmproj"]["gb"] * 1e9 + 0.3 * GiB) if m.get("mmproj") and backend != "cpu" else 0
            bb = {**b, "gpu": b["gpu"] - mm}
            for c in [c for c in CTX_OPTIONS if c <= m.get("ctxMax", 32768) and (not ctx or c == int(ctx))]:
                f = fit(m, size, c, backend, bb)
                if not f:
                    continue
                ok = f["tps"] >= G["minTps"] and c >= G["minCtx"]
                ctx_bonus = max(-3, min(math.log2(c / 8192), 2)) * 1.5
                score = m["quality"] + (4 if m.get("vision") else 0) - pen + ctx_bonus + G["speedW"] * math.log2(max(f["tps"], 0.5) / G["minTps"])
                cands.append({"m": m, "q": q, "size": size, "ctx": c, "f": f, "ok": ok, "score": score})
    if not cands:
        return {"backend": backend, "error": "Aucun modèle ne tient dans la mémoire disponible."}

    cands.sort(key=lambda x: -x["score"])
    pool = [c for c in cands if c["ok"]] or cands
    best = pool[0]
    m, f = best["m"], best["f"]
    ubatch = 1024 if f["mode"] == "gpu" and f.get("headroom", 0) > m["vocab"] * 512 * 4 + 0.3 * GiB else 512

    mode_txt = {"gpu": "Le modèle et tout son cache tiennent en VRAM : aucune couche sur le CPU.",
                "moe-hybrid": f"Modèle MoE : attention sur GPU, {f['nCpuMoe']}/{m['layers']} couches d'experts en RAM (~{m.get('activeParams')} Md de paramètres actifs par token).",
                "hybrid": f"{f['ngl']}/{m['layers']} couches sur GPU, le reste sur CPU.", "cpu": "Exécution CPU."}[f["mode"]]
    reasons = [
        f"Backend {backend.upper()}" + (f" sur {gpu['name']} ({gpu['vram'] / GiB:.1f} Go, ~{gpu['bandwidthGBs']} Go/s)." if gpu else " (aucun GPU dédié exploitable)."),
        mode_txt,
        f"Cache KV quantifié q8_0 + flash attention : ~2× moins de mémoire que f16, contexte de {best['ctx']} tokens.",
        f"Objectif « {G['label']} » : ≥ {G['minTps']} tok/s visés, {f['tps']:.0f} tok/s estimés.",
    ]
    alts, seen = [], {m["id"] + best["q"]}
    for c in pool + cands:
        k = c["m"]["id"] + c["q"]
        if k in seen or len(alts) >= 6:
            continue
        seen.add(k)
        alts.append({"id": c["m"]["id"], "name": c["m"]["name"], "quant": c["q"], "ctx": c["ctx"], "mode": c["f"]["mode"],
                     "tps": round(c["f"]["tps"], 1), "fileGB": round(c["size"] / 1e9, 1), "ok": c["ok"]})
    return {
        "goal": goal, "backend": backend, "gpu": {"name": gpu["name"], "vram": gpu["vram"]} if gpu else None,
        "model": {"id": m["id"], "name": m["name"], "repo": m.get("repo"), "vision": bool(m.get("vision")), "mmproj": m.get("mmproj"), "layers": m["layers"]},
        "quant": best["q"], "fileBytes": best["size"], "mmprojPath": m.get("mmprojPath"), "ctx": best["ctx"], "mode": f["mode"],
        "ngl": f["ngl"], "nCpuMoe": f["nCpuMoe"], "threads": _threads(hw, f["mode"]), "threadsBatch": _threads_batch(hw, f["mode"]),
        "batch": 2048, "ubatch": ubatch, "kvType": "q8_0", "flashAttn": True,
        "estimates": {"tps": round(f["tps"], 1), "vram": f["gpuBytes"], "ram": f["ramBytes"]},
        "reasons": reasons + ([f"Table engram ({m['engram']['gb']:.1f} Go) laissée sur le SSD et lue à la demande : ni RAM ni VRAM."] if m.get("engram") else []),
        "alternatives": alts, **({"lazy": m["engram"]["tensor"]} if m.get("engram") else {}),
        # spéculation par n-grammes du contexte : ~7× plus rapide quand le modèle réécrit du texte déjà présent (fichier modifié),
        # sans perte mesurée ailleurs ; MTP en plus si le modèle embarque sa tête de prédiction (mesuré par `seydam tune`)
        "spec": ["--spec-type", ("draft-mtp,ngram-mod" if m.get("mtp") else "ngram-mod")] + (["--spec-draft-n-max", "3"] if m.get("mtp") else []),
    }
