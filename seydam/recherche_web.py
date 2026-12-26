"""Réglages de la recherche web (/api/recherche/), réservés à l'administrateur. La clé d'un moteur entre, elle ne ressort jamais."""
from __future__ import annotations

import asyncio

import httpx
from fastapi import APIRouter, HTTPException, Request

from . import actualites, config, sources, webmemoire
from .kits import websearch

router = APIRouter()
MOTEURS = ("public", "searxng", *websearch.A_CLE)


def _vue() -> dict:
    from . import fonctions, navigateur
    st = config.load()
    w = st.get("web") or {}
    return {"moteur": w.get("moteur") or ("searxng" if w.get("searxng") else "public"), "searxng": w.get("searxng") or "", "cles": [m for m in websearch.A_CLE if webmemoire.cle(m)],
            "navigateur": w.get("navigateur") is not False, "navigateurPossible": navigateur.disponible() and fonctions.active("navigateur", st), "repos": websearch._au_repos("duckduckgo"),
            "directes": [{"id": k, "nom": sources.NOMS[k], "sujet": s[1]} for k, s in sources.SOURCES.items()], "ajoutees": sources.propres(w.get("sources"))}


@router.get("/api/recherche/reglages")
async def reglages():
    return await asyncio.to_thread(_vue)


@router.put("/api/recherche/reglages")
async def regler(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "demande invalide")
    st = config.load()
    w = dict(st.get("web") or {})
    if "searxng" in b:
        a = str(b["searxng"] or "").strip().rstrip("/")
        if a and not a.startswith(("http://", "https://")):
            raise HTTPException(400, "L'adresse doit commencer par http:// ou https://.")
        w["searxng"] = a or None
    if "cle" in b:
        c = str(b["cle"] or "").strip()
        if len(c) > 200 or any(x.isspace() or ord(x) > 126 for x in c):
            raise HTTPException(400, "Cette clé n'a pas la forme attendue.")
        pour = b.get("pour") or b.get("moteur")
        if pour not in websearch.A_CLE:
            raise HTTPException(400, "Moteur inconnu.")
        await asyncio.to_thread(webmemoire.garder_cle, pour, c or None)
    if "moteur" in b:
        if b["moteur"] not in MOTEURS:
            raise HTTPException(400, "Moteur inconnu.")
        if b["moteur"] == "searxng" and not w.get("searxng"):
            raise HTTPException(400, "Donne d'abord l'adresse de ton moteur SearXNG.")
        if b["moteur"] in websearch.A_CLE and not webmemoire.cle(b["moteur"]):
            raise HTTPException(400, "Donne d'abord ta clé pour ce moteur.")
        w["moteur"] = b["moteur"]
    if w.get("moteur") == "searxng" and not w.get("searxng") or w.get("moteur") in websearch.A_CLE and not webmemoire.cle(w["moteur"]):
        w["moteur"] = "public"
    if "navigateur" in b:
        w["navigateur"] = bool(b["navigateur"])
    if "ajoutees" in b:
        voulu = b["ajoutees"] if isinstance(b["ajoutees"], list) else []
        gardees = sources.propres(voulu)
        if len(gardees) != len(voulu):
            raise HTTPException(400, "Une source demande un nom nouveau et une adresse http(s) contenant {q} à la place des mots cherchés.")
        w["sources"] = [{k: x[k] for k in ("nom", "sujet", "adresse")} for x in gardees]
    st = config.load()
    st["web"] = w
    config.save(st)
    return await asyncio.to_thread(_vue)


@router.post("/api/recherche/essai")
async def essai(req: Request):
    """Une vraie recherche, lancée par la personne : dit ce que répond le moteur choisi."""
    b = await req.json()
    q = str((b if isinstance(b, dict) else {}).get("q") or "").strip()[:200]
    if not q:
        raise HTTPException(400, "Écris ce que tu veux chercher.")
    source = str(b.get("source") or "") or None
    try:
        r = await asyncio.wait_for(websearch.web_search(q, web=config.load().get("web"), source=source), 45)
    except (httpx.HTTPError, asyncio.TimeoutError) as e:
        raise HTTPException(504, "La recherche n'a pas abouti.") from e
    return {"resultats": [{k: x.get(k) for k in ("title", "url", "date", "engine")} | {"extrait": (x.get("excerpt") or x.get("snippet") or "")[:300]} for x in r], "notes": [n.vue() for n in r.notes]}


@router.delete("/api/recherche/memoire")
async def oublier():
    await asyncio.to_thread(webmemoire.vider)
    await asyncio.to_thread(actualites.oublier)
    return {"ok": True}
