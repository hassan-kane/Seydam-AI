"""Serveur Seydam AI : interface, conversations, kits, gestion des modèles et API compatible OpenAI."""
from __future__ import annotations

import asyncio
import json
import re
import threading
import time
import uuid
from pathlib import Path

import httpx
import uvicorn
from fastapi import WebSocket, WebSocketDisconnect, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse

from . import agent, auth, auth_web, config, errors, profile, router, scheduler, store, studio, workspace
from .catalog import CATALOG, by_id
from .config import P
from .engine import last_error, start_server, stop, wait_ready
from .kits import docs, embedder, learn, memory, voice
from .models import as_candidate, download_size, pull_model
from .optimizer import make_plan
from .util import bold, cyan, green, info, step, warn

UI = Path(__file__).parent / "ui"
PRESETS = config.PRESETS  # préréglages des capacités
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
DATA_EXT = {".csv", ".tsv", ".xlsx", ".xlsm", ".xls", ".ods"}


# ── Moteur ────────────────────────────────────────────────────────────────────
class Runtime:
    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.info = {"status": "stopped", "model": None, "plan": None, "error": None, "loadMs": 0}

    def plan_for(self, state: dict, entry: dict) -> dict:
        p = state["plans"].get(entry["id"])
        if not p:
            hw = state["hardware"] if state["engine"]["backend"] != "cpu" else {**state["hardware"], "gpus": []}
            p = make_plan(hw, goal=state["goal"], models=[as_candidate(entry)])
            if p.get("error"):
                raise RuntimeError(p["error"])
        p = dict(p)
        p["mmprojPath"] = entry.get("mmproj")  # chemin à jour même si le plan est ancien
        return p

    def launch(self, mid: str | None) -> bool:
        with self.lock:
            if mid and self.info["status"] == "ready" and (self.info["model"] or {}).get("id") == mid and self.proc and self.proc.poll() is None:
                return True  # déjà chargé (préchargement ou demande simultanée) : rien à refaire
            state = config.load()
            entry = next((m for m in state["models"] if m["id"] == mid), None) or (state["models"][0] if state["models"] else None)
            if not entry:
                self.info.update(status="error", error="Aucun modèle installé.")
                return False
            stop(self.proc); self.proc = None
            try:
                plan = self.plan_for(state, entry)
            except RuntimeError as e:
                self.info.update(status="error", error=str(e)); return False
            self.info.update(status="loading", model=entry, plan=plan, error=None, notice=None, unifiedMemory=False)
            try:
                from . import wsl
                if wsl.ensure_engine(state):
                    config.save(state)
                    if state["engine"].get("wsl"):
                        warn(state["engine"].get("fallback", {}).get("message") or "Moteur Windows refusé : bascule sur le moteur Linux (WSL).")
                    elif not (state.get("nativeProbe") or {}).get("blocked"):
                        info("Le moteur Windows natif est de nouveau autorisé : il remplace le moteur WSL.")
            except RuntimeError as e:
                self.info.update(status="error", error=str(e)); return False
            from . import loadmode
            eng = state["engine"]
            if loadmode.needs_probe(plan, eng, entry["path"]) and not plan.get("lazy"):
                # premier lancement sur ce disque / avec ce moteur : courte mesure de lecture du fichier pour choisir le mode
                step("Mesure de la lecture du disque (mode de chargement)")
                try:
                    loadmode.ensure(plan, eng, entry["path"], entry.get("fileBytes"))
                    info((plan.get("loadProbe") or {}).get("why", ""))
                except Exception as e:  # noqa: BLE001 - jamais bloquant
                    warn(f"Mesure du disque impossible : {e}")
            step(f"Chargement de {entry['name']} ({entry['quant']}) — ctx {plan['ctx']}, ngl {plan['ngl']}" + (f", experts CPU {plan['nCpuMoe']}" if plan.get("nCpuMoe") else "")
                 + (f", {loadmode.LABEL.get(plan['loadMode'], plan['loadMode'])}" if plan.get("loadMode") else ""))
            log = P.logs / "engine.log"
            from .engine import can_spill, is_oom
            port = state["server"]["enginePort"]
            unified = bool(plan.get("unifiedMemory")) and can_spill(eng)
            self.proc = start_server(eng, plan, entry["path"], port, log, unified=unified)
            r = wait_ready(self.proc, port, log)
            mode = plan.get("loadMode")
            if not r["ok"] and loadmode.args(eng, mode) and not is_oom(r["error"]):
                # repli : le mode de lecture choisi (ex. lecture directe) est refusé par ce disque ou ce moteur ; on relance
                # avec le réglage par défaut, et s'il passe, on le retient pour ne plus retenter l'échec
                warn(f"Échec du chargement en {loadmode.LABEL.get(mode, mode)} ({r['error']}) : nouvel essai avec le réglage par défaut.")
                stop(self.proc)
                self.proc = start_server(eng, {**plan, "loadMode": "mmap"}, entry["path"], port, log, unified=unified)
                r2 = wait_ready(self.proc, port, log)
                if r2["ok"]:
                    loadmode.refuse(plan, eng, mode, r["error"])
                r = r2
            if not r["ok"] and not unified and can_spill(eng) and is_oom(r["error"]):
                # filet de sécurité : le modèle ne tient pas en mémoire graphique, on le relance en débordant dans la mémoire du PC
                warn("Mémoire graphique insuffisante : nouvel essai en débordant dans la mémoire du PC (plus lent).")
                stop(self.proc); unified = True
                self.proc = start_server(state["engine"], plan, entry["path"], port, log, unified=True)
                r = wait_ready(self.proc, port, log)
            if not r["ok"]:
                self.info.update(status="error", error=r["error"]); warn(r["error"]); return False
            self.info.update(status="ready", loadMs=r["ms"], unifiedMemory=unified,
                             notice="Ce modèle dépasse la mémoire graphique : il déborde dans la mémoire du PC, les réponses seront plus lentes. "
                                    "Un modèle plus petit ou une quantification plus légère serait plus rapide." if unified else None)
            state = config.load()  # le chargement a pu durer : on relit l'état avant d'écrire
            state["active"] = entry["id"]
            saved = state["plans"].setdefault(entry["id"], {k: v for k, v in plan.items() if k != "mmprojPath"})
            saved["loadS"] = round(r["ms"] / 1000, 1)  # sert au choix automatique (coût d'un changement, seuil du routeur)
            for k in ("loadMode", "loadProbe", "loadModeRefused"):  # mesure du disque et replis : retenus
                if plan.get(k) is not None:
                    saved[k] = plan[k]
            if unified:
                saved["unifiedMemory"] = True  # retenu : les prochains chargements ne retentent pas l'échec
            config.save(state)
            info(green(f"Prêt en {r['ms'] / 1000:.1f} s"))
            return True

    def shutdown(self):
        stop(self.proc); self.proc = None
        self.info["status"] = "stopped"

    def ctx(self) -> dict:
        st = config.load()
        e = self.info["model"] or {}
        return {"port": st["server"]["enginePort"], "ctx": (self.info["plan"] or {}).get("ctx", 8192), "vision": bool(e.get("mmproj")), "model": e.get("id")}


RT = Runtime()
JOBS: dict[str, dict] = {}


def job(kind: str, label: str, fn) -> dict:
    """Tâche longue (téléchargement, optimisation…) suivie par l'interface."""
    j = {"id": uuid.uuid4().hex[:8], "kind": kind, "label": label, "status": "running", "done": 0, "total": 0, "speed": 0, "file": "", "error": None, "started": time.time()}
    j["labelCode"], j["labelVars"] = errors.classify(label)  # traduction du libellé par l'interface
    JOBS[j["id"]] = j

    def progress(p):
        j.update(done=p["done"], total=p["total"], speed=p["speed"], file=p["label"])

    def target():
        try:
            fn(progress, j)
            j["status"] = "done"
        except Exception as e:  # noqa: BLE001
            j.update(status="error", error=str(e))
    threading.Thread(target=target, daemon=True).start()
    return j


# ── Application ───────────────────────────────────────────────────────────────
app = FastAPI(title="Seydam AI", docs_url=None, redoc_url=None)
from . import ide as _ide  # éditeur de code intégré et « Ouvrir dans… »
app.include_router(_ide.router)
auth_web.install(app)  # comptes, sessions, CSRF, rôles et en-têtes de sécurité (voir auth.py / auth_web.py)
from . import savoirs_web  # noqa: E402
app.include_router(savoirs_web.router)  # connaissances, compétences, kits installables
from . import atelier_web  # noqa: E402
app.include_router(atelier_web.router)  # Atelier guidé / libre : mode par dossier, commandes « / », complétion « @ »
from . import design_web  # noqa: E402
app.include_router(design_web.router)  # espace Design du Studio (toile, IA, design ↔ code)
from . import voice_web  # noqa: E402
app.include_router(voice_web.router)  # mode vocal : voix neuronales, tours de parole, apprentissage des langues
from . import hub_web  # noqa: E402
app.include_router(hub_web.router)  # explorateur Hugging Face, veille des modèles, désinstallation, mise à jour du moteur


@app.get("/")
def index():
    return FileResponse(UI / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/terminal/shells")
def terminal_shells(refresh: bool = False):
    from . import terminal
    if refresh:
        terminal.shells(refresh=True)
    return {"shells": terminal.public()}


@app.websocket("/api/terminal/ws")
async def terminal_ws(ws: WebSocket, shell: str = "", path: str = "", cols: int = 100, rows: int = 24):
    """Terminal du système hôte. Réservé à l'interface de Seydam elle-même : hôte local et même origine
    (sinon n'importe quelle page web ouverte dans le navigateur pourrait s'y connecter)."""
    import uuid
    from . import terminal
    host = ws.headers.get("host", "")
    origin = ws.headers.get("origin", "")
    if origin not in (f"http://{host}", f"https://{host}") or not auth.host_access(auth_web.current()):
        await ws.close(code=1008)
        return
    cwd = Path(path).expanduser() if path else Path.home()
    if not cwd.is_dir():
        cwd = Path.home()
    await ws.accept()
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    sid = uuid.uuid4().hex[:10]
    try:
        sess = terminal.Session(sid, shell, str(cwd), cols, rows,
                                on_data=lambda d: loop.call_soon_threadsafe(q.put_nowait, d),
                                on_exit=lambda: loop.call_soon_threadsafe(q.put_nowait, None))
    except Exception as e:  # noqa: BLE001
        await ws.send_text(json.dumps({"t": "err", "d": f"Impossible de lancer le terminal : {e}"}))
        await ws.close()
        return
    terminal.SESSIONS[sid] = sess

    async def pump_out():
        while True:
            d = await q.get()
            if d is None:
                await ws.send_text(json.dumps({"t": "exit"}))
                return
            # regroupe les morceaux déjà arrivés : moins de messages, affichage plus fluide
            while not q.empty() and len(d) < 65536:
                n = q.get_nowait()
                if n is None:
                    q.put_nowait(None)
                    break
                d += n
            await ws.send_text(json.dumps({"t": "o", "d": d}))

    out = asyncio.create_task(pump_out())
    try:
        while True:
            m = json.loads(await ws.receive_text())
            if m.get("t") == "i":
                await asyncio.to_thread(sess.write, str(m.get("d", "")))
            elif m.get("t") == "r":
                sess.resize(m.get("cols", 100), m.get("rows", 24))
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        out.cancel()
        await asyncio.to_thread(sess.close)
        terminal.SESSIONS.pop(sid, None)


@app.get("/favicon.ico")
def favicon():
    return FileResponse(UI / "brand" / "seydam.ico", headers={"Cache-Control": "max-age=86400"})


@app.get("/ui/{folder}/{name}")
def ui_asset(folder: str, name: str):
    """Ressources de l'interface rangées dans un sous-dossier : charte (brand), polices locales (fonts), traductions (locales)."""
    if folder not in ("brand", "fonts", "locales"):
        raise HTTPException(404)
    f = (UI / folder / name).resolve()
    if f.parent != (UI / folder).resolve() or not f.is_file():
        raise HTTPException(404)
    # traductions : revalidées à chaque chargement, pour qu'une mise à jour soit vue tout de suite
    return FileResponse(f, headers={"Cache-Control": "no-cache" if folder == "locales" else "max-age=86400"})


@app.get("/ui/{name}")
def ui_file(name: str):
    f = (UI / name).resolve()
    if f.parent != UI.resolve() or not f.exists():
        raise HTTPException(404)
    return FileResponse(f, headers={"Cache-Control": "no-store"})


def _model_card(st: dict, x: dict) -> dict:
    """Résumé d'un modèle installé pour le sélecteur : vitesse mesurée (ou estimée), contexte, forces."""
    p = st["plans"].get(x["id"]) or {}
    cat = by_id(x["id"]) if x.get("catalog") else None
    tps = (p.get("measured") or {}).get("tg") or (p.get("estimates") or {}).get("tps")
    from .models import _files_of, _managed
    return {"id": x["id"], "name": x["name"], "quant": x["quant"], "fileBytes": x["fileBytes"], "vision": bool(x.get("mmproj")),
            "tuned": bool(p.get("tuned")), "tps": round(tps, 1) if tps else None, "ctx": p.get("ctx"), "measured": bool(p.get("measured")),
            "tags": (cat or {}).get("tags", []), "thinking": bool(router.reasoning_kwargs(x["id"], True)),
            "roles": sorted(router.roles(x)), "source": x.get("source") or ("catalog" if x.get("catalog") else "local"), "repo": x.get("repo") or (cat or {}).get("repo"),
            "license": x.get("license") or (cat or {}).get("license"),
            "external": not any(_managed(f) for f in _files_of(x))}  # fichier importé : la désinstallation ne le supprime pas


@app.get("/api/status")
def status():
    st = config.load()
    hw, eng, i = st.get("hardware") or {}, st.get("engine") or {}, RT.info
    p, m = i["plan"] or {}, i["model"] or {}
    return {
        "status": i["status"], "error": i["error"], "loadMs": i["loadMs"], "notice": i.get("notice"), "noticeCode": errors.classify(i.get("notice"))[0], "unifiedMemory": bool(i.get("unifiedMemory")), "version": __import__("seydam").__version__,
        "model": m and {"id": m["id"], "name": m["name"], "quant": m["quant"], "fileBytes": m["fileBytes"], "vision": bool(m.get("mmproj"))},
        "plan": p and {**{k: p.get(k) for k in ("ctx", "ngl", "nCpuMoe", "mode", "threads", "ubatch", "kvType", "tuned", "measured", "estimates",
                                                "loadMode", "loadS")},
                       "loadProbe": p.get("loadProbe") and {k: p["loadProbe"].get(k) for k in ("mode", "why", "date", "direct", "buffered", "mmap", "where")},
                       "loadModeRefused": [x.get("mode") for x in p.get("loadModeRefused") or []]},
        "engine": {**{k: eng.get(k) for k in ("build", "backend", "cuda")}, "wsl": bool(eng.get("wsl"))},
        "hardware": hw and {"cpu": hw["cpu"]["name"], "cores": hw["cpu"]["physicalCores"], "ram": hw["ram"]["total"], "ramBW": hw["ram"].get("bandwidthGBs"),
                            "gpus": [{"name": g["name"], "vram": g["vram"], "integrated": g["integrated"], "bw": g.get("bandwidthGBs")} for g in hw["gpus"]],
                            "os": hw["os"]["name"]},
        "models": [_model_card(st, x) for x in st["models"]], "autoModel": st.get("autoModel", True),
        "choice": __import__("seydam.autopick", fromlist=["x"]).public(st),
        "kits": st["kits"], "kitPreset": st["kitPreset"], "capabilities": st["kits"], "capabilityPreset": st["kitPreset"], "goal": st["goal"],
        "knowledgePackages": len(__import__("seydam.knowledge", fromlist=["x"]).enabled_packages()),
        "voice": {"installed": st["voice"].get("installed", False), "autoRead": st["voice"].get("autoRead", False), "lang": st["voice"].get("lang") or "fr",
                  **voice_web.status_extra()},
        "web": st.get("web", {}), "embedder": embedder.installed(),
        "learn": learn.stats(store.count()), "docs": docs.counts(), "folders": st["docs"]["folders"],
        "jobs": [j for j in JOBS.values() if j["status"] == "running" or time.time() - j["started"] < 30],
        **auth_web.status_extra(),
    }


@app.post("/api/model")
async def switch_model(req: Request):
    mid = (await req.json()).get("id")
    if not any(m["id"] == mid for m in config.load()["models"]):
        raise HTTPException(404, "modèle non installé")
    ok = await asyncio.to_thread(RT.launch, mid)
    return {"ok": ok, "error": RT.info["error"]}


@app.post("/api/choice")
async def set_choice(req: Request):
    """Impose le modèle par défaut ou celui d'un rôle ({"slot": "default"|"general"|"code"|"reasoning"|"vision", "id": id ou null}).
    null rend le choix à l'automatique. Un choix manuel n'est jamais remplacé par le choix automatique."""
    from . import autopick
    b = await req.json()
    st = config.load()
    try:
        autopick.set_manual(st, b.get("slot") or "default", b.get("id"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    config.save(st)
    return autopick.public(st)


def _route_kw(st: dict) -> dict:
    """Mesures et choix par rôle transmis au routeur."""
    from . import autopick
    return {"speeds": {k: (p.get("measured") or {}).get("tg") or (p.get("estimates") or {}).get("tps", 0) for k, p in st["plans"].items()},
            "load_s": {k: p.get("loadS") for k, p in st["plans"].items()}, "preferred": autopick.preferred(st),
            "voice": voice_web.session_open()}  # conversation vocale ouverte : aucun rechargement de modèle


def _prewarm_role(meta: dict | None) -> None:
    """Studio : charge à l'avance le modèle de l'étape en cours (ouverture du projet, étape validée), pendant que l'utilisateur lit."""
    try:
        st = config.load()
        if not meta or not st.get("autoModel", True) or RT.info["status"] == "loading":
            return
        role = "code" if meta.get("mode") == "libre" else next((r for i, n, r, g in studio.STEPS if i == meta.get("step")), None)
        to, _ = router.choose("", False, st["models"], (RT.info["model"] or {}).get("id"), want=role, **_route_kw(st))
        if to:
            threading.Thread(target=RT.launch, args=(to,), daemon=True).start()
    except Exception:  # noqa: BLE001 - le préchargement ne doit jamais gêner l'ouverture du projet
        pass


@app.post("/api/prewarm")
async def prewarm(req: Request):
    """Commence à charger le modèle qui servira au prochain message (image jointe, étape du Studio) pendant que l'utilisateur écrit."""
    b = await req.json()
    st = config.load()
    if RT.info["status"] == "loading" or not st.get("autoModel", True):
        return {"switch": None}
    to, why = router.choose(b.get("text") or "", bool(b.get("image")), st["models"], (RT.info["model"] or {}).get("id"), want=b.get("role"), **_route_kw(st))
    if to:
        threading.Thread(target=RT.launch, args=(to,), daemon=True).start()
    return {"switch": to, "why": why}


@app.get("/api/catalog")
def catalog():
    st = config.load()
    hw = st["hardware"]
    out = []
    for m in CATALOG:
        p = make_plan(hw, goal=st["goal"], model_id=m["id"]) if hw else {"error": "matériel inconnu"}
        out.append({"id": m["id"], "name": m["name"], "tags": m.get("tags", []), "vision": bool(m.get("vision")), "license": m.get("license"),
                    "installed": any(x["id"] == m["id"] for x in st["models"]),
                    "fit": None if p.get("error") else {"quant": p["quant"], "ctx": p["ctx"], "tps": p["estimates"]["tps"], "mode": p["mode"], "fileGB": round(p["fileBytes"] / 1e9, 1)}})
    return out


@app.post("/api/models/install")
async def install_model(req: Request):
    mid = (await req.json()).get("id")
    m = by_id(mid)
    if not m:
        raise HTTPException(404)
    st = config.load()
    p = make_plan(st["hardware"], goal=st["goal"], model_id=mid)
    if p.get("error"):
        raise HTTPException(400, p["error"])

    def work(progress, j):
        s = config.load()
        j["total"] = download_size(mid, p["quant"])
        e = pull_model(s, mid, p["quant"], progress)
        config.save(s)
        from .__main__ import tune_installed
        tune_installed(s, e, no_tune=True)  # plan enregistré, mesure du disque, choix du modèle par défaut et des rôles
        j["label"] = f"{m['name']} installé"
    return job("model", f"Téléchargement de {m['name']} {p['quant']}", work)


@app.post("/api/tune")
async def tune(req: Request):
    mid = (await req.json()).get("id") or config.load()["active"]

    def work(progress, j):
        from .__main__ import tune_installed
        RT.shutdown()
        s = config.load()
        e = next(x for x in s["models"] if x["id"] == mid)
        tune_installed(s, e)
        RT.launch(mid)
    return job("tune", "Optimisation mesurée (rechargements successifs)", work)


# ── Mode agent (dossier de travail) ──────────────────────────────────────────
# ── Outils connectés (MCP, API OpenAPI) ───────────────────────────────────────
def _mcp_call(fn, *a, **kw):
    from . import mcp
    try:
        return fn(*a, **kw)
    except mcp.MCPError as e:
        raise HTTPException(400, str(e))


@app.get("/api/mcp")
def mcp_list():
    from . import mcp
    return mcp.public_view()


@app.post("/api/mcp/source")
async def mcp_save(req: Request):
    """Ajoute ou modifie une source : {kind: mcp|openapi, name, entry: {command,args,env | url,type,headers | spec,baseUrl,headers}}."""
    from . import mcp
    b = await req.json()
    name = await asyncio.to_thread(_mcp_call, mcp.save_server, b.get("name") or "", b.get("entry") or {}, b.get("kind") or "mcp")
    return {"name": name, **mcp.public_view()}


@app.post("/api/mcp/import")
async def mcp_import(req: Request):
    from . import mcp
    added = await asyncio.to_thread(_mcp_call, mcp.import_config, (await req.json()).get("text") or "")
    return {"added": added, **mcp.public_view()}


@app.post("/api/mcp/update")
async def mcp_update(req: Request):
    """{kind, name, disabled?, approval?, tool?, enabled?}"""
    from . import mcp
    b = await req.json()
    ch = {k: b[k] for k in ("disabled", "approval", "tool", "enabled") if k in b}
    await asyncio.to_thread(_mcp_call, mcp.update_server, b.get("name") or "", b.get("kind") or "mcp", **ch)
    return mcp.public_view()


@app.post("/api/mcp/test")
async def mcp_test(req: Request):
    """Connecte la source et liste ses outils."""
    from . import mcp
    b = await req.json()
    tools = await asyncio.to_thread(_mcp_call, mcp.MANAGER.refresh, b.get("kind") or "mcp", b.get("name") or "")
    return {"count": len(tools), **mcp.public_view()}


@app.post("/api/mcp/remove")
async def mcp_remove(req: Request):
    from . import mcp
    b = await req.json()
    await asyncio.to_thread(_mcp_call, mcp.remove_server, b.get("name") or "", b.get("kind") or "mcp")
    return mcp.public_view()


@app.post("/api/approve")
async def approve(req: Request):
    b = await req.json()
    if not agent.resolve_approval(str(b.get("id")), bool(b.get("ok")), bool(b.get("always"))):
        raise HTTPException(404, "demande expirée")
    return {"ok": True}


@app.post("/api/workspace/check")
async def workspace_check(req: Request):
    from . import workspace
    try:
        p = workspace.validate_root((await req.json()).get("path", ""))
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e))
    entries = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:12]
    return {"path": str(p), "name": p.name, "preview": [x.name + ("/" if x.is_dir() else "") for x in entries]}


@app.post("/api/workspace/pick")
async def workspace_pick(req: Request):
    from . import workspace
    initial = (await req.json()).get("initial")
    path = await asyncio.to_thread(workspace.pick_folder, initial)
    if not path:
        return {"path": None}
    try:
        p = workspace.validate_root(path)
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e))
    return {"path": str(p), "name": p.name}


# ── Profil de la machine ──────────────────────────────────────────────────────
@app.get("/api/profile")
def machine_profile():
    return profile.build(config.load())


# ── Studio ────────────────────────────────────────────────────────────────────
def _project(b: dict) -> tuple:
    try:
        root = workspace.validate_root(b.get("path") or "")
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    meta = studio.load(root)
    if not meta:
        raise HTTPException(404, "Ce dossier n'est pas un projet du Studio.")
    auth_web.check_project(root)  # partage : lecture seule ou édition ; exécuter et modifier exigent l'accès hôte
    return root, meta


def _studio_state(root, meta) -> dict:
    s = studio.state(root, meta)
    _prewarm_role(meta)
    s["estimate"] = profile.project_time(config.load(), len([t for t in s["tasks"] if not t["done"] and t["priority"] != "plus tard"])) if s["tasks"] else None
    return s


def _studio_call(fn, *a):
    try:
        return fn(*a)
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/studio/create")
async def studio_create(req: Request):
    b = await req.json()
    try:
        meta = await asyncio.to_thread(studio.create, b.get("path") or "", b.get("name") or "", b.get("type") or "autre", b.get("level") or "debutant", b.get("idea") or "",
                                   b.get("mode") or "projet")
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    root = workspace.validate_root(b["path"])
    if auth_web.owner_id():
        auth.set_project(str(root), owner=auth_web.owner_id())
    return _studio_state(root, meta)


@app.post("/api/studio/open")
async def studio_open(req: Request):
    b = await req.json()
    try:
        root = workspace.validate_root(b.get("path") or "")
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    meta = studio.load(root)
    auth_web.check_project(root, write=False) if meta else auth_web.require_host()
    if not meta:
        return {"path": str(root), "name": root.name, "project": None,
                "empty": not any(not x.name.startswith(".") for x in root.iterdir())}
    return await asyncio.to_thread(_studio_state, root, meta)


@app.post("/api/studio/validate")
async def studio_validate(req: Request):
    b = await req.json()
    root, meta = _project(b)
    meta = await asyncio.to_thread(_studio_call, studio.validate_step, root, meta, b.get("step"))
    return await asyncio.to_thread(_studio_state, root, meta)


@app.post("/api/studio/back")
async def studio_back(req: Request):
    b = await req.json()
    root, meta = _project(b)
    meta = await asyncio.to_thread(_studio_call, studio.go_back, root, meta, b.get("step"))
    return await asyncio.to_thread(_studio_state, root, meta)


@app.post("/api/studio/meta")
async def studio_meta(req: Request):
    b = await req.json()
    root, meta = _project(b)
    meta = await asyncio.to_thread(studio.update_meta, root, meta, b.get("fields") or {})
    return await asyncio.to_thread(_studio_state, root, meta)


@app.post("/api/studio/tree")
async def studio_tree(req: Request):
    b = await req.json()
    root, _ = _project(b)
    return {"files": await asyncio.to_thread(studio.tree, root)}


@app.post("/api/studio/file")
async def studio_file(req: Request):
    """Lecture (content absent) ou enregistrement (content présent) d'un fichier depuis l'éditeur."""
    b = await req.json()
    root, meta = _project(b)
    ws = workspace.Workspace(str(root), "studio-" + meta["id"])
    try:
        p = ws.resolve(b.get("file") or "", must_exist=b.get("content") is None)
        if b.get("content") is None:
            if p.stat().st_size > 2_000_000:
                raise workspace.WorkspaceError("Fichier trop gros pour l'éditeur (plus de 2 Mo).")
            return {"file": ws.rel(p), "content": ws._read_text(p)}
        auth_web.check_project(root, write=True)
        if ".seydam" in Path(ws.rel(p)).parts or ".git" in Path(ws.rel(p)).parts:
            raise workspace.WorkspaceError("Dossier géré par Seydam.")
        _, ev = await asyncio.to_thread(ws.t_write_file, ws.rel(p), b["content"])  # l'utilisateur édite : sauvegarde et annulation comme pour Seydam
        return {"file": ws.rel(p), "saved": True, "change": ev.get("change")}
    except (workspace.WorkspaceError, OSError) as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/studio/checkpoint")
async def studio_checkpoint(req: Request):
    b = await req.json()
    root, _ = _project(b)
    cid = await asyncio.to_thread(studio.checkpoint, root, (b.get("message") or "Point de restauration manuel")[:120])
    return {"id": cid, "checkpoints": await asyncio.to_thread(studio.checkpoints, root)}


@app.post("/api/studio/restore")
async def studio_restore(req: Request):
    b = await req.json()
    root, meta = _project(b)
    msg = await asyncio.to_thread(_studio_call, studio.restore, root, b.get("id") or "")
    return {"message": msg, **(await asyncio.to_thread(_studio_state, root, studio.load(root)))}


@app.post("/api/studio/run")
async def studio_run(req: Request):
    b = await req.json()
    root, meta = _project(b)
    return await asyncio.to_thread(_studio_call, studio.run, root, meta, b.get("command"))


@app.post("/api/studio/stop")
async def studio_stop(req: Request):
    b = await req.json()
    _, meta = _project(b)
    return {"stopped": studio.stop(meta["id"])}


@app.post("/api/studio/output")
async def studio_output(req: Request):
    b = await req.json()
    _, meta = _project(b)
    return studio.run_output(meta["id"])


@app.post("/api/studio/mockup")
async def studio_mockup(req: Request):
    b = await req.json()
    root, meta = _project(b)
    return {"url": studio.mockup_url(meta, root, b.get("file") or "maquettes/index.html")}


@app.post("/api/workspace/undo")
async def workspace_undo(req: Request):
    from . import workspace
    b = await req.json()
    c = store.get(b.get("conversationId") or "")
    if c:
        auth_web.conv_access(c, "edit")
    if not c or not (c.get("workspace") or {}).get("path"):
        raise HTTPException(404, "conversation sans dossier de travail")
    ch = workspace.find_change(c["id"], str(b.get("changeId")))
    if not ch:
        raise HTTPException(404, "modification introuvable")
    try:
        root = workspace.validate_root(c["workspace"]["path"])
        msg = await asyncio.to_thread(workspace.undo_change, root, ch)
    except (workspace.WorkspaceError, OSError) as e:
        raise HTTPException(400, str(e))
    for m in c["messages"]:
        for x in m.get("changes") or []:
            if x.get("id") == ch["id"]:
                x["undone"] = True
    store.save(c)
    return {"ok": True, "message": msg}


@app.get("/api/jobs")
def jobs():
    return list(JOBS.values())


@app.put("/api/kits")
@app.put("/api/capabilities")  # nouveau nom ; /api/kits reste pour la compatibilité
async def set_kits(req: Request):
    b = await req.json()
    st = config.load()
    if b.get("preset") in PRESETS:
        st["kits"], st["kitPreset"] = dict(PRESETS[b["preset"]]), b["preset"]
    else:
        st["kits"] = {k: bool((b.get("kits") or st["kits"]).get(k, False)) for k in config.DEFAULT_KITS}
        st["kitPreset"] = next((n for n, v in PRESETS.items() if v == st["kits"]), "personnalise")
    config.save(st)
    return {"kits": st["kits"], "kitPreset": st["kitPreset"]}


@app.put("/api/settings")
async def set_settings(req: Request):
    b = await req.json()
    st = config.load()
    if b.get("goal") in ("speed", "balanced", "quality"):
        st["goal"] = b["goal"]
    if "searxng" in b:
        st["web"] = {**st.get("web", {}), "searxng": (b["searxng"] or "").strip() or None}
    if "autoRead" in b:
        st["voice"]["autoRead"] = bool(b["autoRead"])
    if "autoModel" in b:
        st["autoModel"] = bool(b["autoModel"])
    if b.get("voiceLang") in ("fr", "en", "es", "de", "it", "pt", "ar", "auto"):
        st["voice"]["lang"] = b["voiceLang"]
    config.save(st)
    return {"ok": True}


# ── Conversations ─────────────────────────────────────────────────────────────
@app.get("/api/conversations")
def conversations(q: str = ""):
    me = auth_web.current()
    out = []
    for c in store.listing(q):
        lvl = auth.access(c, me)
        if lvl:
            out.append({**c, "shared": lvl != "owner", "level": lvl})
    return out


@app.get("/api/conversations/{cid}")
def conversation(cid: str):
    c = auth_web.conv_access(store.get(cid), "read")
    return {**c, "access": auth.access(c, auth_web.current())}


@app.delete("/api/conversations/{cid}")
def delete_conversation(cid: str):
    if store.get(cid):
        auth_web.conv_access(store.get(cid), "owner")
    store.delete(cid)
    return {"ok": True}


@app.patch("/api/conversations/{cid}")
async def rename_conversation(cid: str, req: Request):
    c = auth_web.conv_access(store.get(cid), "edit")
    c["title"] = ((await req.json()).get("title") or c["title"])[:80]
    store.save(c)
    return {"ok": True}


@app.post("/api/upload")
async def upload(file: UploadFile):
    data = await file.read()
    if len(data) > 50e6:
        raise HTTPException(413, "Fichier trop volumineux (50 Mo max).")
    name = re.sub(r'[<>:"|?*\\/]', "_", Path(file.filename or "fichier").name)
    ext = Path(name).suffix.lower()
    kind = "image" if ext in IMAGE_EXT else "data" if ext in DATA_EXT else "doc"
    if kind == "doc" and docs.read_bytes(name, data) is None:
        raise HTTPException(415, "Format non pris en charge, ou fichier abîmé (formats lus : PDF, Word, Excel, PowerPoint, OpenDocument, RTF, texte et code).")
    if kind == "data" and ext not in (".csv", ".tsv"):
        from . import office
        if office.read(name, data) is None:
            raise HTTPException(415, "Classeur illisible (fichier abîmé ou protégé par un mot de passe).")
    aid = uuid.uuid4().hex[:12]
    d = agent.UPLOADS() / aid
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)
    return {"id": aid, "name": name, "kind": kind, "size": len(data)}


@app.get("/api/uploads/{aid}/{name}")
def get_upload(aid: str, name: str):
    f = (agent.UPLOADS() / aid / name).resolve()
    if not re.fullmatch(r"[a-f0-9]{12}", aid) or agent.UPLOADS().resolve() not in f.parents or not f.exists():
        raise HTTPException(404)
    inline = f.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf", ".txt", ".csv")
    return FileResponse(f, filename=None if inline else f.name)


def _sse(ev: dict) -> bytes:
    return f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode()


@app.post("/api/chat")
async def chat(req: Request):
    b = await req.json()
    if RT.info["status"] != "ready":
        raise HTTPException(503, "Le modèle n'est pas prêt.")
    me = auth_web.current()
    if b.get("conversationId") and store.get(b["conversationId"]):
        c = auth_web.conv_access(store.get(b["conversationId"]), "edit")
    else:
        c = store.new((b.get("content") or "Nouvelle conversation").strip()[:60] or "Nouvelle conversation", owner=auth_web.owner_id())
    w = (b.get("settings") or {}).get("workspace")
    if (w or {}).get("path"):  # Atelier et Studio agissent sur la machine hôte
        auth_web.require_host()
        try:
            wroot = workspace.validate_root(w["path"])
        except workspace.WorkspaceError as e:
            raise HTTPException(400, str(e)) from e
        if studio.load(wroot):
            auth_web.check_project(wroot, write=True)
    if w is not None:  # le dossier de travail est mémorisé avec la conversation
        c["workspace"] = w if w.get("path") else None
    if b.get("regenerate") and c["messages"] and c["messages"][-1]["role"] == "assistant":
        c["messages"].pop()
    else:
        c["messages"].append({"role": "user", "content": b.get("content") or "", "attachments": b.get("attachments") or [], "ts": time.time()})
    store.save(c)
    st = config.load()
    first = len(c["messages"]) == 1
    # Studio : le rôle du modèle suit l'étape (raisonnement pour les specs et le plan, code pour la construction)
    sroot, smeta, studio_role, tasks_before = None, None, None, set()
    if (b.get("settings") or {}).get("studio") and (c.get("workspace") or {}).get("path"):
        try:
            sroot = workspace.validate_root(c["workspace"]["path"]); smeta = studio.load(sroot)
        except workspace.WorkspaceError:
            smeta = None
        if smeta:
            c["studio"] = smeta["id"]; store.save(c)
            smeta.setdefault("turns", {})[smeta["step"]] = smeta.get("turns", {}).get(smeta["step"], 0) + 1  # messages de l'utilisateur par étape
            studio.save(sroot, smeta)
            studio_role = "code" if smeta.get("mode") == "libre" else next(r for i, n, r, g in studio.STEPS if i == smeta["step"])
            tasks_before = {t["id"] for t in studio.parse_tasks(sroot) if t["done"]}
    # Choix automatique du modèle (image → vision, code → spécialiste, raisonnement difficile → modèle qui réfléchit)
    last = c["messages"][-1] if c["messages"][-1]["role"] == "user" else next((m for m in reversed(c["messages"]) if m["role"] == "user"), {})
    switch_to, why = (None, "")
    if (b.get("settings") or {}).get("autoModel", st.get("autoModel", True)):
        has_img = any(a.get("kind") == "image" for a in last.get("attachments") or [])
        switch_to, why = router.choose(last.get("content", ""), has_img, st["models"], (RT.info["model"] or {}).get("id"), want=studio_role,
                                       **{**_route_kw(st), "voice": bool((b.get("settings") or {}).get("voice")) or voice_web.session_open()})
    if switch_to and scheduler.SCHED.running:  # une tâche programmée utilise le moteur : on garde le modèle chargé
        switch_to, why = None, ""
    # Compétence : « @nom » dans le message, sinon choix automatique si une compétence est clairement pertinente
    settings = dict(b.get("settings") or {})
    settings.pop("skill", None)  # jamais fournie par le navigateur : résolue ici, avec les droits du compte
    if last.get("content") and not (c.get("workspace") or {}).get("path"):
        from . import skills
        sk, _ = await asyncio.to_thread(skills.find_mention, last["content"], me)
        auto = False
        if not sk and settings.get("autoSkill", True) and not settings.get("voice"):
            sk, _score = await asyncio.to_thread(skills.auto_pick, last["content"], me)
            auto = bool(sk)
        if sk:
            settings.update(skill=sk, skillAuto=auto)

    async def gen():
        busy = auth_web.busy_enter()
        try:
            async for x in _gen():
                yield x
        finally:
            auth_web.busy_exit(busy)

    async def _gen():
        if switch_to:
            name = next((m["name"] for m in st["models"] if m["id"] == switch_to), switch_to)
            yield _sse({"type": "tool_start", "name": "switch_model", "args": {"id": switch_to}})
            ok = await asyncio.to_thread(RT.launch, switch_to)
            yield _sse({"type": "tool_end", "name": "switch_model", "summary": f"{name} ({why})" if ok else f"échec, modèle actuel conservé"})
            yield _sse({"type": "model", "id": switch_to if ok else None})
            if not ok and RT.info["status"] != "ready":
                yield _sse({"type": "error", "error": RT.info["error"] or "Le modèle n'a pas pu démarrer."})
                return
        rt = RT.ctx()
        msg = {"role": "assistant", "content": "", "reasoning": "", "kits": [], "sources": [], "charts": [], "tools": [], "outputs": [], "changes": [], "ts": time.time()}
        yield _sse({"type": "conversation", "id": c["id"], "title": c["title"]})
        try:
            async for ev in agent.run(c, st, rt, settings):
                t = ev["type"]
                if t == "skill":
                    msg["skill"] = ev["skill"]
                elif t == "delta":
                    msg["content"] += ev["text"]
                elif t == "reasoning":
                    msg["reasoning"] += ev["text"]
                elif t == "replace":
                    msg["content"] = ev["text"]
                elif t == "round":
                    if msg["content"] and not msg["content"].endswith("\n\n"):
                        msg["content"] += "\n\n"
                elif t == "kits":
                    msg["kits"] = ev["kits"]
                elif t == "sources":
                    msg["sources"] = ev["sources"]
                elif t == "tool_end":
                    msg["tools"].append({k: ev.get(k) for k in ("name", "summary", "code", "stdout", "stderr", "command", "exitCode", "refused")})
                    if ev.get("change"):
                        msg["changes"].append(ev["change"])
                    if ev.get("plan"):  # mode libre : dernière version de la liste de tâches
                        msg["plan"] = ev["plan"]
                    msg["charts"] += ev.get("charts") or []
                    msg["outputs"] += ev.get("outputs") or []
                    msg["sources"] = msg["sources"] + [s for s in ev.get("sources") or [] if s["n"] not in {x["n"] for x in msg["sources"]}]
                elif t == "done":
                    tm = ev.get("timings") or {}
                    msg["stats"] = {"tps": round(tm.get("predicted_per_second") or 0, 1), "tokens": tm.get("predicted_n"), "pps": round(tm.get("prompt_per_second") or 0)}
                    msg["kits"], msg["sources"] = ev["kits"], ev["sources"] or msg["sources"]
                yield _sse(ev)
        except (httpx.HTTPError, OSError) as e:
            yield _sse({"type": "error", "error": f"Moteur injoignable : {e}"})
        finally:  # même si l'utilisateur interrompt, on garde la réponse partielle
            if msg["content"] or msg["tools"]:
                c["messages"].append(msg)
                store.save(c)
        if smeta:  # une tâche du plan vient d'être cochée : point de restauration
            done = [t for t in studio.parse_tasks(sroot) if t["done"] and t["id"] not in tasks_before]
            if done:
                cp = await asyncio.to_thread(studio.checkpoint, sroot, "Tâche terminée : " + " ; ".join(f"{t['id']} · {t['title']}" for t in done))
                yield _sse({"type": "studio_tasks", "done": [t["id"] for t in done], "checkpoint": cp})
        if first and msg["content"]:
            title = await agent.make_title(rt["port"], c["messages"][0]["content"], msg["content"])
            if title:
                c["title"] = title; store.save(c)
                yield _sse({"type": "title", "id": c["id"], "title": title})

    async def tracked():  # les tâches programmées attendent que l'utilisateur ait fini
        ACTIVE["n"] += 1
        try:
            async for x in gen():
                yield x
        finally:
            ACTIVE["n"] -= 1; ACTIVE["last"] = time.time()

    return StreamingResponse(tracked(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ── Apprentissage ─────────────────────────────────────────────────────────────
@app.post("/api/feedback")
async def feedback(req: Request):
    b = await req.json()
    c = store.get(b["conversationId"])
    i = int(b["index"])
    if not c or i >= len(c["messages"]) or c["messages"][i]["role"] != "assistant":
        raise HTTPException(404)
    q = next((m["content"] for m in reversed(c["messages"][:i]) if m["role"] == "user"), "")
    m = c["messages"][i]
    m["feedback"] = {"rating": b.get("rating"), "correction": b.get("correction")}
    store.save(c)
    await asyncio.to_thread(learn.record, c["id"], i, q, agent.strip_think(m["content"]), b.get("rating"), b.get("correction"),
                            (m.get("skill") or {}).get("id"))
    return learn.stats(store.count())


@app.get("/api/learn/export")
def learn_export(kind: str = "dpo"):
    return PlainTextResponse(learn.export(kind), headers={"Content-Disposition": f'attachment; filename="seydam-{kind}.jsonl"'})


# ── Documents ─────────────────────────────────────────────────────────────────
@app.get("/api/docs")
def docs_status():
    st = config.load()
    return {**docs.counts(), "folders": st["docs"]["folders"], "vaults": docs.obsidian_vaults(), "embedder": embedder.installed()}


@app.put("/api/docs/folders")
async def docs_folders(req: Request):
    folders = [f.strip() for f in (await req.json()).get("folders", []) if f.strip()]
    bad = [f for f in folders if not Path(f).is_dir()]
    if bad:
        raise HTTPException(400, "Dossier introuvable : " + ", ".join(bad))
    st = config.load()
    st["docs"]["folders"] = folders
    config.save(st)
    from . import knowledge
    threading.Thread(target=docs.reindex, args=(knowledge.index_folders(folders),), daemon=True).start()
    return {"ok": True}


@app.post("/api/docs/reindex")
def docs_reindex():
    from . import knowledge
    threading.Thread(target=docs.reindex, args=(knowledge.index_folders(config.load()["docs"]["folders"]),), daemon=True).start()
    return {"ok": True}


@app.post("/api/docs/upload")
async def docs_upload(file: UploadFile):
    data = await file.read()
    r = await asyncio.to_thread(docs.add_upload, file.filename or "document", data)
    if not r["ok"]:
        raise HTTPException(415, r["error"])
    return r


@app.post("/api/embedder/install")
def embedder_install():
    return job("embedder", "Modèle d'embeddings (330 Mo)", lambda progress, j: embedder.install_embedder(progress))


# ── Mémoire ───────────────────────────────────────────────────────────────────
@app.get("/api/memory")
def memory_list():
    return memory.all_items(owner=auth_web.owner_id())


@app.post("/api/memory")
async def memory_add(req: Request):
    t = ((await req.json()).get("text") or "").strip()
    if not t:
        raise HTTPException(400)
    return await asyncio.to_thread(memory.add, t, "manuel", auth_web.owner_id())


@app.delete("/api/memory/{mid}")
def memory_delete(mid: str):
    memory.delete(mid, owner=auth_web.owner_id())
    return {"ok": True}


# ── Voix ──────────────────────────────────────────────────────────────────────
@app.post("/api/voice/install")
def voice_install():
    return job("voice", "Dictée locale (whisper.cpp)", lambda progress, j: voice.install(progress))


@app.post("/api/voice/transcribe")
async def voice_transcribe(req: Request):
    wav = await req.body()
    lang = req.query_params.get("lang")
    lang = lang if lang in ("fr", "en", "es", "de", "it", "pt", "ar", "auto") else None
    try:
        return {"text": await asyncio.to_thread(voice.transcribe, wav, lang)}
    except (RuntimeError, httpx.HTTPError) as e:
        raise HTTPException(503, str(e)) from e


# ── Tâches programmées ────────────────────────────────────────────────────────
ACTIVE = {"n": 0, "last": 0.0}  # réponses en cours pour l'utilisateur, et fin de la dernière


def _sched_busy() -> bool:
    return ACTIVE["n"] > 0 or RT.info["status"] == "loading"


def _sched_apply(msg: dict, ev: dict) -> None:
    t = ev["type"]
    if t == "delta":
        msg["content"] += ev["text"]
    elif t == "replace":
        msg["content"] = ev["text"]
    elif t == "round" and msg["content"] and not msg["content"].endswith("\n\n"):
        msg["content"] += "\n\n"
    elif t == "sources":
        msg["sources"] = ev["sources"]
    elif t == "tool_end":
        msg["tools"].append({k: ev.get(k) for k in ("name", "summary", "code", "stdout", "stderr", "command", "exitCode", "refused")})
        if ev.get("change"):
            msg["changes"].append(ev["change"])
        msg["charts"] += ev.get("charts") or []
        msg["outputs"] += ev.get("outputs") or []
    elif t == "done":
        tm = ev.get("timings") or {}
        msg["stats"] = {"tps": round(tm.get("predicted_per_second") or 0, 1), "tokens": tm.get("predicted_n"), "pps": round(tm.get("prompt_per_second") or 0)}


async def _run_scheduled(task: dict) -> dict:
    """Exécute une tâche comme une conversation « [Tâche] nom — date », sans personne pour approuver."""
    st = config.load()
    if RT.info["status"] != "ready":
        return {"status": scheduler.STATUS_FAIL, "error": "le modèle n'est pas prêt : " + (RT.info["error"] or RT.info["status"])}
    cur = (RT.info["model"] or {}).get("id")
    want = cur
    if task.get("model") and task["model"] != "auto" and any(m["id"] == task["model"] for m in st["models"]):
        want = task["model"]
    elif st.get("autoModel", True):
        want = router.choose(task["prompt"], False, st["models"], cur, **_route_kw(st))[0] or cur
    note = None
    if want != cur and voice_web.session_open():  # conversation vocale en cours : aucun rechargement
        want, note = cur, "modèle actuel conservé (conversation vocale en cours)"
    if want != cur:
        heavy = ((st["plans"].get(want) or {}).get("loadS") or 99) > router.quick_load_s(_route_kw(st)["load_s"])
        if heavy and time.time() - ACTIVE["last"] < 600:  # l'utilisateur est actif : pas de long changement de modèle
            want, note = cur, "modèle actuel conservé (utilisateur actif)"
        elif not await asyncio.to_thread(RT.launch, want):
            return {"status": scheduler.STATUS_FAIL, "error": "changement de modèle impossible : " + (RT.info["error"] or "?")}
    c = store.new(f"[Tâche] {task['name']} — {time.strftime('%d/%m/%Y %H:%M')}")
    c["task"], c["owner"] = task["id"], task.get("owner")
    if task.get("mode") == "atelier" and task.get("workspace"):
        c["workspace"] = {"path": task["workspace"], "policy": task.get("policy", "readonly")}
    c["messages"].append({"role": "user", "content": task["prompt"], "attachments": [], "ts": time.time()})
    store.save(c)
    st2 = {**st, "kits": {**st["kits"], "web": bool(task.get("web")) and st["kits"].get("web", False)}}
    settings = {"thinking": True, "unattended": True, "workspace": c.get("workspace") or {"path": None}}
    msg = {"role": "assistant", "content": "", "reasoning": "", "kits": [], "sources": [], "charts": [], "tools": [], "outputs": [], "changes": [], "ts": time.time()}
    err = None
    try:
        async for ev in agent.run(c, st2, RT.ctx(), settings):
            if ev["type"] == "error":
                err = ev["error"]
            _sched_apply(msg, ev)
    except (httpx.HTTPError, OSError) as e:
        err = f"moteur injoignable : {e}"
    finally:
        if msg["content"] or msg["tools"] or err:
            if err:
                msg["content"] += f"\n\n**Erreur :** {err}"
            c["messages"].append(msg); store.save(c)
    text = agent.strip_think(msg["content"]).strip()
    ok = bool(text) and not err
    return {"status": scheduler.STATUS_OK if ok else scheduler.STATUS_FAIL, "convId": c["id"], "excerpt": (note + " — " if note else "") + text[:400],
            "error": err or (None if text else "réponse vide"), "model": want}


def _sched_err(e: Exception):
    raise HTTPException(400, str(e))


@app.get("/api/schedule")
def schedule_list():
    return {"tasks": [scheduler.public(t) for t in scheduler.load_all()], "state": scheduler.SCHED.state(), "now": time.time()}


@app.post("/api/schedule/preview")
async def schedule_preview(req: Request):
    try:
        s = scheduler.normalize((await req.json()).get("schedule"))
        return {"schedule": s, "description": scheduler.describe(s), "next": scheduler.upcoming(s, 5)}
    except scheduler.ScheduleError as e:
        _sched_err(e)


@app.get("/api/schedule/feed")
def schedule_feed(after: int = 0):
    return {"seq": scheduler.SCHED.seq, "items": [x for x in scheduler.SCHED.feed if x["seq"] > after], "state": scheduler.SCHED.state()}


@app.post("/api/schedule")
async def schedule_create(req: Request):
    try:
        t = await asyncio.to_thread(scheduler.create, await req.json())
    except scheduler.ScheduleError as e:
        _sched_err(e)
    scheduler.SCHED.poke()
    return scheduler.public(t)


@app.put("/api/schedule/{tid}")
async def schedule_update(tid: str, req: Request):
    try:
        t = await asyncio.to_thread(scheduler.update, tid, await req.json())
    except scheduler.ScheduleError as e:
        _sched_err(e)
    if t is None:
        raise HTTPException(404, "tâche introuvable")
    scheduler.SCHED.poke()
    return scheduler.public(t)


@app.delete("/api/schedule/{tid}")
def schedule_delete(tid: str):
    if not scheduler.delete(tid):
        raise HTTPException(404, "tâche introuvable")
    return {"ok": True}


@app.post("/api/schedule/{tid}/run")
async def schedule_run(tid: str):
    if not scheduler.get(tid):
        raise HTTPException(404, "tâche introuvable")
    if scheduler.SCHED.queue is None:
        raise HTTPException(503, "planificateur arrêté")
    queued = await scheduler.SCHED.enqueue(tid, "manuelle")
    return {"queued": queued, "state": scheduler.SCHED.state()}


@app.get("/api/schedule/{tid}/history")
def schedule_history(tid: str):
    t = scheduler.get(tid)
    if not t:
        raise HTTPException(404, "tâche introuvable")
    return {"history": t.get("history") or []}


async def _sched_start():
    from . import modelwatch
    scheduler.SCHED.add_system("model-watch", "Veille des modèles", lambda now: modelwatch.due(now), hub_web.watch_job)
    await scheduler.SCHED.start(_run_scheduled, _sched_busy)


async def _sched_stop():
    await scheduler.SCHED.stop()


app.router.on_startup.append(_sched_start)
app.router.on_shutdown.append(_sched_stop)


# ── API compatible OpenAI (relais vers llama-server) ──────────────────────────
@app.api_route("/v1/{path:path}", methods=["GET", "POST"])
async def openai_proxy(path: str, req: Request):
    port = config.load()["server"]["enginePort"]
    client = httpx.AsyncClient(timeout=None)
    up = client.build_request(req.method, f"http://127.0.0.1:{port}/v1/{path}", content=await req.body(),
                              headers={"Content-Type": req.headers.get("content-type", "application/json")})
    try:
        r = await client.send(up, stream=True)
    except httpx.HTTPError:
        await client.aclose()
        return JSONResponse({"error": "moteur indisponible"}, 503)

    async def body():
        try:
            async for chunk in r.aiter_raw():
                yield chunk
        finally:
            await r.aclose(); await client.aclose()
    return StreamingResponse(body(), status_code=r.status_code, media_type=r.headers.get("content-type"))


def serve(port: int | None = None, open_browser: bool = True, host: str | None = None) -> None:
    st = config.load()
    if not st.get("engine") or not st["models"]:
        raise RuntimeError("Rien d'installé. Lance d'abord : seydam setup")
    port = port or st["server"]["port"]
    host = host or st["server"].get("host") or "127.0.0.1"
    auth.LISTEN["host"] = host
    ssl = {}
    if not auth.is_loopback(host):  # ouvert au réseau : comptes obligatoires et HTTPS uniquement
        if auth.needs_setup():
            raise RuntimeError("Accès réseau refusé : crée d'abord le compte administrateur (en local, Réglages → Compte).")
        cert, key = auth_web.ensure_cert()
        ssl = {"ssl_certfile": cert, "ssl_keyfile": key}
        print(f"\n  {bold('Seydam AI')} (réseau, HTTPS) → " + ", ".join(cyan(f"https://{a}:{port}") for a in ["localhost", *auth_web.local_addresses()]))
        print("  Certificat auto-signé : le navigateur demandera de l'accepter une fois. Connexion obligatoire.\n")
    else:
        print(f"\n  {bold('Seydam AI')} → {cyan(f'http://127.0.0.1:{port}')}   (API OpenAI : http://127.0.0.1:{port}/v1)\n")
    from . import autopick
    try:  # règles du choix automatique mises à jour entre deux versions : on le recalcule (les choix manuels restent)
        autopick.apply(st)
        config.save(st)
    except Exception:  # noqa: BLE001
        pass
    threading.Thread(target=RT.launch, args=(autopick.startup_model(st),), daemon=True).start()
    voice_web.warm_import()  # voix neuronales prêtes avant la première conversation vocale
    if st["docs"]["folders"] or P.library.exists():
        from . import knowledge
        threading.Thread(target=docs.reindex, args=(knowledge.index_folders(st["docs"]["folders"]),), daemon=True).start()
    if open_browser:
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{port}" if not ssl else f"https://localhost:{port}")).start()
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning", **ssl)
    finally:
        RT.shutdown(); embedder.stop(); voice.stop(); studio.stop_all()
        from . import terminal; terminal.close_all()
        from . import mcp; mcp.MANAGER.close_all()
