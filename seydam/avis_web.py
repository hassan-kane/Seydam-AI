"""Notifications (cloche) et veille.

La cloche ne tient pas son propre journal : elle rassemble ce que Seydam garde déjà (résultats des tâches programmées, modèles
découverts, failles des composants, alertes de Sentinelle). Seuls les identifiants déjà vus sont enregistrés, par personne ;
l'interface y ajoute les nouveautés de Seydam et traduit les textes."""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request

from . import auth_web, fichiers, fonctions, progres
from .config import P

router = APIRouter()
_LOCK = threading.RLock()
JOUR = 86400
MAX_VUS, MAX_AVIS = 600, 40


def _fichier():
    return P.home / "notifications.json"


def _lire() -> dict:
    try:
        d = json.loads(_fichier().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def vus(uid: str | None) -> list[str]:
    v = _lire().get(uid or "")
    return v if isinstance(v, list) else []


def marquer(uid: str | None, ids: list[str]) -> None:
    with _LOCK:
        d = _lire()
        d[uid or ""] = list(dict.fromkeys([*vus(uid), *ids]))[-MAX_VUS:]
        fichiers.ecrire(_fichier(), json.dumps(d, ensure_ascii=False), sauvegarde=False)


def _date(iso: str | None) -> float:
    try:
        return datetime.fromisoformat((iso or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _taches() -> list[dict]:
    from . import scheduler, server
    return [{"id": f"tache:{t['id']}:{int(h['ts'])}", "genre": "tache", "ts": h["ts"], "nom": t["name"], "etat": h.get("status"),
             "texte": (h.get("excerpt") or h.get("reason") or "")[:200], "conv": h.get("convId")}
            for t in scheduler.load_all() if server._tache_a_moi(t.get("owner")) for h in (t.get("history") or [])[:3] if h.get("ts")]


def _modeles() -> list[dict]:
    from . import modelwatch
    d = modelwatch.load()
    return [{"id": f"modele:{r['repo']}", "genre": "modele", "ts": _date(r.get("created")) or d["lastRun"] or 0, "nom": r["name"], "tps": r.get("tps")}
            for r in d["results"]]


def _failles() -> list[dict]:
    v = progres.veille()
    return [{"id": f"faille:{f['paquet']}:{f['id']}", "genre": "faille", "ts": v["date"] or 0, "nom": f"{f['paquet']} {f['version']}", "corrige": f.get("corrige")}
            for f in v["failles"]]


def _maj() -> list[dict]:
    from . import maj
    d = maj.etat()
    out = [{"id": f"maj:{d['disponible']['version']}", "genre": "maj", "ts": d["vu"] or 0, "nom": d["disponible"]["version"]}] if d["disponible"] else []
    r = d["resultat"]
    if r and not r["ok"]:
        out.append({"id": f"maj:echec:{int(r['date'])}", "genre": "maj", "ts": r["date"], "nom": r["version"], "echec": r["avant"]})
    return out


def _plugins() -> list[dict]:
    from . import plugins
    e = plugins.etat()
    return [{"id": f"plugin:retire:{r['id']}", "genre": "plugin", "ts": e["vu"] or 0, "nom": r["name"], "raison": r["raison"]} for r in e["retires"]]


def _editeur() -> list[dict]:
    from . import editeur
    return [{"id": f"editeur:{c['id']}:{c['etat']}:{bool(c.get('erreur'))}", "genre": "editeur", "ts": (c.get("tests") or c)["date"], "nom": c["titre"],
             "echec": bool(c.get("erreur") or (c.get("tests") or {}).get("neufs"))}
            for c in editeur._lire() if c["etat"] in ("pret", "teste") or c.get("erreur")]


def _sentinelle() -> list[dict]:
    from .sentinelle import centre, surveillance
    if not surveillance.nombre():
        return []
    a = surveillance.alertes(centre.lire_journal()["entrees"])
    t = max(x["t"] for x in a)
    return [{"id": f"sentinelle:{int(t)}", "genre": "sentinelle", "ts": t, "n": len(a)}]


def rassembler() -> list[dict]:
    out = _taches() if fonctions.active("taches") else []
    if auth_web.can("modeles.admin"):
        out += _modeles()
    if auth_web.can("reglages.admin"):
        out += _failles() + _maj() + (_editeur() if fonctions.active("editeur") else [])
    if auth_web.can("savoirs.admin") and fonctions.active("plugins"):
        out += _plugins()
    if auth_web.can("sentinelle.use") and fonctions.active("sentinelle"):
        out += _sentinelle()
    return sorted(out, key=lambda x: -x["ts"])[:MAX_AVIS]


@router.get("/api/notifications")
def notifications():
    deja, vieux = set(vus(auth_web.owner_id())), time.time() - 7 * JOUR
    # un vieux résultat de tâche n'est plus à lire ; une alerte ou un modèle le reste
    return {"avis": [{**a, "vu": a["id"] in deja or (a["genre"] == "tache" and a["ts"] < vieux)} for a in rassembler()],
            "nouveautes": [x[5:] for x in deja if x.startswith("nouv:")]}


@router.post("/api/notifications/vues")
async def notifications_vues(req: Request):
    ids = (await req.json()).get("ids")
    if not isinstance(ids, list) or len(ids) > 100 or not all(isinstance(i, str) and re.fullmatch(r"(tache|modele|faille|sentinelle|maj|nouv):[^\x00-\x1f]{1,200}", i) for i in ids):
        raise HTTPException(400, "Valeur invalide : ids.")
    marquer(auth_web.owner_id(), ids)
    return {"ok": True}


# ── Veille : failles des composants, alertes de sécurité, nouveautés de l'IA (les modèles : /api/hub/watch) ──
@router.get("/api/veille")
def veille():
    return progres.veille()


@router.post("/api/veille")
async def veille_reglage(req: Request):
    return progres.regler_veille(bool((await req.json()).get("active")))


@router.post("/api/veille/lancer")
async def veille_lancer():
    from . import scheduler
    await scheduler.SCHED.run_system("progres-veille")
    return progres.veille()
