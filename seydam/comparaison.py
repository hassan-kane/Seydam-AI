"""Comparer deux modèles sur ses propres questions (page Veille), avant d'en changer.

Les mêmes questions sont posées à chacun, sans mémoire ni outil. Seydam ne juge pas : la personne choisit, sans savoir quel
modèle a répondu. Rien ne part sans son clic, et le modèle qui servait avant est remis en place à la fin, même après une panne.
Pendant ce temps le moteur local est réservé (sauf entre deux modèles distants) : les demandes des autres attendent leur tour,
aucune réponse n'est coupée. Sur un Seydam partagé, recharger le moteur pour comparer revient donc à qui gère les modèles."""
from __future__ import annotations

import asyncio
import json
import time
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import auth, auth_web, errors, fichiers, gouvernance, images_web, progres, progres_web, providers, taches
from .config import P
from .util import warn

router = APIRouter()
MAX_QUESTIONS, MAX_LONGUEUR = 4, 600
_COURS: dict | None = None        # une seule à la fois : il n'y a qu'un moteur
_TACHE: asyncio.Task | None = None


def _fichier():
    return P.home / "comparaisons.json"


def _lire() -> dict:
    try:
        d = fichiers.lire_json(_fichier())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _garder(uid: str | None, r: dict | None) -> None:
    d = _lire()
    d.pop(uid or "", None)
    if r:
        d[uid or ""] = r
    fichiers.ecrire(_fichier(), json.dumps(d, ensure_ascii=False), sauvegarde=False)


def _permis() -> list[dict]:
    s = images_web._srv()
    return s.allowed_models(s.config.load())


async def _repondre(rt: dict, st: dict, uid: str | None, q: str) -> dict:
    from . import agent
    conv, texte, debut = {"id": "evaluation", "messages": [{"role": "user", "content": q, "attachments": []}], "owner": uid}, "", time.time()
    async for ev in agent.run(conv, st, rt, {"unattended": True, "thinking": False, "maxTokens": 2048, "noConnectedTools": True, "temperature": 0.3}):
        if ev["type"] == "delta":
            texte += ev["text"]
        elif ev["type"] == "replace":
            texte = ev["text"]
        elif ev["type"] == "error":
            raise progres.ProgresError(ev["error"])
    texte = agent.strip_think(texte).strip()
    if not texte:
        raise progres.ProgresError("Le modèle n'a pas répondu pendant l'essai : réessaie dans un instant.")
    return {"texte": texte[:12000], "s": round(time.time() - debut, 1)}


async def _tout(uid: str | None, modeles: list[dict], questions: list[str], suivi: dict, reserve: bool) -> None:
    global _COURS
    s = images_web._srv()
    st, rt0, moteur = progres.etat_isole(s.config.load()), s.RT, taches.TACHES.moteur
    local, actif = rt0.loaded_local(), (rt0.info.get("model") or {}).get("id")
    busy, charge = auth_web.busy_enter(), None
    s.ACTIVE["n"] += 1
    try:
        reponses = {}
        for m in sorted(modeles, key=lambda m: m["id"] != local):       # celui déjà chargé d'abord : un chargement de moins
            suivi["etape"] = m["name"]
            if not providers.is_remote(m["id"]):
                charge = asyncio.ensure_future(asyncio.to_thread(rt0.launch, m["id"], False))
                if not await asyncio.shield(charge):
                    raise progres.ProgresError(rt0.last_error or rt0.info.get("error") or "Ce modèle n'a pas pu démarrer.")
            rt = rt0.ctx_for(m["id"])
            if not rt:
                raise progres.ProgresError("Ce modèle n'a pas pu démarrer.")
            rt = gouvernance.attacher(rt, None, uid, "competence")
            reponses[m["id"]] = []
            for q in questions:
                reponses[m["id"]].append(await progres_web.insister(lambda q=q, rt=rt: _repondre(rt, st, uid, q)))
                suivi["fait"] += 1
        a, b = (m["id"] for m in modeles)
        await asyncio.to_thread(_garder, uid, {"id": suivi["id"], "date": time.time(), "a": modeles[0], "b": modeles[1],
                                               "lignes": [{"question": q, "a": reponses[a][i], "b": reponses[b][i]} for i, q in enumerate(questions)]})
        suivi["fini"] = True
    except asyncio.CancelledError:
        suivi["fini"] = True      # arrêtée par la personne : pas une erreur
    except progres.ProgresError as e:
        suivi["erreur"] = str(e)
    except Exception as e:  # noqa: BLE001 - une comparaison ratée ne doit rien casser d'autre
        warn(f"Comparaison de modèles : {type(e).__name__}")
        suivi["erreur"] = "Le modèle n'a pas répondu pendant l'essai : réessaie dans un instant."
    finally:
        suivi["etape"] = None
        try:
            if charge and not charge.done():      # arrêt pendant un chargement : il finit, puis on remet le modèle d'avant
                await asyncio.wait([charge])
            if reserve:
                await asyncio.to_thread(_remettre, rt0, local, actif)
        finally:
            if reserve:
                moteur.rendre(True)
            auth_web.busy_exit(busy)
            s.ACTIVE["n"] -= 1
            s.ACTIVE["last"] = time.time()
            if _COURS is suivi and suivi.get("fini"):
                _COURS = None


def _remettre(rt0, local: str | None, actif: str | None) -> None:
    if local and rt0.loaded_local() != local:
        rt0.launch(local, False)
    elif not local and rt0.loaded_local():
        rt0.shutdown()      # rien n'occupait la carte graphique avant : elle est rendue
    if actif and ((rt0.info.get("model") or {}).get("id") != actif or rt0.info.get("status") != "ready"):
        rt0.launch(actif, False)


def _en_cours() -> bool:
    return bool(_COURS) and not _COURS["erreur"]


@router.get("/api/comparer")
def etat():
    s, uid = images_web._srv(), auth_web.owner_id()
    c = _COURS if _COURS and _COURS["uid"] == uid else None
    aime = [x["question"].strip() for x in progres.learn.avis(uid) if x["rating"] == "up" and len(x["question"]) <= MAX_LONGUEUR][:2]
    return {"modeles": [{"id": m["id"], "nom": m["name"], "distant": bool(m.get("remote")), "service": m.get("providerName")} for m in _permis()],
            "actuel": s.user_model(s.config.load()), "exemples": aime, "dernier": _lire().get(uid or ""),
            "occupe": _en_cours() and not c, "enCours": c and {k: c[k] for k in ("fait", "total", "etape", "erreur", "arret")} | {"code": errors.classify(c["erreur"] or "")[0]}}


@router.post("/api/comparer")
async def lancer(req: Request):
    global _COURS, _TACHE
    b = await req.json()
    ok = {m["id"]: m for m in _permis()}
    ids, qs = [b.get("a"), b.get("b")], b.get("questions")
    if not all(isinstance(i, str) and i in ok for i in ids) or ids[0] == ids[1]:
        raise HTTPException(400, "Choisis deux modèles différents.")
    qs = [q.strip() for q in qs if isinstance(q, str) and q.strip()] if isinstance(qs, list) else []
    if not 1 <= len(qs) <= MAX_QUESTIONS or any(len(q) > MAX_LONGUEUR for q in qs):
        raise HTTPException(400, "Écris une à quatre questions courtes.")
    s = images_web._srv()
    if any(not ok[i].get("remote") and i != s.RT.loaded_local() for i in ids) and len(auth.active_users()) > 1 and not auth_web.can("modeles.admin"):
        raise HTTPException(403, "Comparer ces modèles demande de recharger le moteur, partagé avec les autres : demande à la personne qui gère les modèles.")
    reserve = any(not ok[i].get("remote") for i in ids)
    if _en_cours() or (reserve and not taches.TACHES.moteur.reserver()):
        raise HTTPException(409, "Seydam est en train de répondre : relance la comparaison juste après.")
    uid = auth_web.owner_id()
    _COURS = {"id": uuid.uuid4().hex[:12], "uid": uid, "fait": 0, "total": 2 * len(qs), "etape": None, "erreur": None, "arret": False}
    modeles = [{"id": i, "name": ok[i]["name"], "distant": bool(ok[i].get("remote"))} for i in ids]
    auth.audit("comparaison_modeles", uid, auth_web.CLIENT.get(), a=ids[0], b=ids[1])
    _TACHE = asyncio.create_task(_tout(uid, modeles, qs, _COURS, reserve))
    return {"ok": True}


@router.delete("/api/comparer")
async def effacer():
    """Arrête la comparaison en cours, ou efface le dernier résultat. Les deux n'appartiennent qu'à la personne qui l'a lancée."""
    global _COURS
    uid = auth_web.owner_id()
    if _COURS and _COURS["uid"] == uid:
        if _TACHE and not _TACHE.done():
            if not _COURS["arret"]:       # une seule fois : la remise en place du modèle ne doit pas être coupée
                _COURS["arret"] = True
                _TACHE.cancel()
        else:
            _COURS = None
    else:
        await asyncio.to_thread(_garder, uid, None)
    return {"ok": True}
