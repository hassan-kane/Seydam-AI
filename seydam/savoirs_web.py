"""Routes des savoirs : connaissances (encyclopédie .zim, collections), compétences (avec évaluation) et kits installables.

Droits : les paquets .zim et le moteur de lecture sont communs à la machine (administrateurs) ; collections et compétences
appartiennent à leur créateur (partage possible) ; un kit qui ajoute des outils connectés, des paquets ou change les
capacités demande un administrateur et l'accord explicite, élément par élément.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import threading
import time

import httpx
from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response, StreamingResponse

from . import auth, auth_web, kitpkg, knowledge, sciences, skills

router = APIRouter()


def _srv():
    from . import server
    return server


def _me() -> dict:
    return auth_web.current()


def _err(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except (knowledge.KnowledgeError, skills.SkillError, kitpkg.KitError) as e:
        raise HTTPException(400, str(e)) from e


# ── Connaissances : encyclopédie hors ligne ───────────────────────────────────
@router.get("/api/knowledge")
def knowledge_overview():
    me = _me()
    jobs = [j for j in _srv().JOBS.values() if j["kind"].startswith("zim") and (j["status"] == "running" or time.time() - j["started"] < 30)]
    admin = auth.can(me, "savoirs.admin")
    pk = [p if admin else {k: v for k, v in p.items() if k != "file"} for p in knowledge.packages()]
    return {**knowledge.status(), "packages": pk, "catalog": knowledge.catalog(), "partials": knowledge.partials() if admin else [], "sciences": sciences.vue(),
            "collections": knowledge.collections(me), "jobs": jobs, "admin": admin, "host": auth.host_access(me)}


@router.post("/api/knowledge/catalog/refresh")
async def knowledge_refresh():
    auth_web.require("savoirs.admin")
    r = await asyncio.to_thread(knowledge.refresh_catalog)
    return {**r, "catalog": knowledge.catalog()}


@router.get("/api/knowledge/catalog/search")
async def knowledge_remote(q: str = "", lang: str = ""):
    auth_web.require("savoirs.admin")
    if len(q.strip()) < 2:
        raise HTTPException(400, "Tape au moins deux lettres.")
    return {"results": await asyncio.to_thread(_err, knowledge.search_remote, q.strip(), lang.strip()[:3])}


def start_download(item: dict, owner: str | None, kit: str | None = None, ref: str | None = None) -> dict:
    def work(progress, j):
        ev = threading.Event()
        knowledge.CANCEL[j["id"]] = ev
        try:
            p = knowledge.download(item, progress, ev, owner, kit)
            j["package"] = p["id"]
            knowledge.indexer_manquants()
            if kit:
                kitpkg.add_downloaded_zim(kit, ref, p["id"])
        finally:
            knowledge.CANCEL.pop(j["id"], None)
    return _srv().job("zim", item.get("title") or item.get("name") or "Paquet .zim", work)


@router.post("/api/knowledge/zim/download")
async def zim_download(req: Request):
    """{name, flavour} d'un paquet du catalogue, ou {url, title, size} d'un résultat de recherche Kiwix."""
    auth_web.require("savoirs.admin")
    b = await req.json()
    item = {k: b.get(k) for k in ("name", "flavour", "url", "title", "size", "sha256", "lang")}
    if not item.get("url") and not item.get("name"):
        raise HTTPException(400, "Paquet non précisé.")
    if item.get("url") and not re.match(r"^https?://", item["url"]):
        raise HTTPException(400, "Adresse invalide.")
    if not item.get("url"):
        cached = next((c for c in knowledge.catalog() if c["name"] == item["name"] and c["flavour"] == (item.get("flavour") or "")), None)
        if cached:
            item["title"] = item.get("title") or cached["title"]
    return start_download(item, auth_web.owner_id())


@router.post("/api/knowledge/sciences")
async def sciences_installer(req: Request):
    """{domaines: [...], niveau: essentiel|complet} : installe en une fois les sources scientifiques choisies."""
    auth_web.require("savoirs.admin")
    b = await req.json()
    ids = [str(x) for x in b.get("domaines") or []]
    lot = await asyncio.to_thread(_err, sciences.manquants, ids, str(b.get("niveau") or "essentiel"))
    if not lot:
        raise HTTPException(400, "Ces sources sont déjà installées.")
    if any(j["kind"] == "zim-lot" and j["status"] == "running" for j in _srv().JOBS.values()):
        raise HTTPException(409, "Une installation est déjà en cours : attends qu'elle se termine ou mets-la en pause.")
    await asyncio.to_thread(_err, sciences.verifier_place, lot)
    owner = auth_web.owner_id()

    def work(progress, j):
        ev = knowledge.CANCEL[j["id"]] = threading.Event()
        try:
            rates = sciences.installer(lot, progress, ev, owner)
        finally:
            knowledge.CANCEL.pop(j["id"], None)
            knowledge.indexer_manquants()
        if rates:
            raise knowledge.KnowledgeError(" ; ".join(rates[:3]))
    return _srv().job("zim-lot", "Connaissances scientifiques", work)


@router.post("/api/knowledge/zim/cancel")
async def zim_cancel(req: Request):
    auth_web.require("savoirs.admin")
    ev = knowledge.CANCEL.get(str((await req.json()).get("job")))
    if ev:
        ev.set()
    return {"ok": bool(ev)}


@router.post("/api/knowledge/zim/add")
async def zim_add(req: Request):
    """Paquet .zim déjà présent sur la machine (par exemple une bibliothèque Kiwix existante) : référencé, pas copié."""
    auth_web.require("savoirs.admin"); auth_web.require_host()
    path = str((await req.json()).get("path") or "").strip().strip('"')
    p = await asyncio.to_thread(_err, knowledge.register_file, path, auth_web.owner_id())
    await asyncio.to_thread(knowledge.indexer_manquants)
    return p


@router.patch("/api/knowledge/zim/{pid}")
async def zim_update(pid: str, req: Request):
    auth_web.require("savoirs.admin")
    return _err(knowledge.set_enabled, pid, bool((await req.json()).get("enabled")))


@router.delete("/api/knowledge/zim/{pid}")
def zim_delete(pid: str):
    auth_web.require("savoirs.admin")
    _err(knowledge.remove_package, pid)
    return {"ok": True}


@router.get("/api/knowledge/zim/{pid}/search")
async def zim_search(pid: str, q: str = ""):
    if not q.strip():
        return {"results": []}
    return {"results": await asyncio.to_thread(_err, knowledge.search_zim, q, [pid], 6)}


@router.get("/api/knowledge/zim/{pid}/article")
async def zim_article(pid: str, path: str):
    return await asyncio.to_thread(_err, knowledge.read_article, pid, path)


@router.get("/api/knowledge/zim/{pid}/page")
async def zim_page(pid: str, path: str):
    """Article lisible dans le navigateur (texte seul : le HTML du paquet n'est jamais exécuté)."""
    try:
        a = await asyncio.to_thread(knowledge.read_article, pid, path)
    except knowledge.KnowledgeError as e:
        raise HTTPException(404, str(e)) from e
    pk = (knowledge.load()["packages"].get(pid) or {}).get("title", "")
    paras = "".join(f"<p>{html.escape(p)}</p>" for p in re.split(r"\n\s*\n", a["text"]) if p.strip())
    return HTMLResponse(f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>{html.escape(a['title'])} — Seydam AI</title>
<link rel="stylesheet" href="/ui/style.css"><link rel="stylesheet" href="/ui/savoirs.css"></head>
<body class="sv-reader"><article><small>{html.escape(pk)} · lecture hors ligne</small><h1>{html.escape(a['title'])}</h1>{paras}</article></body></html>""")


# ── Connaissances personnelles : collections ──────────────────────────────────
def _coll(cid: str, need: str = "read") -> dict:
    c = knowledge.get_collection(cid)
    if not c or not knowledge.can(c, _me()):
        raise HTTPException(404, "Collection introuvable.")
    if need == "edit" and not knowledge.can(c, _me(), "edit"):
        raise HTTPException(403, "Collection en lecture seule.")
    return c


@router.get("/api/collections")
def collections_list():
    return knowledge.collections(_me())


@router.post("/api/collections")
async def collection_create(req: Request):
    me = _me()
    if not auth.can(me, "savoirs.write"):
        raise HTTPException(403, "Les invités ne peuvent pas créer de collection.")
    return _err(knowledge.create_collection, await req.json(), auth_web.owner_id(), auth.host_access(me))


@router.put("/api/collections/{cid}")
async def collection_update(cid: str, req: Request):
    _coll(cid, "edit")
    c = _err(knowledge.update_collection, cid, await req.json(), auth.host_access(_me()))
    if c.get("folders"):
        st = _srv().config.load()
        threading.Thread(target=_srv().docs.reindex, args=(knowledge.index_folders(st["docs"]["folders"]),), daemon=True).start()
    return c


@router.delete("/api/collections/{cid}")
def collection_delete(cid: str):
    c = _coll(cid, "edit")
    if auth.owner_of(c) != (auth_web.owner_id() or auth.legacy_owner()) and not auth.can(_me(), "savoirs.admin"):
        raise HTTPException(403, "Seul le propriétaire peut supprimer la collection.")
    _err(knowledge.delete_collection, cid)
    return {"ok": True}


@router.post("/api/collections/{cid}/files")
async def collection_upload(cid: str, file: UploadFile):
    _coll(cid, "edit")
    data = await file.read()
    if len(data) > 60e6:
        raise HTTPException(413, "Fichier trop volumineux (60 Mo max).")
    return await asyncio.to_thread(_err, knowledge.add_file, cid, file.filename or "document", data)


@router.delete("/api/collections/{cid}/files")
def collection_unfile(cid: str, name: str):
    _coll(cid, "edit")
    knowledge.remove_file(cid, name)
    return {"ok": True}


@router.get("/api/collections/{cid}/search")
async def collection_search(cid: str, q: str = ""):
    _coll(cid)
    return {"results": await asyncio.to_thread(knowledge.search_docs, q, 6, _me(), [cid])}


# ── Compétences ───────────────────────────────────────────────────────────────
def _skill(sid: str, need: str = "read") -> dict:
    s = skills.get(sid)
    if not s or not knowledge.can(s, _me()):
        raise HTTPException(404, "Compétence introuvable.")
    if need == "edit" and not knowledge.can(s, _me(), "edit"):
        raise HTTPException(403, "Cette compétence est partagée avec toi en lecture seule : duplique-la pour la modifier.")
    return s


@router.get("/api/skills")
def skills_list():
    me = _me()
    return {"skills": [skills.public(s, me) for s in skills.visible(me)], "tools": skills.TOOLS, "criteria": skills.CRITERIA}


@router.post("/api/skills")
async def skill_create(req: Request):
    if not auth.can(_me(), "savoirs.write"):
        raise HTTPException(403, "Les invités ne peuvent pas créer de compétence.")
    return skills.public(_err(skills.create, await req.json(), auth_web.owner_id()), _me())


@router.get("/api/skills/{sid}")
def skill_get(sid: str):
    s = _skill(sid)
    return {**skills.public(s, _me()), "evals": (s.get("evals") or [])[-1:]}


@router.put("/api/skills/{sid}")
async def skill_update(sid: str, req: Request):
    _skill(sid, "edit")
    return skills.public(_err(skills.update, sid, await req.json()), _me())


@router.delete("/api/skills/{sid}")
def skill_delete(sid: str):
    s = _skill(sid, "edit")
    if auth.owner_of(s) != (auth_web.owner_id() or auth.legacy_owner()) and not auth.can(_me(), "savoirs.admin"):
        raise HTTPException(403, "Seul le propriétaire peut supprimer la compétence.")
    _err(skills.delete, sid)
    return {"ok": True}


@router.get("/api/skills/{sid}/learned")
def skill_learned(sid: str):
    from .kits import learn
    _skill(sid)
    return {"items": learn.for_skill(sid, auth_web.owner_id())}


async def _judge(port, prompt: str) -> str:
    import asyncio
    import time
    from . import gouvernance, pilotage
    from .providers import request
    body = {"messages": [{"role": "user", "content": prompt}], "max_tokens": 8, "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False}}
    target = gouvernance.pour(port, "competence")
    url, headers, body = request(target, body)  # moteur local ou modèle distant actif (règle de sortie appliquée)
    t0 = time.monotonic()
    async with httpx.AsyncClient(timeout=120) as c:
        r = await c.post(url, json=body, headers=headers)
        await asyncio.to_thread(pilotage.noter, target, r.json(), (time.monotonic() - t0) * 1000, "competence")
        from .agent import strip_think
        return strip_think(gouvernance.reinjecter(r.json()["choices"][0]["message"]["content"], target))


@router.post("/api/skills/{sid}/evaluate")
async def skill_evaluate(sid: str):
    """Lance les tests de la compétence ; flux d'événements : test (un par question), puis done avec le score."""
    from . import agent, config
    srv = _srv()
    s = _skill(sid)
    if not s.get("tests"):
        raise HTTPException(400, "Ajoute d'abord des tests (questions et critères de réussite).")
    if srv.RT.info["status"] != "ready":
        raise HTTPException(503, "Le modèle n'est pas prêt.")
    owner = auth_web.owner_id()
    st = config.load()

    async def ask(q: str):
        conv = {"id": "evaluation", "messages": [{"role": "user", "content": q, "attachments": []}], "owner": owner}
        text, sources = "", []
        settings = {"skill": s, "unattended": True, "thinking": False, "maxTokens": 2048, "noConnectedTools": True, "temperature": 0.2}
        async for ev in agent.run(conv, st, srv.RT.ctx(), settings):
            t = ev["type"]
            if t == "delta":
                text += ev["text"]
            elif t == "replace":
                text = ev["text"]
            elif t == "round" and text and not text.endswith("\n\n"):
                text += "\n\n"
            elif t in ("sources", "done"):
                sources = ev.get("sources") or sources
            elif t == "error":
                raise RuntimeError(ev["error"])
        return text, sources

    async def gen():
        q: asyncio.Queue = asyncio.Queue()

        async def progress(i, r):
            await q.put({"type": "test", "index": i, "total": len(s["tests"]), "ok": r["ok"], "question": r["question"]})

        async def run():
            srv.ACTIVE["n"] += 1
            busy = auth_web.busy_enter()
            try:
                res = await skills.evaluate(s, ask, lambda p: _judge(srv.RT.ctx(), p), progress)
                await asyncio.to_thread(skills.record_eval, sid, res)
                await q.put({"type": "done", "result": res})
            except Exception as e:  # noqa: BLE001
                await q.put({"type": "error", "error": str(e)})
            finally:
                auth_web.busy_exit(busy)
                srv.ACTIVE["n"] -= 1; srv.ACTIVE["last"] = time.time()
        task = asyncio.create_task(run())
        while True:
            ev = await q.get()
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode()
            if ev["type"] in ("done", "error"):
                break
        await task
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


# ── Kits installables (.seydamkit) ────────────────────────────────────────────
def _kit_admin(me: dict) -> bool:
    """Un kit peut toucher aux outils connectés, aux capacités et aux paquets communs : il faut alors les trois droits."""
    return all(auth.can(me, p) for p in ("outils.admin", "reglages.admin", "savoirs.admin"))


@router.get("/api/kit-packages")
def kit_list():
    me = _me()
    items = [i for i in kitpkg.installed() if _kit_admin(me) or auth.owner_of(i) == (auth_web.owner_id() or auth.legacy_owner())]
    return {"installed": items, "key": kitpkg.pretty_fp(kitpkg.own_fingerprint()), "format": kitpkg.FORMAT_VERSION, "ext": kitpkg.EXT}


@router.post("/api/kit-packages/preview")
async def kit_preview(file: UploadFile):
    if not auth.can(_me(), "savoirs.write"):
        raise HTTPException(403, "Les invités ne peuvent pas installer de kit.")
    data = await file.read()
    if len(data) > kitpkg.MAX_TOTAL:
        raise HTTPException(413, "Kit trop volumineux.")
    return await asyncio.to_thread(_err, kitpkg.preview, data, _me())


@router.post("/api/kit-packages/install")
async def kit_install(req: Request):
    me = _me()
    if not auth.can(me, "savoirs.write"):
        raise HTTPException(403, "Les invités ne peuvent pas installer de kit.")
    b = await req.json()
    consent = b.get("consent") or {}
    rec = await asyncio.to_thread(_err, kitpkg.install, str(b.get("token") or ""), consent, me, auth_web.owner_id(),
                                  _kit_admin(me), auth.host_access(me))
    jobs = [start_download(z, auth_web.owner_id(), rec["id"], z.get("id") or z.get("name")) for z in rec["items"]["zimPending"]]
    if b.get("trust") and rec.get("keyFingerprint") and _kit_admin(me):
        kitpkg.trust(rec["keyFingerprint"])
    if rec["items"]["mcp"]:
        from . import auth as a
        a.audit("kit_mcp", me["id"], None, kit=rec["id"], sources=[x["name"] for x in rec["items"]["mcp"]])
    return {**rec, "jobs": jobs}


@router.delete("/api/kit-packages/{kid}")
def kit_uninstall(kid: str, deleteZim: bool = False):
    me = _me()
    rec = next((i for i in kitpkg.installed() if i["id"] == kid), None)
    if not rec:
        raise HTTPException(404, "Kit non installé.")
    if not _kit_admin(me) and auth.owner_of(rec) != (auth_web.owner_id() or auth.legacy_owner()):
        raise HTTPException(403, "Seul celui qui a installé ce kit (ou un administrateur) peut le désinstaller.")
    if (rec["items"]["mcp"] or rec["items"].get("capabilitiesBefore") is not None or deleteZim) and not _kit_admin(me):
        raise HTTPException(403, "Ce kit a modifié des réglages de la machine : un administrateur doit le désinstaller.")
    _err(kitpkg.uninstall, kid, deleteZim)
    return {"ok": True}


@router.post("/api/kit-packages/export")
async def kit_export(req: Request):
    me = _me()
    b = await req.json()
    if b.get("mcp") and not auth.can(me, "outils.admin"):
        raise HTTPException(403, "Seul un administrateur peut exporter des outils connectés.")
    name, data = await asyncio.to_thread(_err, kitpkg.export, b, b.get("skills") or [], b.get("collections") or [], b.get("zim") or [],
                                         bool(b.get("capabilities")), b.get("mcp") or [], me, b.get("sign", True), b.get("apps") or None)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})
