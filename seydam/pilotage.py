"""Pilotage : consommation, coûts et quotas.

Chaque réponse d'un modèle (local ou distant) ajoute une ligne à logs/consommation.jsonl : qui, ses équipes, quel modèle,
quel fournisseur, jetons d'entrée et de sortie, durée, délai avant le premier mot, origine, et pour le moteur local
l'énergie consommée (puissance du GPU mesurée par nvidia-smi quand elle est disponible, sinon estimée d'après le
matériel). Jamais de contenu.

Coûts estimés (au moment de l'affichage, avec les prix actuels) :
- API externes et serveurs de l'entreprise : prix par million de jetons (entrée, sortie) saisis par l'administrateur,
  par serveur ou par modèle (« @serveur/modèle » l'emporte sur « serveur ») ; sans prix : coût inconnu (0) ;
- moteur local : énergie (Wh) × prix du kWh saisi par l'administrateur.

Quotas (par compte, par équipe, ou par défaut pour tous) : jetons par jour et/ou budget par mois (coût estimé), avec
l'action « bloquer » (la requête est refusée avec un message clair) ou « alerter » (la requête passe, une alerte est
montrée et notée une fois par jour dans le journal d'audit).

Configuration : <dossier Seydam>/pilotage.json (voir DEFAULT).
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from .config import P

DEFAULT = {
    "version": 1,
    "prix": {},              # identifiant de serveur ou « @serveur/modèle » → {"entree": €/M jetons, "sortie": €/M jetons}
    "kwh": 0.25,             # prix du kWh
    "devise": "€",
    "puissance": None,       # puissance moyenne imposée pour le moteur local (W) ; None : mesurée ou estimée
    "quotas": {"defaut": None, "utilisateurs": {}, "equipes": {}},
}
ACTIONS = ("bloquer", "alerter")
GROUPES = ("utilisateur", "equipe", "modele", "fournisseur", "sorte", "source", "jour")
_LOCK = threading.RLock()


class QuotaDepasse(Exception):
    """Requête refusée par un quota (message montré à l'utilisateur, reconnu par errors.MESSAGES)."""


# ── Configuration ─────────────────────────────────────────────────────────────
def _file() -> Path:
    return P.home / "pilotage.json"


def journal() -> Path:
    return P.logs / "consommation.jsonl"


def charger() -> dict:
    cfg = copy.deepcopy(DEFAULT)
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k != "quotas"})
            cfg["quotas"].update(data.get("quotas") or {})
    except (OSError, ValueError):
        pass
    return cfg


def enregistrer_cfg(cfg: dict) -> None:
    with _LOCK:
        P.home.mkdir(parents=True, exist_ok=True)
        tmp = _file().with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, _file())


def _pos(x, nom: str, entier: bool = False):
    if x in (None, ""):
        return None
    try:
        v = int(x) if entier else float(x)
    except (TypeError, ValueError):
        raise ValueError(f"Valeur invalide : {nom}.") from None
    if v < 0 or v > 1e12:
        raise ValueError(f"Valeur invalide : {nom}.")
    return v


def _quota(q) -> dict | None:
    if not q:
        return None
    out = {"jetonsJour": _pos(q.get("jetonsJour"), "jetons par jour", True), "budgetMois": _pos(q.get("budgetMois"), "budget par mois"),
           "action": q.get("action") if q.get("action") in ACTIONS else "bloquer"}
    return out if out["jetonsJour"] or out["budgetMois"] else None


def modifier(changes: dict, by: str | None = None) -> dict:
    from . import auth
    with _LOCK:
        cfg = charger()
        if "prix" in changes:
            prix = {}
            for k, v in (changes["prix"] or {}).items():
                e, s = _pos((v or {}).get("entree"), "prix d'entrée"), _pos((v or {}).get("sortie"), "prix de sortie")
                if e is not None or s is not None:
                    prix[str(k)[:200]] = {"entree": e or 0.0, "sortie": s or 0.0}
            cfg["prix"] = prix
        if "kwh" in changes:
            cfg["kwh"] = _pos(changes["kwh"], "prix du kWh") or 0.0
        if "devise" in changes:
            cfg["devise"] = str(changes["devise"] or "€")[:4]
        if "puissance" in changes:
            cfg["puissance"] = _pos(changes["puissance"], "puissance")
        if "quotas" in changes:
            q = changes["quotas"] or {}
            if "defaut" in q:
                cfg["quotas"]["defaut"] = _quota(q["defaut"])
            for k in ("utilisateurs", "equipes"):
                if k in q:
                    cfg["quotas"][k] = {str(i): x for i, x in ((i, _quota(v)) for i, v in (q[k] or {}).items()) if x}
        enregistrer_cfg(cfg)
    auth.audit("pilotage_modifie", by, None, champs=sorted(changes.keys()))
    _CACHE.clear()
    return cfg


# ── Énergie du moteur local ───────────────────────────────────────────────────
_POWER = {"t": 0.0, "w": None}


def _nvidia_watts() -> float | None:
    from .util import run
    ok, out, _ = run(["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"], timeout=5)
    if not ok:
        return None
    vals = []
    for line in out.strip().splitlines():
        try:
            vals.append(float(line.strip()))
        except ValueError:
            continue
    return round(sum(vals), 1) if vals else None


def estimer_watts(hw: dict | None) -> float:
    """Puissance moyenne pendant une génération, d'après le matériel détecté (quand rien n'est mesurable)."""
    hw = hw or {}
    gpu = next((g for g in hw.get("gpus") or [] if not g.get("integrated")), None)
    if gpu and gpu.get("vendor") == "apple":
        return 30.0 if (gpu.get("vram") or 0) < 40 * 1024 ** 3 else 60.0
    if gpu:
        vram_gb = (gpu.get("vram") or 0) / 1024 ** 3
        return float(round(min(450, max(75, 50 + 12 * vram_gb)) * 0.75))
    cores = ((hw.get("cpu") or {}).get("physicalCores")) or 4
    return float(min(150, max(25, cores * 6)))


def puissance(state: dict | None = None, cfg: dict | None = None) -> tuple[float, str]:
    """(watts, origine) : « réglée » (administrateur), « mesurée » (nvidia-smi, gardée 15 s) ou « estimée »."""
    cfg = cfg or charger()
    if cfg.get("puissance"):
        return float(cfg["puissance"]), "réglée"
    now = time.time()
    if now - _POWER["t"] > 15:
        _POWER.update(t=now, w=_nvidia_watts())
    if _POWER["w"]:
        return _POWER["w"], "mesurée"
    if state is None:
        from . import config
        state = config.load()
    return estimer_watts(state.get("hardware")), "estimée"


# ── Enregistrement ────────────────────────────────────────────────────────────
_WLOCK = threading.Lock()


def _equipes(uid: str | None) -> list[str]:
    if not uid:
        return []
    try:
        from . import auth, iam
        return iam.user_teams(auth.load(), uid)
    except Exception:  # noqa: BLE001
        return []


def enregistrer(uid: str | None, modele: str | None, fournisseur: str, sorte: str, entree: int, sortie: int, ms: float,
                ttft_ms: float | None = None, source: str = "discussion", gen_ms: float | None = None, state: dict | None = None) -> dict:
    """Ajoute une réponse au journal de consommation (aucun contenu). sorte : local, serveur ou externe."""
    rec = {"t": int(time.time() * 1000) / 1000,  # tronqué, jamais arrondi vers le futur : sinon un enregistrement fait au même tic d'horloge que « maintenant » sortirait de la période (Windows)
           "uid": uid, "equipes": _equipes(uid), "modele": modele, "fournisseur": fournisseur or "local",
           "sorte": sorte if sorte in ("local", "serveur", "externe") else "local", "entree": int(max(0, entree or 0)),
           "sortie": int(max(0, sortie or 0)), "ms": int(max(0, ms or 0)), "ttft": int(ttft_ms) if ttft_ms else None, "source": source}
    if rec["sorte"] == "local":
        w, how = puissance(state)
        rec.update(watts=w, puissanceOrigine=how, wh=round(w * max(gen_ms or ms or 0, 0) / 1000 / 3600, 5))
    try:
        P.logs.mkdir(parents=True, exist_ok=True)
        with _WLOCK, open(journal(), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
    _cache_ajout(rec)
    return rec


def noter(target, reponse: dict | None, ms: float, source: str) -> None:
    """Consommation d'une requête annexe non diffusée en flux (titre, recherche, Design…), d'après sa réponse JSON."""
    try:
        if not isinstance(reponse, dict):
            return
        u, tm = reponse.get("usage") or {}, reponse.get("timings") or {}
        ti, to = u.get("prompt_tokens") or tm.get("prompt_n"), u.get("completion_tokens") or tm.get("predicted_n")
        if not ti and not to:
            return
        g = (target.get("gouv") or {}) if isinstance(target, dict) else {}
        remote = target.get("remote") if isinstance(target, dict) else None
        mid = (target.get("id") or target.get("model")) if isinstance(target, dict) else None
        sorte = "local"
        if remote:
            from . import config, gouvernance
            sorte = gouvernance.destination_modele(config.load(), mid)
            gouvernance.completer(target, u)  # jetons réels de l'envoi journalisé
        uid = g.get("uid")
        if uid is None and "uid" not in g:
            try:
                from .auth_web import CURRENT
                cu = CURRENT.get()
                uid = cu.get("id") if cu and not cu.get("implicit") else None
            except Exception:  # noqa: BLE001
                uid = None
        enregistrer(uid, mid, remote or "local", sorte, ti or 0, to or 0, ms, None, source, tm.get("predicted_ms") or ms)
    except Exception:  # noqa: BLE001 - jamais bloquant
        pass


def lire(since: float | None = None, until: float | None = None) -> list[dict]:
    try:
        lines = journal().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        t = r.get("t", 0)
        if since and t < since or until and t > until:
            continue
        out.append(r)
    return out


# ── Coûts ─────────────────────────────────────────────────────────────────────
def prix_de(rec: dict, cfg: dict) -> dict | None:
    p = cfg.get("prix") or {}
    return p.get(rec.get("modele") or "") or p.get(rec.get("fournisseur") or "")


def cout_api(rec: dict, cfg: dict) -> float:
    pr = prix_de(rec, cfg) if rec.get("sorte") != "local" else None
    if not pr:
        return 0.0
    return (rec.get("entree", 0) * (pr.get("entree") or 0) + rec.get("sortie", 0) * (pr.get("sortie") or 0)) / 1e6


def cout_energie(rec: dict, cfg: dict) -> float:
    return (rec.get("wh") or 0) / 1000 * float(cfg.get("kwh") or 0)


def cout(rec: dict, cfg: dict) -> float:
    return cout_api(rec, cfg) + cout_energie(rec, cfg)


# ── Agrégation (tableau de bord) ──────────────────────────────────────────────
def _jour(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d")


def _cles(rec: dict, by: str) -> list[str]:
    if by == "utilisateur":
        return [rec.get("uid") or "local"]
    if by == "equipe":
        return rec.get("equipes") or ["—"]
    if by == "modele":
        return [rec.get("modele") or "?"]
    if by == "fournisseur":
        return [rec.get("fournisseur") or "local"]
    if by == "jour":
        return [_jour(rec.get("t", 0))]
    return [rec.get(by) or "?"]


def agreger(recs: list[dict], by: str, cfg: dict | None = None) -> list[dict]:
    cfg = cfg or charger()
    rows: dict[str, dict] = {}
    for r in recs:
        for k in _cles(r, by):
            x = rows.setdefault(k, {"cle": k, "requetes": 0, "entree": 0, "sortie": 0, "ms": 0, "ttftSum": 0, "ttftN": 0, "coutApi": 0.0,
                                    "wh": 0.0, "coutEnergie": 0.0})
            x["requetes"] += 1; x["entree"] += r.get("entree", 0); x["sortie"] += r.get("sortie", 0); x["ms"] += r.get("ms", 0)
            if r.get("ttft"):
                x["ttftSum"] += r["ttft"]; x["ttftN"] += 1
            x["coutApi"] += cout_api(r, cfg); x["wh"] += r.get("wh") or 0; x["coutEnergie"] += cout_energie(r, cfg)
    out = []
    for x in rows.values():
        n = x["requetes"] or 1
        out.append({"cle": x["cle"], "requetes": x["requetes"], "entree": x["entree"], "sortie": x["sortie"], "jetons": x["entree"] + x["sortie"],
                    "latence": round(x["ms"] / n), "ttft": round(x["ttftSum"] / x["ttftN"]) if x["ttftN"] else None,
                    "coutApi": round(x["coutApi"], 6), "wh": round(x["wh"], 4), "coutEnergie": round(x["coutEnergie"], 6),
                    "cout": round(x["coutApi"] + x["coutEnergie"], 6)})
    return sorted(out, key=lambda r: r["cle"]) if by == "jour" else sorted(out, key=lambda r: -r["jetons"])


def periode(nom: str, now: float | None = None) -> tuple[float, float]:
    now = time.time() if now is None else now
    d = datetime.fromtimestamp(now)
    debut_jour = d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    jours = {"jour": 1, "semaine": 7, "mois": 30, "trimestre": 90, "annee": 365}.get(nom, 30)
    return debut_jour - (jours - 1) * 86400, now


def tableau(nom: str = "mois", since: float | None = None, until: float | None = None, now: float | None = None) -> dict:
    cfg = charger()
    if since is None:
        since, until = periode(nom, now)
    recs = lire(since, until)
    names, teams = _noms()
    out = {"periode": {"nom": nom, "debut": since, "fin": until}, "devise": cfg.get("devise", "€"), "kwh": cfg.get("kwh"),
           "total": (agreger(recs, "tout_", cfg) or [{"requetes": 0, "entree": 0, "sortie": 0, "jetons": 0, "latence": 0, "ttft": None,
                                                      "coutApi": 0, "wh": 0, "coutEnergie": 0, "cout": 0}])[0]}
    for by in GROUPES:
        rows = agreger(recs, by, cfg)
        if by == "utilisateur":
            for r in rows:
                r["nom"] = names.get(r["cle"]) or ("Cet ordinateur" if r["cle"] == "local" else r["cle"])
        elif by == "equipe":
            for r in rows:
                r["nom"] = teams.get(r["cle"]) or ("sans équipe" if r["cle"] == "—" else r["cle"])
        out[by] = rows
    # série par jour complète (jours sans activité à zéro) pour les graphiques
    jours, t = [], since
    have = {r["cle"]: r for r in out["jour"]}
    while t <= (until or time.time()):
        k = _jour(t)
        jours.append(have.get(k) or {"cle": k, "requetes": 0, "entree": 0, "sortie": 0, "jetons": 0, "latence": 0, "ttft": None,
                                     "coutApi": 0, "wh": 0, "coutEnergie": 0, "cout": 0})
        t += 86400
    out["jour"] = jours
    w, how = puissance(cfg=cfg)
    out["puissance"] = {"watts": w, "origine": how}
    return out


def _noms() -> tuple[dict, dict]:
    try:
        from . import auth
        d = auth.load()
        return ({u["id"]: u.get("display") or u.get("name") for u in d.get("users", {}).values()},
                {t["id"]: t["name"] for t in (d.get("teams") or {}).values()})
    except Exception:  # noqa: BLE001
        return {}, {}


def exporter_csv(recs: list[dict]) -> str:
    import csv
    import io
    cfg = charger()
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    cols = ("uid", "equipes", "modele", "fournisseur", "sorte", "source", "entree", "sortie", "ms", "ttft", "wh")
    w.writerow(("date",) + cols + ("cout",))
    for r in recs:
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r.get("t", 0)))]
                   + [";".join(r.get(k) or []) if k == "equipes" else r.get(k, "") for k in cols] + [round(cout(r, cfg), 6)])
    return buf.getvalue()


# ── Quotas ────────────────────────────────────────────────────────────────────
_CACHE: dict = {}


def _cache_reconstruire(now: float) -> None:
    d = datetime.fromtimestamp(now)
    jour = d.strftime("%Y-%m-%d"); mois = d.strftime("%Y-%m")
    debut_mois = d.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    cfg = charger()
    _CACHE.clear()
    _CACHE.update(jour=jour, mois=mois, cfg=cfg, u={}, e={}, tout={})
    for r in lire(since=debut_mois):
        _cache_ajout(r, rebuild=True)


def _cache_ajout(rec: dict, rebuild: bool = False) -> None:
    if not _CACHE and not rebuild:
        return
    with _LOCK:
        jour = _jour(rec.get("t", 0))
        mois = jour[:7]
        if not rebuild and (jour != _CACHE.get("jour") and mois != _CACHE.get("mois")):
            _CACHE.clear()
            return
        tok = rec.get("entree", 0) + rec.get("sortie", 0)
        c = cout(rec, _CACHE["cfg"])
        for box, k in [("u", rec.get("uid") or "local"), *[("e", t) for t in rec.get("equipes") or []], ("tout", "*")]:
            x = _CACHE[box].setdefault(k, {"jour": 0, "mois": 0.0})
            if jour == _CACHE["jour"]:
                x["jour"] += tok
            if mois == _CACHE["mois"]:
                x["mois"] += c


def usage_courant(uid: str | None, now: float | None = None) -> dict:
    """{"utilisateur": {jour: jetons, mois: coût}, "equipes": {tid: {…}}} pour aujourd'hui et le mois en cours."""
    now = time.time() if now is None else now
    with _LOCK:
        if not _CACHE or _CACHE.get("jour") != datetime.fromtimestamp(now).strftime("%Y-%m-%d"):
            _cache_reconstruire(now)
        u = dict(_CACHE["u"].get(uid or "local") or {"jour": 0, "mois": 0.0})
        e = {t: dict(_CACHE["e"].get(t) or {"jour": 0, "mois": 0.0}) for t in _equipes(uid)}
    return {"utilisateur": u, "equipes": e}


_ALERTES: dict[str, str] = {}   # (compte, quota) → jour de la dernière alerte journalisée


def verifier(uid: str | None, now: float | None = None) -> dict:
    """État des quotas d'un compte : {"etat": "ok"|"alerte"|"bloque", "message", "depasse": [...]}.
    Les quotas s'appliquent : celui du compte, ceux de ses équipes, sinon le quota par défaut."""
    cfg = charger()
    q = cfg.get("quotas") or {}
    if not (q.get("defaut") or q.get("utilisateurs") or q.get("equipes")):
        return {"etat": "ok", "message": None, "depasse": []}
    use = usage_courant(uid, now)
    regles = []
    if uid and (q.get("utilisateurs") or {}).get(uid):
        regles.append(("compte", uid, q["utilisateurs"][uid], use["utilisateur"]))
    elif not uid and (q.get("utilisateurs") or {}).get("local"):
        regles.append(("compte", "local", q["utilisateurs"]["local"], use["utilisateur"]))
    for t, x in use["equipes"].items():
        if (q.get("equipes") or {}).get(t):
            regles.append(("equipe", t, q["equipes"][t], x))
    if not regles and q.get("defaut"):
        regles.append(("defaut", uid or "local", q["defaut"], use["utilisateur"]))
    depasse = []
    for kind, ident, quota, u in regles:
        if quota.get("jetonsJour") and u["jour"] >= quota["jetonsJour"]:
            depasse.append({"portee": kind, "id": ident, "quota": "jetonsJour", "limite": quota["jetonsJour"], "utilise": u["jour"], "action": quota["action"]})
        if quota.get("budgetMois") and u["mois"] >= quota["budgetMois"]:
            depasse.append({"portee": kind, "id": ident, "quota": "budgetMois", "limite": quota["budgetMois"], "utilise": round(u["mois"], 4), "action": quota["action"]})
    if not depasse:
        return {"etat": "ok", "message": None, "depasse": []}
    bloque = any(x["action"] == "bloquer" for x in depasse)
    x = next(x for x in depasse if x["action"] == "bloquer") if bloque else depasse[0]
    msg = (f"Quota de jetons atteint pour aujourd'hui ({x['utilise']} / {x['limite']}). Demande à un administrateur de l'augmenter."
           if x["quota"] == "jetonsJour" else
           f"Budget du mois atteint ({x['utilise']:.2f} / {x['limite']:.2f} {cfg.get('devise', '€')}). Demande à un administrateur de l'augmenter.")
    day = datetime.fromtimestamp(now or time.time()).strftime("%Y-%m-%d")
    for y in depasse:
        k = f"{uid}|{y['portee']}|{y['id']}|{y['quota']}"
        if _ALERTES.get(k) != day:
            _ALERTES[k] = day
            from . import auth
            auth.audit("quota_bloque" if y["action"] == "bloquer" else "quota_alerte", uid, None, portee=y["portee"], cible=y["id"],
                       quota=y["quota"], limite=y["limite"], utilise=y["utilise"])
    return {"etat": "bloque" if bloque else "alerte", "message": msg, "depasse": depasse}


def exiger(uid: str | None) -> dict:
    """Lève QuotaDepasse si un quota « bloquer » est atteint ; renvoie l'état sinon (alerte éventuelle)."""
    v = verifier(uid)
    if v["etat"] == "bloque":
        raise QuotaDepasse(v["message"])
    return v


def public(cfg: dict | None = None) -> dict:
    cfg = cfg or charger()
    w, how = puissance(cfg=cfg)
    return {**cfg, "actions": list(ACTIONS), "puissanceActuelle": {"watts": w, "origine": how}}
