"""Routes des connecteurs personnels (/api/connecteurs). Le retour du service est public : il est protégé par une demande à
usage unique et par une preuve gardée dans le navigateur qui l'a commencée (voir connecteurs.terminer)."""
from __future__ import annotations

import html

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import auth, auth_web, connecteurs, mcp

router = APIRouter()
COOKIE, CHEMIN = "seydam_connecteur", "/api/connecteurs/retour"


def _faire(fn, *a, **k):
    try:
        return fn(*a, **k)
    except (connecteurs.ConnecteurError, mcp.MCPError) as e:
        raise HTTPException(400, str(e)) from e


def _vue():
    return {"connecteurs": connecteurs.vue(auth_web.owner_id())}


@router.get("/api/connecteurs")
def lister():
    return _vue()


@router.get(CHEMIN)
def retour(req: Request, state: str = "", code: str = "", iss: str | None = None):
    code_err = None
    try:
        uid, cid = connecteurs.terminer(state, code, req.cookies.get(COOKIE) or "", iss)
        auth.audit("connecteur_relie", uid, None, service=cid)
        titre, texte = f"{connecteurs.CATALOGUE[cid]['nom']} est relié", "Tu peux fermer cet onglet et revenir à Seydam."
    except connecteurs.ConnecteurError as e:
        titre, texte, code_err = "Connexion non terminée", str(e), 400
    r = HTMLResponse(f"""<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Seydam AI</title>
<style>body{{font:17px/1.5 system-ui,sans-serif;display:grid;place-items:center;min-height:90vh;margin:0;background:#fafaf5;color:#1d1a2b;text-align:center;padding:20px}}h1{{font-size:24px;margin:0 0 6px}}p{{margin:0;color:#5d5a6b}}@media(prefers-color-scheme:dark){{body{{background:#17162a;color:#f3f1ff}}p{{color:#b7b4c9}}}}</style>
<main><h1>{html.escape(titre)}</h1><p>{html.escape(texte)}</p></main></html>""", code_err or 200, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    r.delete_cookie(COOKIE, path=CHEMIN)
    return r


@router.post("/api/connecteurs/{cid}/{geste}")
def agir(cid: str, geste: str, req: Request, b: dict | None = None):
    from fastapi.responses import JSONResponse
    uid, b = auth_web.owner_id(), b or {}
    _faire(connecteurs.fiche, cid)
    if geste == "relier":
        url, preuve = _faire(connecteurs.demarrer, uid, cid, f"{req.url.scheme}://{req.headers.get('host', '')}{CHEMIN}")
        r = JSONResponse({"url": url})
        r.set_cookie(COOKIE, preuve, httponly=True, samesite="lax", secure=req.url.scheme == "https", path=CHEMIN, max_age=connecteurs.DUREE_DEMANDE)
        return r
    if geste == "cle":
        _faire(connecteurs.poser_cle, uid, cid, b.get("cle") if isinstance(b.get("cle"), str) else "")
        auth.audit("connecteur_relie", uid, None, service=cid)
    elif geste == "tester":
        _faire(connecteurs.gerant(uid).refresh, "mcp", connecteurs.PREFIXE + cid)
    elif geste == "regler":
        _faire(connecteurs.regler, uid, cid, b.get("actif"), b.get("accord"), b.get("outil"), b.get("outilActif", True))
        connecteurs.gerant(uid).forget("mcp", connecteurs.PREFIXE + cid, keep_tools=True)
    elif geste == "retirer":
        annule = connecteurs.retirer(uid, cid)
        auth.audit("connecteur_retire", uid, None, service=cid)
        return {**_vue(), "annule": annule}
    else:
        raise HTTPException(404)
    return _vue()
