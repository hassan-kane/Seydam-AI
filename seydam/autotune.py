"""Mesure réelle sur la machine et ajustement fin du plan.

1. Charge le plan ; si la mémoire manque, recule (moins de couches GPU / moins de contexte).
2. Pousse ensuite la limite : plus de couches ou d'experts sur GPU tant que ça tient et accélère.
3. Si le CPU travaille, essaie plusieurs nombres de threads.
Chaque essai = vrai chargement de llama-server + vraie génération mesurée par le moteur.
"""
from __future__ import annotations

import time

import httpx

from .config import P
from .engine import is_oom, start_server, stop, wait_ready
from .hardware import free_vram_mib
from .util import bold, green, info, warn, yellow

PROMPT = ("Explique en détail, étape par étape, comment fonctionne un moteur à combustion interne, puis compare-le à un moteur "
          "électrique (rendement, maintenance, impact environnemental). Donne des exemples chiffrés. ") * 24  # ~1 500 tokens


def _measure(port: int) -> dict:
    # cache_prompt désactivé : sinon la 2e mesure réutilise le cache et la vitesse de lecture du prompt ne veut rien dire
    body = {"messages": [{"role": "user", "content": PROMPT}], "max_tokens": 160, "temperature": 0, "stream": False, "cache_prompt": False}
    r = httpx.post(f"http://127.0.0.1:{port}/v1/chat/completions", json=body, timeout=300)
    r.raise_for_status()
    t = r.json().get("timings") or {}
    return {"tg": t.get("predicted_per_second", 0), "pp": t.get("prompt_per_second", 0)}


def _trial(engine: dict, plan: dict, model_path: str, port: int) -> dict:
    log = P.logs / "autotune.log"
    proc = start_server(engine, plan, model_path, port, log)
    try:
        ready = wait_ready(proc, port, log, 240)
        if not ready["ok"]:
            return {"ok": False, "oom": is_oom(ready["error"]), "error": ready["error"]}
        _measure(port)  # préchauffage
        m = _measure(port)
        return {"ok": True, **m, "freeVram": free_vram_mib()}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "oom": False, "error": str(e)}
    finally:
        stop(proc)
        time.sleep(0.8)  # laisse le pilote libérer la VRAM


def _label(p: dict) -> str:
    return f"ctx={p['ctx']} ngl={p['ngl']}" + (f" cpu-moe={p['nCpuMoe']}" if p.get("nCpuMoe") else "") + f" threads={p['threads']} ub={p['ubatch']}"


def _backoff(p: dict, layers: int) -> dict | None:
    q = dict(p)
    if p["mode"] == "moe-hybrid":
        if p["nCpuMoe"] >= layers:
            return None
        q["nCpuMoe"] = min(layers, p["nCpuMoe"] + 3)
    elif p["mode"] == "gpu" and p["ubatch"] > 512:
        q["ubatch"] = 512
    elif p["mode"] == "gpu" and p["ctx"] > 8192:
        q["ctx"] = p["ctx"] // 2
    elif p["mode"] == "gpu":
        q.update(mode="hybrid", ngl=layers - 2)
    elif p["ngl"] > 0:
        q["ngl"] = max(0, min(p["ngl"], layers) - 3)
    elif p["ctx"] > 4096:
        q["ctx"] = p["ctx"] // 2
    else:
        return None
    return q


def autotune(engine: dict, plan: dict, model_path: str, layers: int, port: int = 8099, max_trials: int = 8) -> dict:
    results, trials = [], 0

    def one(p):
        nonlocal trials
        trials += 1
        print(f"  essai {trials} · {_label(p)} … ", end="", flush=True)
        r = _trial(engine, p, model_path, port)
        print(green(f"{r['tg']:.1f} tok/s (prompt {r['pp']:.0f} tok/s)") if r["ok"]
              else yellow("mémoire insuffisante" if r.get("oom") else "échec : " + (r.get("error") or "")[:90]), flush=True)
        if r["ok"]:
            results.append({"plan": p, **r})
        return r

    cur = dict(plan)
    r = one(cur)
    while not r["ok"] and trials < max_trials:
        if not r.get("oom") and trials > 1:
            break
        nxt = _backoff(cur, layers)
        if not nxt:
            break
        cur = nxt
        r = one(cur)
    if not results:
        return {"plan": plan, "measured": None, "error": r.get("error")}
    best = results[-1]

    def pushable():
        p = best["plan"]
        return p["nCpuMoe"] > 0 if p["mode"] == "moe-hybrid" else p["ngl"] < layers if p["mode"] == "hybrid" else False

    while pushable() and trials < max_trials and (best["freeVram"] is None or best["freeVram"] > 700):
        p = dict(best["plan"])
        if p["mode"] == "moe-hybrid":
            p["nCpuMoe"] = max(0, p["nCpuMoe"] - 2)
        else:
            p["ngl"] = min(layers, p["ngl"] + 2)
        x = one(p)
        if not x["ok"] or x["tg"] < best["tg"] * 1.01:
            break
        best = results[-1]

    if best["plan"]["mode"] != "gpu":
        t0 = best["plan"]["threads"]
        for t in sorted({round(t0 * 0.66), round(t0 * 1.5)}):
            if t < 2 or t == t0 or trials >= max_trials:
                continue
            x = one({**best["plan"], "threads": t})
            if x["ok"] and x["tg"] > best["tg"] * 1.02:
                best = results[-1]

    if best["freeVram"] is not None and best["freeVram"] < 250:
        warn("VRAM presque pleine après chargement : attention aux très longues conversations.")
    tg = best["tg"]
    info(f"Retenu : {_label(best['plan'])} → {bold(f'{tg:.1f} tok/s')}")
    return {"plan": {**best["plan"], "tuned": True}, "measured": {"tg": best["tg"], "pp": best["pp"], "freeVramMiB": best["freeVram"]}}
