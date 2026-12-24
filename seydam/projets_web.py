"""Routes de l'espace Projets (/api/projets). L'accès au dossier est vérifié à chaque appel (auth_web.check_project)."""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException

from . import auth_web, projets, studio, workspace

router = APIRouter()


def _racine(b: dict):
    try:
        root = workspace.validate_root(str(b.get("path") or ""))
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    if not studio.load(root):
        raise HTTPException(404, "Ce dossier n'est pas un projet du Studio.")
    auth_web.check_project(root, write=False)
    return root


def _liste():
    return {"projets": projets.liste(auth_web.owner_id(), auth_web.current())}


@router.get("/api/projets")
def lister():
    return _liste()


@router.post("/api/projets/importer")
def importer(b: dict):
    """Projets que ce navigateur connaissait avant la liste commune : seuls ceux auxquels la personne a droit sont repris."""
    connus = {projets._cle(x["path"]) for x in _liste()["projets"]}
    for i, p in enumerate([x for x in b.get("paths") or [] if isinstance(x, str)][:20]):
        if projets._cle(p) in connus:
            continue
        try:
            projets.noter(auth_web.owner_id(), _racine({"path": p}), ouvert=time.time() - i - 1)
        except HTTPException:
            continue
    return _liste()


@router.post("/api/projets/regler")
def regler(b: dict):
    if b.get("oublier"):
        projets.oublier(auth_web.owner_id(), str(b.get("path") or ""))
    else:
        projets.noter(auth_web.owner_id(), _racine(b), **{k: b[k] for k in ("epingle", "archive") if isinstance(b.get(k), bool)})
    return _liste()


@router.post("/api/projets/docs")
def documentation(b: dict):
    return {"docs": projets.docs(_racine(b))}


@router.post("/api/projets/entretien")
def controler(b: dict):
    """failles : interroge en plus la base publique des failles (noms et versions des dépendances, rien d'autre)."""
    root = _racine(b)
    if not b.get("failles"):
        return projets.entretien(root)
    import httpx
    with httpx.Client(timeout=20, follow_redirects=False) as c:
        return projets.entretien(root, c)
