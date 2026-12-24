"""Routes de l'Atelier guidé / libre : mode par dossier, commandes « / » (aide, /diff, /annuler), complétion « @fichier »,
commande de test détectée. Les droits sont ceux de l'Atelier : agir sur un dossier exige l'accès hôte."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request

from . import auth_web, modes, store, workspace

router = APIRouter()


def _root(path: str):
    auth_web.require_host()
    try:
        return workspace.validate_root(path or "")
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e


def _conv(cid: str) -> tuple[dict, object]:
    c = store.get(cid or "")
    if not c:
        raise HTTPException(404, "conversation introuvable")
    auth_web.conv_access(c, "edit")
    if not (c.get("workspace") or {}).get("path"):
        raise HTTPException(404, "conversation sans dossier de travail")
    _root(c["workspace"]["path"])
    return c, workspace.racines(c["workspace"])


@router.get("/api/atelier/commands")
def commands():
    return {"commands": modes.COMMANDS, "modes": {"atelier": list(modes.ATELIER_MODES), "studio": list(modes.STUDIO_MODES)}}


@router.post("/api/atelier/mode")
async def atelier_mode(req: Request):
    """{path} → mode mémorisé du dossier ; {path, mode} → le change."""
    b = await req.json()
    root = _root(b.get("path"))
    if b.get("mode") is not None:
        try:
            await asyncio.to_thread(modes.set_mode, str(root), b["mode"])
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    return {"path": str(root), "mode": await asyncio.to_thread(modes.get_mode, str(root)), "tests": await asyncio.to_thread(modes.detect_tests, root)}


@router.post("/api/atelier/files")
async def atelier_files(req: Request):
    b = await req.json()
    root = _root(b.get("path"))
    try:
        autres = workspace.autres_dossiers(root, b.get("autres"))
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    return {"files": await asyncio.to_thread(modes.list_files, root, str(b.get("q") or ""), int(b.get("limit") or 60), autres)}


def _changes(c: dict) -> list[dict]:
    out = []
    for m in c.get("messages", []):
        for ch in m.get("changes") or []:
            out.append(ch)
    return out


@router.post("/api/atelier/diff")
async def atelier_diff(req: Request):
    """Toutes les modifications de la conversation (les annulées sont marquées), avec leur diff."""
    b = await req.json()
    c, _ = _conv(b.get("conversationId"))
    ch = _changes(c)
    return {"changes": ch, "active": sum(not x.get("undone") for x in ch)}


@router.post("/api/atelier/undo-last")
async def atelier_undo_last(req: Request):
    """Annule la dernière modification encore en place de la conversation (même mécanisme que le bouton « annuler »)."""
    b = await req.json()
    c, dossiers = _conv(b.get("conversationId"))
    todo = [x for x in _changes(c) if not x.get("undone")]
    if not todo:
        raise HTTPException(404, "Aucune modification à annuler dans cette conversation.")
    last = todo[-1]
    ch = workspace.find_change(c["id"], str(last.get("id")))
    if not ch:
        raise HTTPException(404, "modification introuvable")
    try:
        msg = await asyncio.to_thread(workspace.undo_change, dossiers, ch)
    except (workspace.WorkspaceError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    for m in c["messages"]:
        for x in m.get("changes") or []:
            if x.get("id") == ch["id"]:
                x["undone"] = True
    store.save(c)
    return {"ok": True, "message": msg, "change": {k: last.get(k) for k in ("id", "kind", "path")}, "left": len(todo) - 1}
