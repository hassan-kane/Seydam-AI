"""Routes des documents ouverts à côté de la conversation (voir documents.py). Droits : ceux de la conversation."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import Response

from . import auth_web, charte, documents, opendocument, rendu, store

router = APIRouter()
MIME = {".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".md": "text/markdown; charset=utf-8",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".csv": "text/csv; charset=utf-8", ".pdf": "application/pdf", **opendocument.MIME}


def _conv(cid: str, need: str = "read") -> str:
    return auth_web.conv_access(store.get(cid), need)["id"]


async def _faire(fn, *a, **k):
    try:
        return await asyncio.to_thread(fn, *a, **k)
    except documents.Perime as e:
        raise HTTPException(409, str(e)) from e
    except rendu.RenduError as e:
        raise HTTPException(503, str(e)) from e
    except documents.DocumentError as e:
        raise HTTPException(404 if "introuvable" in str(e) else 422, str(e)) from e


async def _corps(req: Request) -> dict:
    try:
        b = await req.json()
    except ValueError as e:
        raise HTTPException(400, "JSON invalide") from e
    return b if isinstance(b, dict) else {}


def _resume(f: dict) -> dict:
    return {k: f[k] for k in ("id", "name", "ext", "rev", "cur", "ts", "source")}


# ── Charte graphique (Réglages → Charte graphique) : lue par tous, changée avec reglages.admin (auth_web.RULES) ──
@router.get("/api/charte")
async def charte_lire():
    return {"charte": await _faire(charte.lire)}


@router.put("/api/charte")
async def charte_regler(req: Request):
    return {"charte": await _faire(charte.regler, await _corps(req))}


@router.post("/api/charte/import")
async def charte_importer(file: UploadFile):
    data = await file.read(charte.MAX + 1)
    return {"charte": await _faire(charte.importer, file.filename or "", data)}


@router.delete("/api/charte/{quoi}")
async def charte_retirer(quoi: str):
    return {"charte": await _faire(charte.retirer, quoi)}


@router.get("/api/charte/logo.png")
async def charte_logo():
    d = await _faire(charte.octets_logo)
    if not d:
        raise HTTPException(404, "Document introuvable.")
    return Response(d, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/api/documents/{cid}")
async def lister(cid: str):
    return [_resume(f) for f in await _faire(documents.liste, _conv(cid))]


def _fichiers(c: dict) -> dict:
    """Fichiers joints ou produits dans cette conversation : les seuls qu'elle permet d'ouvrir."""
    return {a["id"]: a for m in c["messages"] for a in (m.get("attachments") or []) + (m.get("outputs") or []) if a.get("id")}


@router.post("/api/documents/{cid}/open")
async def ouvrir(cid: str, req: Request):
    """Ouvre un fichier de la conversation (file = identifiant de l'envoi)."""
    from . import agent
    _conv(cid, "edit")
    a = _fichiers(store.get(cid)).get(str((await _corps(req)).get("file") or ""))
    p = agent._attachment_path(a) if a else None
    if not p or not p.exists():
        raise HTTPException(404, "Document introuvable.")
    f = await _faire(lambda: documents.depuis_envoi(cid, a["id"], a["name"], p.read_bytes()))
    return await _faire(documents.public, f)


@router.post("/api/documents/{cid}/new")
async def nouveau(cid: str, req: Request):
    b = await _corps(req)
    _conv(cid, "edit")
    ext = b["ext"] if b.get("ext") in documents.EXTS else ".docx"
    if ext == ".pptx":
        from . import presentations_modele
        data = await _faire(presentations_modele.nouveau, [], str(b.get("name") or ""), charte.active())
    elif ext == ".xlsx":
        from . import tableur
        data = await _faire(tableur.Xlsx.nouveau)
    elif ext == ".pdf":
        from . import pdf
        data = await _faire(pdf.Pdf.nouveau)
    elif ext == ".docx" and charte.active():
        data = await _faire(charte.word, [{"type": "paragraph", "text": ""}], "", charte.active())
    else:
        data = await _faire(documents.FORMATS[ext].nouveau, [{"type": "paragraph", "text": ""}] if ext == ".docx" else [])
    return await _faire(lambda: documents.public(documents.creer(cid, documents.nom_sur(b.get("name") or "document", ext), data, par="toi")))


@router.get("/api/documents/{cid}/{did}")
async def lire(cid: str, did: str, n: int | None = None, compare: bool = False):
    _conv(cid)

    def faire():
        f = documents.fiche(cid, did)
        out = documents.public(f, n)
        if compare:
            if f["ext"] == ".xlsx":
                out["changes"] = documents.changements(f, n)
            else:
                out["blocs"] = documents.comparer(f, n)
        return out
    return await _faire(faire)


@router.post("/api/documents/{cid}/{did}/ops")
async def modifier(cid: str, did: str, req: Request):
    b = await _corps(req)
    _conv(cid, "edit")
    f, _ = await _faire(documents.modifier, cid, did, b.get("ops"), "toi", b.get("rev"))
    return await _faire(documents.public, f)


@router.post("/api/documents/{cid}/{did}/restore")
async def restaurer(cid: str, did: str, req: Request):
    b = await _corps(req)
    _conv(cid, "edit")
    if not isinstance(b.get("n"), int):
        raise HTTPException(400, "JSON invalide")
    return await _faire(lambda: documents.public(documents.restaurer(cid, did, b["n"])))


@router.post("/api/documents/{cid}/{did}/rename")
async def renommer(cid: str, did: str, req: Request):
    b = await _corps(req)
    _conv(cid, "edit")
    return _resume(await _faire(documents.renommer, cid, did, str(b.get("name") or "")))


@router.get("/api/documents/{cid}/{did}/view")
async def vue(cid: str, did: str, n: int | None = None):
    """Copie à afficher : le document tel quel, avec des repères vers ses blocs."""
    _conv(cid)

    def faire():
        f = documents.fiche(cid, did)
        if f["ext"] not in (".docx", ".pptx"):
            raise documents.DocumentError("Document introuvable.")
        data = documents.octets(f, n)
        return f["ext"], data if f["ext"] == ".pptx" else documents.Word(data).affichage()
    ext, data = await _faire(faire)
    return Response(data, media_type=MIME[ext], headers={"Cache-Control": "no-store"})


@router.get("/api/documents/{cid}/{did}/pdf")
async def en_pdf(cid: str, did: str, n: int | None = None, dl: bool = False):
    _conv(cid)
    f = await _faire(documents.fiche, cid, did)
    data = await _faire(documents.pdf, f, n)
    nom = quote(f["name"].rsplit(".", 1)[0] + ".pdf")
    return Response(data, media_type="application/pdf", headers={"Cache-Control": "no-store", "Content-Disposition": f"{'attachment' if dl else 'inline'}; filename*=UTF-8''{nom}"})


@router.get("/api/documents/{cid}/{did}/file")
async def telecharger(cid: str, did: str, vers: str = "", n: int | None = None, feuille: str = "", pages: str = ""):
    """Télécharge le document, dans son format ou dans l'autre."""
    _conv(cid)

    def faire():
        f = documents.fiche(cid, did)
        if vers == ".csv" and f["ext"] == ".xlsx":
            from . import tableur
            return documents.nom_sur(f["name"], ".csv"), ".csv", tableur.csv(tableur.Xlsx(documents.octets(f, n)), feuille)
        if pages and f["ext"] == ".pdf":
            from . import pdf
            return documents.nom_sur(f["name"].rsplit(".", 1)[0] + "-pages", ".pdf"), ".pdf", pdf.extraire(documents.octets(f, n), pages)
        ext = vers if vers in documents.EXTS or vers in opendocument.VERS else f["ext"]
        return documents.nom_sur(f["name"], ext), ext, documents.convertir(f["ext"], documents.octets(f, n), ext)
    nom, ext, data = await _faire(faire)
    ascii_ = re.sub(r"[^A-Za-z0-9._ -]", "_", nom)
    return Response(data, media_type=MIME[ext], headers={"Content-Disposition": f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nom)}"})
