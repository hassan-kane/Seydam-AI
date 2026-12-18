"""Routes de la gouvernance (Réglages → Gouvernance), du pilotage (Réglages → Pilotage) et du conseiller de modèles
(Modèles → Conseiller). Permissions : gouvernance.admin, audit.read (journal des envois), pilotage.read / pilotage.admin,
modeles.admin (conseiller) ; vérifiées par la garde (auth_web.RULES) et, pour les étiquettes posées par leurs
propriétaires (conversation, collection, projet), par les routes elles-mêmes."""
from __future__ import annotations

import asyncio
import json
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from . import auth, auth_web, conseiller, gouvernance, pilotage, store

router = APIRouter()


def _me() -> dict:
    return auth_web.current()


def _uid() -> str | None:
    return auth_web.owner_id()


def _bad(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


def _label_in(b: dict) -> str | None:
    lab = b.get("label")
    if lab in (None, ""):
        return None
    if lab not in gouvernance.LABELS:
        raise HTTPException(400, "Étiquette inconnue : public, interne, confidentiel ou secret.")
    return lab


def _baisse_permise(old: str | None, new: str | None) -> None:
    """Baisser (ou retirer) une étiquette déjà posée demande gouvernance.admin."""
    if old and (new is None or gouvernance.RANK[new] < gouvernance.RANK[old]) and not auth_web.can("gouvernance.admin"):
        raise HTTPException(403, "Seul un responsable de la gouvernance peut baisser une étiquette.")


# ── Étiquettes visibles par tous ──────────────────────────────────────────────
@router.get("/api/gouvernance/moi")
def gouv_moi(conversationId: str | None = None):
    """Ce que l'interface doit savoir pour le compte : étiquettes, son étiquette par défaut, règles de sortie, et
    l'étiquette effective d'une conversation."""
    cfg = gouvernance.charger()
    me = _me()
    out = {"labels": list(gouvernance.LABELS), "defaut": gouvernance.defaut_utilisateur(_uid(), cfg),
           "regles": {k: v.get("sortie") for k, v in cfg["regles"].items()},
           "masquage": {k: v.get("masquage") for k, v in cfg["regles"].items()}, "admin": auth.can(me, "gouvernance.admin")}
    if conversationId:
        c = auth_web.conv_access(store.get(conversationId), "read")
        out["conversation"] = {"id": c["id"], "label": c.get("label"), "effective": gouvernance.etiquette_conversation(c, cfg)}
    return out


@router.put("/api/conversations/{cid}/label")
async def conv_label(cid: str, req: Request):
    c = auth_web.conv_access(store.get(cid), "edit")
    lab = _label_in(await req.json())
    _baisse_permise(c.get("label"), lab)
    if lab and not gouvernance.peut_poser(_me(), lab, c):
        raise HTTPException(403, "Étiquette plus basse que celle imposée à ton équipe : demande à un responsable de la gouvernance.")
    if lab:
        c["label"] = lab
    else:
        c.pop("label", None)
    store.save(c, touch=False)
    auth.audit("etiquette_posee", _uid(), None, cible="conversation", id=cid, etiquette=lab)
    return {"id": cid, "label": c.get("label"), "effective": gouvernance.etiquette_conversation(c)}


@router.put("/api/gouvernance/collections/{cid}")
async def coll_label(cid: str, req: Request):
    from . import knowledge
    c = knowledge.get_collection(cid)
    if not c:
        raise HTTPException(404, "Collection introuvable.")
    if not (auth_web.can("gouvernance.admin") or (auth_web.can("savoirs.write") and knowledge.can(c, _me(), "edit"))):
        raise HTTPException(403, "Réservé aux administrateurs.")
    lab = _label_in(await req.json())
    cfg = gouvernance.charger()
    _baisse_permise(cfg["collections"].get(cid), lab)
    with gouvernance._LOCK:
        cfg = gouvernance.charger()
        if lab:
            cfg["collections"][cid] = lab
        else:
            cfg["collections"].pop(cid, None)
        gouvernance.enregistrer(cfg)
    auth.audit("etiquette_posee", _uid(), None, cible="collection", id=cid, etiquette=lab)
    return {"id": cid, "label": lab}


@router.put("/api/gouvernance/espaces")
async def espace_label(req: Request):
    from . import workspace
    b = await req.json()
    try:
        root = str(workspace.validate_root(b.get("path") or ""))
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    lvl = auth.project_access(root, _me())
    if not (auth_web.can("gouvernance.admin") or lvl == "owner"):
        raise HTTPException(403, "Réservé aux administrateurs.")
    lab = _label_in(b)
    key = gouvernance._norm_path(root)
    cfg = gouvernance.charger()
    _baisse_permise(cfg["espaces"].get(key), lab)
    with gouvernance._LOCK:
        cfg = gouvernance.charger()
        if lab:
            cfg["espaces"][key] = lab
        else:
            cfg["espaces"].pop(key, None)
        gouvernance.enregistrer(cfg)
    auth.audit("etiquette_posee", _uid(), None, cible="projet", etiquette=lab)
    return {"path": root, "label": lab}


@router.get("/api/gouvernance/espace")
def espace_get(path: str):
    return {"path": path, "label": gouvernance.etiquette_espace(path)}


# ── Politique (gouvernance.admin) ─────────────────────────────────────────────
@router.get("/api/gouvernance")
def gouv_get():
    from . import knowledge
    d = auth.load()
    pub = gouvernance.public()
    pub["equipesListe"] = [{"id": t["id"], "name": t["name"], "parent": t.get("parent")} for t in (d.get("teams") or {}).values()]
    try:
        pub["collectionsListe"] = [{"id": c["id"], "name": c["name"]} for c in knowledge.load()["collections"].values()]
    except Exception:  # noqa: BLE001
        pub["collectionsListe"] = []
    return pub


@router.put("/api/gouvernance")
async def gouv_put(req: Request):
    b = await req.json()
    _bad(gouvernance.modifier, b, _uid())
    return gouv_get()


def _busy(cid: str | None) -> bool:
    from . import taches
    return bool(cid and taches.TACHES.of_conv(cid))


@router.post("/api/gouvernance/retention/purger")
async def gouv_purger(req: Request):
    b = await req.json() if (await req.body()) else {}
    res = await asyncio.to_thread(gouvernance.purger, None, _busy, bool(b.get("simuler")))
    return res


# ── Journal des envois (audit.read) ───────────────────────────────────────────
def _ts(x) -> float | None:
    try:
        return float(x) if x not in (None, "") else None
    except ValueError:
        return None


@router.get("/api/gouvernance/journal")
def gouv_journal(since: str | None = None, until: str | None = None, user: str = "", serveur: str = "", etiquette: str = "",
                 format: str = "json", limit: int = 500):
    rows = gouvernance.lire_journal(_ts(since), _ts(until), user, serveur, etiquette, limit=max(1, min(int(limit), 100000)))
    if format == "csv":
        auth.audit("journal_envois_exporte", _uid(), None, format="csv", lignes=len(rows))
        return PlainTextResponse(gouvernance.exporter_csv(rows), media_type="text/csv; charset=utf-8",
                                 headers={"Content-Disposition": 'attachment; filename="seydam-envois.csv"'})
    if format == "jsonl":
        auth.audit("journal_envois_exporte", _uid(), None, format="jsonl", lignes=len(rows))
        return PlainTextResponse("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), media_type="application/x-ndjson",
                                 headers={"Content-Disposition": 'attachment; filename="seydam-envois.jsonl"'})
    return {"rows": rows, "count": len(rows)}


# ── Pilotage ──────────────────────────────────────────────────────────────────
PERIODES = ("jour", "semaine", "mois", "trimestre", "annee")


@router.get("/api/pilotage/moi")
def pilotage_moi():
    """État des quotas du compte (alerte ou blocage), pour l'interface."""
    return pilotage.verifier(_uid())


@router.get("/api/pilotage")
async def pilotage_get(periode: str = "mois"):
    return await asyncio.to_thread(pilotage.tableau, periode if periode in PERIODES else "mois")


@router.get("/api/pilotage/export")
def pilotage_export(periode: str = "mois"):
    since, until = pilotage.periode(periode if periode in PERIODES else "mois")
    auth.audit("consommation_exportee", _uid(), None, periode=periode)
    return PlainTextResponse(pilotage.exporter_csv(pilotage.lire(since, until)), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="seydam-consommation.csv"'})


@router.get("/api/pilotage/reglages")
def pilotage_reglages():
    from . import config, providers
    d = auth.load()
    st = config.load()
    pub = pilotage.public()
    pub["serveurs"] = [{"id": s["id"], "name": s["name"], "kind": s["kind"], "models": [m["id"] for m in s.get("models") or []]}
                       for s in providers.servers(st)]
    pub["equipesListe"] = [{"id": t["id"], "name": t["name"]} for t in (d.get("teams") or {}).values()]
    pub["comptes"] = [{"id": u["id"], "name": u.get("display") or u["name"]} for u in auth.users(d)]
    return pub


@router.put("/api/pilotage/reglages")
async def pilotage_reglages_put(req: Request):
    _bad(pilotage.modifier, await req.json(), _uid())
    return pilotage_reglages()


# ── Conseiller de modèles (modeles.admin) ─────────────────────────────────────
@router.get("/api/conseiller")
async def conseiller_get():
    from . import config
    return await asyncio.to_thread(conseiller.vue, config.load())


@router.post("/api/conseiller/vu")
def conseiller_vu():
    from . import config, modelwatch
    conseiller.marquer_vu(config.load(), modelwatch.public().get("lastRun"))
    return {"ok": True, "t": time.time()}
