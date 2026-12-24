"""Routes de l'explorateur Hugging Face, de la veille des modèles et de la gestion des modèles installés
(désinstallation, rôles, courte mesure de vitesse, mise à jour du moteur). Réservées aux administrateurs (auth_web)."""
from __future__ import annotations

import asyncio
import contextlib
import threading

import httpx
from fastapi import APIRouter, HTTPException, Request

from . import config, errors, hub, modelwatch

router = APIRouter()


def _label(j: dict, text: str) -> None:
    """Libellé final d'une tâche longue, avec son code de traduction."""
    j["label"] = text
    j["labelCode"], j["labelVars"] = errors.classify(text)


def _srv():
    from . import server
    return server


def _hub_call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except hub.HubError as e:
        raise HTTPException(400, str(e))
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Hugging Face injoignable : {e}")


@router.get("/api/hub/search")
async def hub_search(q: str = "", sort: str = "popular"):
    return {"results": await asyncio.to_thread(_hub_call, hub.search, q, sort, 30)}


@router.get("/api/hub/model")
async def hub_model(repo: str):
    st = config.load()
    d = await asyncio.to_thread(_hub_call, hub.details, repo, st, True)
    d.pop("files", None)
    d["installed"] = [m["id"] for m in st["models"] if m.get("repo") == d["repo"]]
    return d


@router.post("/api/hub/install")
async def hub_install(req: Request):
    """Télécharge un modèle choisi par l'utilisateur. Rien ne se lance sans ce clic (la veille ne fait que proposer)."""
    b = await req.json()
    repo, quant = hub.check_repo(b.get("repo") or ""), str(b.get("quant") or "").upper()
    if not quant:
        raise HTTPException(400, "quantification requise")
    S = _srv()

    def work(progress, j):
        s = config.load()
        e = hub.install(s, repo, quant, progress, j, b.get("roles"))
        s2 = config.load()  # le téléchargement a pu durer : on relit l'état avant d'écrire
        s2["models"] = [m for m in s2["models"] if m["id"] != e["id"]] + [e]
        config.save(s2)
        try:
            from .__main__ import tune_installed
            tune_installed(s2, e, no_tune=True)  # plan, mesure du disque, choix du modèle par défaut et des rôles
        except Exception as ex:  # noqa: BLE001 - le modèle est installé ; le plan sera calculé au premier chargement
            from . import autopick
            s3 = config.load(); autopick.apply(s3); config.save(s3)
            j["warning"] = str(ex)
        _label(j, f"{e['name']} installé")
        j["model"] = e["id"]
    return S.job("model", f"Téléchargement de {hub.display_name(repo)} {quant}", work)


@router.get("/api/hub/watch")
def hub_watch():
    S = _srv()
    job = S.scheduler.SCHED.system.get("model-watch") or {}
    return {**modelwatch.public(), "running": bool(job.get("running"))}


@router.put("/api/hub/watch")
async def hub_watch_settings(req: Request):
    try:
        modelwatch.update_settings(await req.json())
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    return hub_watch()


@router.post("/api/hub/watch/run")
async def hub_watch_run():
    S = _srv()
    if "model-watch" not in S.scheduler.SCHED.system:
        raise HTTPException(503, "planificateur arrêté")
    asyncio.create_task(S.scheduler.SCHED.run_system("model-watch"))
    await asyncio.sleep(0)
    return hub_watch()


@router.post("/api/hub/watch/dismiss")
async def hub_watch_dismiss(req: Request):
    try:
        modelwatch.dismiss((await req.json()).get("repo") or "")
    except hub.HubError as e:
        raise HTTPException(400, str(e))
    return hub_watch()


def watch_job() -> dict:
    """Passe de veille lancée par le planificateur ; notification seulement s'il y a des nouveautés."""
    r = modelwatch.run()
    return {**r, "notify": r["new"] or 0, "text": f"{r['new']} nouveau(x) modèle(s) à découvrir" if r["new"] else ""}


# ── Modèles installés ─────────────────────────────────────────────────────────
@router.delete("/api/models/{mid}")
async def model_uninstall(mid: str):
    from .models import uninstall
    S = _srv()
    st = config.load()
    if not any(m["id"] == mid for m in st["models"]):
        raise HTTPException(404, "modèle non installé")
    if (S.RT.info.get("model") or {}).get("id") == mid:
        def arret():
            with S.moteur_a_soi():
                S.RT.shutdown()
        await asyncio.to_thread(arret)  # le moteur tient le fichier ouvert ; les réponses en cours finissent d'abord
        S.RT.info.update(model=None, plan=None)
    try:
        res = await asyncio.to_thread(uninstall, st, mid)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    config.save(st)
    return res


@router.put("/api/models/{mid}/roles")
async def model_roles(mid: str, req: Request):
    from .models import set_roles
    st = config.load()
    try:
        e = set_roles(st, mid, (await req.json()).get("roles") or [])
    except RuntimeError as ex:
        raise HTTPException(404, str(ex))
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    config.save(st)
    return {"id": mid, "roles": e["roles"]}


@router.post("/api/models/{mid}/measure")
async def model_measure(mid: str):
    """Courte mesure de vitesse réelle (une génération d'environ 128 tokens) pour que le choix automatique ait une mesure.
    Charge le modèle (la carte graphique est occupée quelques secondes), puis recharge le modèle précédent."""
    S = _srv()
    if not any(m["id"] == mid for m in config.load()["models"]):
        raise HTTPException(404, "modèle non installé")

    def work(progress, j):
        from . import autopick
        from .autotune import _measure
        prev = (S.RT.info.get("model") or {}).get("id")
        with S.moteur_a_soi():
            if not S.RT.launch(mid):
                raise RuntimeError(S.RT.info.get("error") or "chargement impossible")
            st = config.load()
            r = _measure(st["server"]["enginePort"])
        st = config.load()
        p = st["plans"].setdefault(mid, {})
        p["measured"] = {**(p.get("measured") or {}), "tg": round(r["tg"], 1), "pp": round(r["pp"], 1), "quick": True}
        autopick.apply(st)
        config.save(st)
        _label(j, f"{r['tg']:.0f} tok/s mesurés")
        j["result"] = {"tg": round(r["tg"], 1), "pp": round(r["pp"], 1)}
        if prev and prev != mid:
            threading.Thread(target=S._charger, args=(prev, True, False), daemon=True).start()
    return S.job("measure", "Mesure de vitesse", work)


@router.post("/api/engine/update")
async def engine_update():
    """Met à jour llama.cpp (nouvelle version installée à côté, vérifiée, puis adoptée ; retour arrière si le modèle
    actif ne se charge plus)."""
    S = _srv()

    def work(progress, j):
        from .engine import update_engine
        st = config.load()
        active = (S.RT.info.get("model") or {}).get("id") or st.get("active")
        r = update_engine(st, progress)
        if not r["updated"]:
            _label(j, f"Moteur déjà à jour ({r['build']})")
            return
        with S.moteur_a_soi():
            S.RT.shutdown()
            config.save(st)
            charge = not active or S.RT.launch(active)
            if not charge:
                st = config.load()
                st["engine"] = st.pop("enginePrevious")
                if st["engine"].get("wsl"):
                    st["engineWsl"] = st["engine"]
                config.save(st)
                S.RT.launch(active)
        if not charge:
            raise RuntimeError(f"llama.cpp {r['build']} ne charge pas le modèle actif : retour à {r['previous']}")
        _label(j, f"Moteur mis à jour : llama.cpp {r['build']}")
    return S.job("engine", "Mise à jour du moteur llama.cpp", work)


def engine_public(st: dict) -> dict:
    """Moteur utilisé, où il tourne et pourquoi (pour l'interface : raisons en codes, textes traduits côté navigateur)."""
    from . import migrate, platforms
    eng = st.get("engine") or {}
    fb = eng.get("fallback") or {}
    return {"platform": platforms.current(), "mode": st.get("engineMode") or "auto",
            "where": "wsl" if eng.get("wsl") else "system" if eng.get("system") else "native" if eng else None,
            "distro": (eng.get("wsl") or {}).get("distro"), "build": eng.get("build"), "backend": eng.get("backend"),
            "cuda": eng.get("cuda"), "choice": eng.get("choice"), "fallback": fb and {"reason": fb.get("reason"), "code": fb.get("code")},
            "verified": bool(eng.get("verified")), "nativeAvailable": bool((st.get("engineWindows") or {}).get("server")),
            "migration": migrate.status(st)}


@router.get("/api/engine")
async def engine_info():
    return await asyncio.to_thread(lambda: engine_public(config.load()))


@router.post("/api/engine/mode")
async def engine_mode(req: Request):
    """Change le mode du moteur (auto : natif, WSL en secours ; native ; wsl). Téléchargement éventuel en tâche de fond."""
    from .engine import MODES
    mode = (await req.json()).get("mode")
    if mode not in MODES:
        raise HTTPException(400, "mode : auto, native ou wsl")
    S = _srv()

    def work(progress, j):
        from .engine import switch_mode
        st = config.load()
        active = (S.RT.info.get("model") or {}).get("id") or st.get("active")
        changed = switch_mode(st, mode, progress)
        config.save(st)
        if not changed:
            _label(j, "Moteur inchangé")
            return
        with S.moteur_a_soi():
            S.RT.shutdown()
            if active:
                S.RT.launch(active)
        _label(j, "Moteur WSL actif" if st["engine"].get("wsl") else "Moteur natif actif")
    return S.job("engine", "Changement de moteur", work)


@router.post("/api/engine/migrate")
async def engine_migrate(req: Request):
    """Modèles rangés dans WSL : copy (copie sur le disque Windows, original gardé), move (copie vérifiée puis retrait
    de l'original) ou keep (laissés en place, la question n'est plus posée). Jamais déclenché automatiquement."""
    b = await req.json()
    action, ids = b.get("action"), b.get("ids")
    if action not in ("copy", "move", "keep"):
        raise HTTPException(400, "action : copy, move ou keep")
    from . import migrate
    if action == "keep":
        st = config.load()
        r = migrate.run(st, "keep", ids)
        config.save(st)
        return r
    S = _srv()

    def work(progress, j):
        st = config.load()
        active = (S.RT.info.get("model") or {}).get("id")
        moving = {c["id"] for c in migrate.candidates(st) if ids is None or c["id"] in ids}
        with S.moteur_a_soi() if action == "move" and active in moving else contextlib.nullcontext(False) as arrete:
            if arrete:
                S.RT.shutdown()  # le fichier ouvert par le moteur ne peut pas être retiré
            r = migrate.run(st, action, ids, progress)
        config.save(st)
        j["result"] = r
        if r.get("errors"):
            raise RuntimeError("; ".join(f"{e['id']} : {e['error']}" for e in r["errors"]))
        _label(j, f"{len(r['copied'])} fichier(s) copié(s) sur le disque Windows")
        if action == "move" and active in moving:
            S.RT.launch(active)
    return S.job("migrate", "Modèles de WSL vers le disque Windows", work)
