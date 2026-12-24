"""Routes des progrès (/api/progres) : chercher, essayer à part, appliquer ou refuser, revenir en arrière, et la veille."""
from __future__ import annotations

import asyncio
import time

import httpx
from fastapi import APIRouter, HTTPException, Request

from . import auth_web, errors, gouvernance, images_web, knowledge, progres, skills
from .util import warn

router = APIRouter()
_ESSAIS: dict[str, dict] = {}     # essais en cours : id → {fait, total, erreur}
_TACHES: set[asyncio.Task] = set()
_CHERCHE: set[str | None] = set()


def _refus(e: Exception):
    raise HTTPException(400, str(e)) from e


def _modele(uid):
    m = images_web._modele()
    if not m:
        raise HTTPException(400, "Aucun modèle n'est prêt : choisis-en un, puis réessaie.")
    s = images_web._srv()
    return m, gouvernance.attacher(s.RT.ctx_for(m["id"]) or s.RT.ctx(), None, uid, "competence")


async def insister(appel, attentes=(4, 10, 20)):
    """Refait un appel quand le modèle distant est saturé un instant. Un quota dépassé ou une autre panne s'arrête tout de suite."""
    for a in (*attentes, None):
        try:
            return await appel()
        except progres.ProgresError as e:
            if a is None or errors.classify(str(e))[0] != "provider.busy":
                raise
        await asyncio.sleep(a)


async def _appel(rt: dict, messages: list[dict], n: int) -> str:
    """Un appel sans outil au modèle en cours ; une limite ou une panne du fournisseur est dite clairement."""
    from . import providers
    from .agent import strip_think
    corps = {"messages": messages, "max_tokens": n, "temperature": 0.1, "chat_template_kwargs": {"enable_thinking": False}}
    try:
        async with httpx.AsyncClient(timeout=180) as c:
            for _ in providers.EFFORTS:
                url, entetes, envoi = providers.request(rt, corps, reflexion=False)
                r = await c.post(url, json=envoi, headers=entetes)
                if not providers.effort_refuse(rt, envoi, r.status_code):
                    break
        if r.status_code != 200 and rt.get("remote"):
            raise progres.ProgresError(providers.error_text({"name": rt.get("providerName") or rt["remote"]}, r.status_code, r.text[:600]))
        return strip_think(gouvernance.reinjecter(r.json()["choices"][0]["message"]["content"] or "", rt))
    except providers.ProviderError as e:
        raise progres.ProgresError(str(e)) from e
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError, AttributeError) as e:
        warn(f"Progrès : {type(e).__name__}")
        raise progres.ProgresError("Le modèle n'a pas répondu : réessaie dans un instant.") from e


@router.get("/api/progres")
def etat():
    uid = auth_web.owner_id()
    avis = progres.learn.avis(uid)
    return {"propositions": [{**p, "nbQuestions": len(progres.questions(p, uid)) if p["etat"] == "proposee" else 0,
                              "enCours": {**_ESSAIS[p["id"]], "code": errors.classify(_ESSAIS[p["id"]]["erreur"] or "")[0]} if p["id"] in _ESSAIS else None} for p in progres.liste(uid)],
            "corrections": sum(1 for x in avis if x["correction"]), "aEtudier": len(progres.a_etudier(uid)),
            "aExpliquer": sum(1 for x in avis if x["rating"] == "down" and not x["correction"]), "cherche": uid in _CHERCHE,
            "modele": (m := images_web._modele()) and {"nom": m.get("name"), "distant": bool(m.get("remote"))},
            "peutAppliquer": auth_web.can("savoirs.write"), "veille": progres.veille() if auth_web.can("reglages.admin") else None}


@router.post("/api/progres/chercher")
async def chercher():
    uid, me = auth_web.owner_id(), auth_web.current()
    if uid in _CHERCHE:
        raise HTTPException(409, "Une recherche est déjà en cours.")
    cas = await asyncio.to_thread(progres.a_etudier, uid)
    if not cas:
        raise HTTPException(400, "Aucune nouvelle correction à étudier : corrige une réponse, puis reviens.")
    _, rt = _modele(uid)
    comps = [s for s in skills.visible(me) if knowledge.can(s, me, "edit")]
    _CHERCHE.add(uid)
    try:
        props = progres.comprendre(await insister(lambda: _appel(rt, [{"role": "system", "content": progres.CONSIGNE}, {"role": "user", "content": progres.message(cas, comps)}], 4000)), cas, comps)
        await asyncio.to_thread(progres.ajouter, uid, props)
    except progres.ProgresError as e:
        _refus(e)
    finally:
        _CHERCHE.discard(uid)
    return {"trouvees": len(props), **etat()}


@router.post("/api/progres/veille")
async def veille_reglage(req: Request):
    return progres.regler_veille(bool((await req.json()).get("active")))


@router.post("/api/progres/veille/lancer")
async def veille_lancer():
    from . import scheduler
    await scheduler.SCHED.run_system("progres-veille")
    return progres.veille()


@router.post("/api/progres/{pid}/essayer")
async def essayer(pid: str):
    from . import agent, config
    uid = auth_web.owner_id()
    try:
        p = await asyncio.to_thread(progres.trouver, uid, pid)
        progres.competence_essai(p)
    except (progres.ProgresError, skills.SkillError) as e:
        _refus(e)
    if p["etat"] != "proposee" or (pid in _ESSAIS and not _ESSAIS[pid]["erreur"]):
        raise HTTPException(409, "Un essai est déjà en cours." if pid in _ESSAIS else "Cette proposition a déjà reçu une réponse.")
    _, rt = _modele(uid)
    qs, st = await asyncio.to_thread(progres.questions, p, uid), progres.etat_isole(config.load())
    suivi = _ESSAIS[pid] = {"fait": 0, "total": len(qs), "erreur": None}

    async def repondre(q, s):
        conv, texte = {"id": "evaluation", "messages": [{"role": "user", "content": q, "attachments": []}], "owner": uid}, ""
        async for ev in agent.run(conv, st, rt, {"skill": s, "unattended": True, "thinking": False, "maxTokens": 2048, "noConnectedTools": True, "temperature": 0.2}):
            if ev["type"] == "delta":
                texte += ev["text"]
            elif ev["type"] == "replace":
                texte = ev["text"]
            elif ev["type"] == "error":
                raise progres.ProgresError(ev["error"])
        return agent.strip_think(texte)

    async def juger(m):
        return await insister(lambda: _appel(rt, [{"role": "user", "content": m}], 16))

    async def tout():
        busy, s = auth_web.busy_enter(), images_web._srv()
        s.ACTIVE["n"] += 1
        try:
            r = await progres.essayer(p, qs, lambda q, s: insister(lambda: repondre(q, s)), juger, lambda fait, total: suivi.update(fait=fait, total=total), 3 if rt.get("remote") else 1)
            await asyncio.to_thread(progres.changer, uid, pid, essai=r)
            _ESSAIS.pop(pid, None)
        except (progres.ProgresError, skills.SkillError) as e:
            suivi["erreur"] = str(e)
        except Exception as e:  # noqa: BLE001 - un essai raté ne doit rien casser d'autre
            warn(f"Essai d'un progrès : {type(e).__name__}")
            suivi["erreur"] = "Le modèle n'a pas répondu pendant l'essai : réessaie dans un instant."
        finally:
            auth_web.busy_exit(busy)
            s.ACTIVE["n"] -= 1
            s.ACTIVE["last"] = time.time()
    t = asyncio.create_task(tout())
    _TACHES.add(t)
    t.add_done_callback(_TACHES.discard)
    return {"ok": True}


@router.post("/api/progres/{pid}/{geste}")
def decider(pid: str, geste: str):
    uid = auth_web.owner_id()
    if geste not in ("appliquer", "annuler", "refuser"):
        raise HTTPException(404)
    if pid in _ESSAIS and not _ESSAIS[pid]["erreur"]:
        raise HTTPException(409, "Un essai est déjà en cours.")
    p = _trouver(uid, pid)
    if geste != "refuser":
        if not auth_web.can("savoirs.write"):
            raise HTTPException(403, auth_web.denial("savoirs.write"))
        s = p["competence"] and skills.get(p["competence"])
        if s and not knowledge.can(s, auth_web.current(), "edit"):
            raise HTTPException(403, auth_web.denial("savoirs.write"))
    try:
        if geste == "refuser":
            if p["etat"] != "proposee":
                raise progres.ProgresError("Cette proposition a déjà reçu une réponse.")
            progres.changer(uid, pid, etat="refusee")
            _ESSAIS.pop(pid, None)
        else:
            (progres.appliquer if geste == "appliquer" else progres.annuler)(uid, pid)
    except (progres.ProgresError, skills.SkillError) as e:
        _refus(e)
    return etat()


def _trouver(uid, pid):
    try:
        return progres.trouver(uid, pid)
    except progres.ProgresError as e:
        raise HTTPException(404, str(e)) from e
