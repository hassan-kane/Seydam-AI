"""Sentinelle — déroulé d'une analyse, note, programmes qui communiquent, comparaison, stockage local et résumé pour
le modèle local.

Rapports : <dossier Seydam>/sentinelle/rapports/<id>.json, supprimables un par un ou tous. Étiquette de gouvernance
« secret » : l'analyse par l'IA (une conversation liée au rapport) ne part jamais vers un modèle distant tant que la
règle de « secret » l'interdit (par défaut : rien ne quitte cette machine). Rien n'est envoyé ailleurs.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import platform
import re
import threading
import time
import uuid
from pathlib import Path

from . import ipinfo, textes
from .base import CATEGORIES, COLLECTEURS, VERIFICATIONS, Contexte, Executeur, constat, indisponible

ETIQUETTE = "secret"
VERSION = 1
OPTIONS = {"dnsInverse": False}   # toute requête réseau pour enrichir est une option explicite, désactivée par défaut
POIDS = {"critique": 0.75, "attention": 0.92}
_ID = re.compile(r"^[a-f0-9]{12}$")
_LOCK = threading.Lock()


def dossier() -> Path:
    from ..config import P
    return P.home / "sentinelle"


def _rapports() -> Path:
    return dossier() / "rapports"


# ── Ce qui sera lu (montré avant l'analyse) ───────────────────────────────────
def plan(ex: Executeur) -> dict:
    cats = []
    for c in CATEGORIES.values():
        cols = [x for x in COLLECTEURS.values() if x.categorie == c.id]
        ok = [x for x in cols if ex.systeme in x.systemes]
        cats.append({"id": c.id, "titre": c.titre, "description": c.description, "defaut": c.defaut, "disponible": bool(ok),
                     "lit": [s for x in ok for s in x.lit.get(ex.systeme, [])], "commandes": [s for x in ok for s in x.commandes.get(ex.systeme, [])]})
    return {"systeme": ex.systeme, "admin": ex.admin, "demo": ex.demo, "categories": cats, "options": dict(OPTIONS),
            "baseLocale": bool(ipinfo.fichiers_base(dossier()))}


# ── Analyse ───────────────────────────────────────────────────────────────────
def _collecter(col, ctx: Contexte) -> dict:
    t0 = time.monotonic()
    try:
        d = col.fn(ctx)
    except Exception as e:  # noqa: BLE001 - un collecteur défaillant ne casse pas l'analyse
        d = indisponible("erreur", detail=type(e).__name__)
    d = dict(d or indisponible("erreur"))
    d["duree"] = round(time.monotonic() - t0, 2)
    return d


def enrichir_reseau(r: dict, options: dict, dns=None) -> None:
    """Portée, pays et organisation (base locale facultative), nom d'hôte (option « résolution inverse »)."""
    if not r or r.get("etat") not in ("ok", "partiel"):
        return
    b = ipinfo.base(dossier())
    ips = [c["distant"] for c in r.get("connexions") or [] if c.get("distant")]
    noms = ipinfo.noms_inverses(ips, resoudre=dns) if options.get("dnsInverse") else {}
    cache: dict[str, dict] = {}
    for c in r.get("connexions") or []:
        ip = c.get("distant") or ""
        if ip not in cache:
            info = {"portee": ipinfo.portee(ip)}
            if b and info["portee"] == "publique":
                hit = b.chercher(ip)
                if hit:
                    info["pays"], info["org"] = hit
            if ip in noms:
                info["nom"] = noms[ip]
            cache[ip] = info
        c.update(cache[ip])
    r["enrichi"] = {"baseLocale": bool(b), "dnsInverse": bool(options.get("dnsInverse"))}


def programmes(r: dict | None) -> list[dict]:
    """Regroupe les connexions par programme : destinations (adresse, port, portée, nom, pays, organisation), ports en
    écoute, et ce qu'on sait du programme (programmes connus, textes.py)."""
    if not r or r.get("etat") not in ("ok", "partiel"):
        return []
    from .verifications import expose
    progs: dict[str, dict] = {}

    def fiche(nom, chemin):
        k = nom or "?"
        p = progs.setdefault(k, {"nom": k, "chemin": None, "connexions": 0, "publiques": 0, "locales": 0, "dest": {}, "ecoute": [], "profil": textes.profil(nom)})
        p["chemin"] = p["chemin"] or chemin
        return p

    for c in r.get("connexions") or []:
        if c.get("etat") != "etablie" or (c.get("portee") or ipinfo.portee(c.get("distant") or "")) == "machine":
            continue
        p = fiche(c.get("programme"), c.get("chemin"))
        p["connexions"] += 1
        po = c.get("portee") or ipinfo.portee(c.get("distant") or "")
        p["publiques" if po == "publique" else "locales"] += 1
        k = (c.get("distant"), c.get("dport"), c.get("proto"))
        dst = p["dest"].setdefault(k, {"ip": c.get("distant"), "port": c.get("dport"), "proto": c.get("proto"), "portee": po, "n": 0,
                                       **{x: c[x] for x in ("nom", "pays", "org") if c.get(x)}})
        dst["n"] += 1
    for e in r.get("ecoute") or []:
        if e.get("proto") == "tcp" and expose(e.get("adresse")):
            p = fiche(e.get("programme"), e.get("chemin"))
            if not any(x["port"] == e["port"] for x in p["ecoute"]):
                p["ecoute"].append({"port": e["port"], "proto": e["proto"], "adresse": e["adresse"]})
    out = []
    for p in progs.values():
        d = sorted(p.pop("dest").values(), key=lambda x: (x["portee"] != "publique", -x["n"], str(x["ip"])))
        p["destinations"] = d[:30]
        p["destinationsTotal"] = len(d)
        p["ecoute"].sort(key=lambda x: x["port"] or 0)
        out.append(p)
    return sorted(out, key=lambda p: (-p["publiques"], -len(p["ecoute"]), -p["connexions"], p["nom"].lower()))


def note(constats: list[dict]) -> tuple[int, str]:
    """Note sur 100 : chaque point critique la multiplie par 0,75, chaque point à surveiller par 0,92 (jamais négative,
    et chaque problème supplémentaire compte, même nombreux)."""
    n = 100.0
    for c in constats:
        n *= POIDS.get(c["niveau"], 1.0)
    n = int(round(n))
    return n, "bon" if n >= 80 else "moyen" if n >= 55 else "faible"


def analyser(ex: Executeur, categories: list[str] | None = None, options: dict | None = None, machine: dict | None = None,
             maintenant: float | None = None, dns=None) -> dict:
    """Lance les collecteurs des catégories choisies (lecture seule), puis les vérifications ; renvoie le rapport (non
    enregistré). `dns` : fonction de résolution inverse (tests)."""
    opts = {**OPTIONS, **{k: bool(v) for k, v in (options or {}).items() if k in OPTIONS}}
    cats = [c for c in (categories or [c.id for c in CATEGORIES.values() if c.defaut]) if c in CATEGORIES]
    ctx = Contexte(ex, {**opts, "maintenant": maintenant or time.time()})
    taches = {}
    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        for cat in cats:
            cols = [x for x in COLLECTEURS.values() if x.categorie == cat and ex.systeme in x.systemes]
            if not cols:
                ctx.donnees[cat] = indisponible("plateforme")
                continue
            taches[cat] = pool.submit(_collecter, cols[0], ctx)
        for cat, f in taches.items():
            ctx.donnees[cat] = f.result()
    if "reseau" in ctx.donnees:
        enrichir_reseau(ctx.donnees["reseau"], opts, dns)
    constats, n, niveau = _juger(ctx, cats)
    return {"id": uuid.uuid4().hex[:12], "version": VERSION, "t": time.time(), "etiquette": ETIQUETTE,
            "machine": machine or machine_courante(ex), "categories": cats, "options": opts, "admin": ex.admin, "demo": ex.demo,
            "donnees": ctx.donnees, "constats": constats, "note": n, "niveau": niveau, "programmes": programmes(ctx.donnees.get("reseau")),
            "lectures": _lectures(ctx.donnees)}


def _lectures(donnees: dict) -> dict:
    return {c: {"etat": d.get("etat"), "raison": d.get("raison"), "duree": d.get("duree")} for c, d in donnees.items()}


def relire(ex: Executeur, rap: dict, categorie: str, prec: dict | None = None) -> None:
    """Après une correction : relit une seule catégorie et rejuge le rapport, sur place."""
    ctx = Contexte(ex, {**rap["options"], "maintenant": time.time()}, dict(rap["donnees"]))
    col = next(x for x in COLLECTEURS.values() if x.categorie == categorie and ex.systeme in x.systemes)
    ctx.donnees[categorie] = _collecter(col, ctx)
    if categorie == "reseau":
        enrichir_reseau(ctx.donnees["reseau"], rap["options"])
    rap["constats"], rap["note"], rap["niveau"] = _juger(ctx, rap["categories"])
    rap.update(donnees=ctx.donnees, programmes=programmes(ctx.donnees.get("reseau")), lectures=_lectures(ctx.donnees), verifie=time.time())
    ajouter_comparaison(rap, prec)


def _juger(ctx: Contexte, cats: list[str]) -> tuple[list[dict], int, str]:
    constats = []
    for v in VERIFICATIONS.values():
        if all(c in ctx.donnees for c in v.categories):
            try:
                constats += v.fn(ctx.donnees, ctx)
            except Exception:  # noqa: BLE001 - une règle défaillante ne casse pas le rapport
                pass
    for cat, d in ctx.donnees.items():
        if d.get("etat") == "indisponible" and not any(c["categorie"] == cat for c in constats):
            constats.append(constat("lecture.indisponible", "info", cat, {"categorie": CATEGORIES[cat].titre, "raison": textes.RAISONS.get(d.get("raison"), d.get("raison") or "")},
                                    [f"{cat} : {d.get('raison')}"]))
    ordre = {"critique": 0, "attention": 1, "info": 2, "ok": 3}
    constats.sort(key=lambda c: (ordre[c["niveau"]], cats.index(c["categorie"]) if c["categorie"] in cats else 99))
    return constats, *note(constats)


def machine_courante(ex: Executeur) -> dict:
    if ex.demo:
        return {"nom": f"demonstration-{ex.systeme}", "systeme": ex.systeme, "version": "démonstration"}
    return {"nom": platform.node() or "?", "systeme": ex.systeme, "version": f"{platform.system()} {platform.release()}".strip()}


# ── Comparaison avec l'analyse précédente ─────────────────────────────────────
def _ensemble(rap: dict, cat: str, champ: str, cle: str = "nom") -> set[str] | None:
    d = (rap.get("donnees") or {}).get(cat) or {}
    if d.get("etat") not in ("ok", "partiel"):
        return None
    return {str(x.get(cle)) for x in d.get(champ) or [] if x.get(cle)}


def comparer(prec: dict | None, cur: dict) -> dict | None:
    """Ce qui a changé depuis l'analyse précédente de la même machine (seulement pour les catégories lues les deux fois)."""
    if not prec:
        return None
    # notes comparables seulement si les mêmes catégories ont été analysées les deux fois
    memes = sorted(prec.get("categories") or []) == sorted(cur.get("categories") or [])
    out = {"precedent": prec["id"], "t": prec["t"], "note": prec.get("note"), "memesCategories": memes,
           "ecartNote": cur["note"] - (prec.get("note") or 0) if memes else None}
    communes = set(prec.get("categories") or []) & set(cur.get("categories") or [])
    pp = {p["nom"] for p in prec.get("programmes") or [] if p["publiques"]}
    pc = {p["nom"] for p in cur.get("programmes") or [] if p["publiques"]}
    if (prec.get("lectures") or {}).get("reseau", {}).get("etat") in ("ok", "partiel") and cur["lectures"].get("reseau", {}).get("etat") in ("ok", "partiel"):
        out["nouveauxProgrammes"] = sorted(pc - pp - {"?"})
        out["programmesDisparus"] = sorted(pp - pc - {"?"})
        ep = {f"{e['proto']}/{e['port']}" for p in prec.get("programmes") or [] for e in p["ecoute"]}
        ec = {f"{e['proto']}/{e['port']}" for p in cur.get("programmes") or [] for e in p["ecoute"]}
        out["nouveauxPorts"] = sorted(ec - ep)
    for cat, champ, k in (("demarrage", "elements", "nouveauxDemarrage"), ("services", "elements", "nouveauxServices"),
                          ("comptes", "admins", "nouveauxAdmins"), ("partages", "partages", "nouveauxPartages")):
        a, b = _ensemble(prec, cat, champ), _ensemble(cur, cat, champ)
        if a is not None and b is not None:
            out[k] = sorted(b - a)
    # points nouveaux ou résolus : seulement dans les catégories analysées les deux fois (une catégorie non relue n'est pas « résolue »)
    cp = {c["code"] + json.dumps(c["vars"], sort_keys=True) for c in prec.get("constats") or [] if c["niveau"] in ("critique", "attention") and c["categorie"] in communes}
    cc = {c["code"] + json.dumps(c["vars"], sort_keys=True) for c in cur["constats"] if c["niveau"] in ("critique", "attention") and c["categorie"] in communes}
    out["constatsNouveaux"] = len(cc - cp)
    out["constatsResolus"] = len(cp - cc)
    return out


def ajouter_comparaison(rap: dict, prec: dict | None) -> None:
    rap["comparaison"] = comparer(prec, rap)
    nv = (rap["comparaison"] or {}).get("nouveauxProgrammes") or []
    if nv:
        rap["constats"].insert(next((i for i, c in enumerate(rap["constats"]) if c["niveau"] in ("info", "ok")), len(rap["constats"])),
                               constat("reseau.nouveau", "attention", "reseau", {"noms": ", ".join(nv[:10])}, [f"reseau : nouveaux programmes = {', '.join(nv)}"],
                                       elements=nv))
        rap["note"], rap["niveau"] = note(rap["constats"])
        if rap["comparaison"]["memesCategories"]:
            rap["comparaison"]["ecartNote"] = rap["note"] - (prec.get("note") or 0)   # écart recalculé avec la note définitive


# ── Stockage local ────────────────────────────────────────────────────────────
def _chemin(rid: str) -> Path:
    if not _ID.match(rid or ""):
        raise ValueError("identifiant invalide")
    return _rapports() / f"{rid}.json"


def enregistrer(rap: dict) -> None:
    with _LOCK:
        _rapports().mkdir(parents=True, exist_ok=True)
        f = _chemin(rap["id"])
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(rap, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)


def lire(rid: str) -> dict | None:
    try:
        return json.loads(_chemin(rid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def resume(rap: dict) -> dict:
    nb = {n: sum(1 for c in rap.get("constats") or [] if c["niveau"] == n) for n in ("critique", "attention", "info", "ok")}
    return {"id": rap["id"], "t": rap["t"], "note": rap.get("note"), "niveau": rap.get("niveau"), "machine": rap.get("machine"),
            "categories": rap.get("categories"), "constats": nb, "demo": rap.get("demo"), "conversation": rap.get("conversation"),
            "programmes": sum(1 for p in rap.get("programmes") or [] if p["publiques"]), "auteur": rap.get("auteur"), "auto": bool(rap.get("auto"))}


def liste() -> list[dict]:
    if not _rapports().exists():
        return []
    out = []
    for f in _rapports().glob("*.json"):
        try:
            out.append(resume(json.loads(f.read_text(encoding="utf-8"))))
        except (OSError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda r: -r["t"])


def precedent(machine: dict, avant: float) -> dict | None:
    for r in liste():
        if r["t"] < avant and (r.get("machine") or {}).get("nom") == machine.get("nom") and (r.get("machine") or {}).get("systeme") == machine.get("systeme"):
            return lire(r["id"])
    return None


def supprimer(rid: str) -> bool:
    with _LOCK:
        f = _chemin(rid)
        if not f.exists():
            return False
        f.unlink()
        return True


def tout_supprimer() -> int:
    n = 0
    for r in liste():
        n += supprimer(r["id"])
    return n


# ── Résumé structuré pour le modèle local ─────────────────────────────────────
NIVEAU_FR = {"critique": "CRITIQUE", "attention": "À SURVEILLER", "info": "INFORMATION", "ok": "OK"}


def resume_ia(rap: dict, maxi: int = 14000) -> str:
    """Résumé structuré, sans les données brutes inutiles (pas de liste complète des services, pas de PID)."""
    m = rap.get("machine") or {}
    l = [f"Machine analysée : {m.get('nom')} ({m.get('systeme')}, {m.get('version')}). Analyse du {time.strftime('%d/%m/%Y %H:%M', time.localtime(rap['t']))}."
         + (" Droits administrateur : oui." if rap.get("admin") else " Droits administrateur : non (certaines informations peuvent manquer).")
         + (" (Jeu de données de démonstration.)" if rap.get("demo") else ""),
         f"Note globale calculée par les règles : {rap['note']}/100 ({rap['niveau']}).", "", "## Constats des vérifications"]
    for c in rap.get("constats") or []:
        t = textes.rendre(c["code"], c.get("vars"))
        l.append(f"- [{NIVEAU_FR[c['niveau']]}] ({c['categorie']}) {t['titre']} — {t['detail']}" + (f" Preuves : {' ; '.join(c['preuves'][:4])}." if c.get("preuves") else "")
                 + (f" Commandes possibles (à copier par l'utilisateur) : {' | '.join(c['commandes'][:3])}" if c.get("commandes") else ""))
    progs = rap.get("programmes") or []
    if progs:
        l += ["", "## Programmes qui communiquent (connexions établies hors de cette machine, et ports ouverts au réseau)"]
        for p in progs[:30]:
            dst = ", ".join(f"{d['ip']}:{d['port']}" + (f" ({d['nom']})" if d.get("nom") else "") + (f" [{d['pays']} {d.get('org') or ''}]".rstrip() if d.get("pays") or d.get("org") else "")
                            + f" {d['portee']}" for d in p["destinations"][:8])
            prof = p.get("profil")
            l.append(f"- {p['nom']} : {p['publiques']} connexion(s) Internet, {p['locales']} réseau local"
                     + (f" ; vers {dst}" if dst else "") + (f" ; écoute sur {', '.join(str(e['port']) for e in p['ecoute'])}" if p["ecoute"] else "")
                     + (f" ; programme connu : {prof['role']} Utilité : {prof['utile']} Blocage : {prof['bloquer']}" if prof else ""))
    d = rap.get("donnees") or {}
    dem = d.get("demarrage") or {}
    if dem.get("elements"):
        l += ["", "## Programmes au démarrage", ", ".join(e["nom"] for e in dem["elements"][:40])]
    cmp_ = rap.get("comparaison")
    if cmp_:
        l += ["", "## Changements depuis l'analyse précédente",
              f"Note précédente : {cmp_.get('note')}/100 (écart {cmp_.get('ecartNote'):+d})." if cmp_.get("ecartNote") is not None
              else f"Note précédente : {cmp_.get('note')}/100, sur d'autres catégories : notes non comparables."]
        for k, lib in (("nouveauxProgrammes", "Nouveaux programmes qui communiquent"), ("programmesDisparus", "Programmes qui ne communiquent plus"),
                       ("nouveauxPorts", "Nouveaux ports ouverts"), ("nouveauxDemarrage", "Nouveaux programmes au démarrage"),
                       ("nouveauxServices", "Nouveaux services"), ("nouveauxAdmins", "Nouveaux comptes administrateurs"), ("nouveauxPartages", "Nouveaux partages")):
            if cmp_.get(k):
                l.append(f"- {lib} : {', '.join(cmp_[k][:20])}")
    lect = [f"{c} : {x.get('raison')}" for c, x in (rap.get("lectures") or {}).items() if x.get("etat") == "indisponible"]
    if lect:
        l += ["", "## Non lu", "; ".join(lect)]
    txt = "\n".join(l)
    return txt if len(txt) <= maxi else txt[:maxi] + "\n[…résumé tronqué]"


CONSIGNE = (
    "Tu es Sentinelle, l'espace de diagnostic de Seydam AI. Tu analyses le rapport ci-dessous, produit sur la machine "
    "elle-même par des collecteurs en lecture seule et des règles déterministes. Règles strictes :\n"
    "- N'invente aucun fait : appuie-toi uniquement sur les données du rapport et cite-les (catégorie et valeur). "
    "Si une information manque, dis-le.\n"
    "- Les règles ont déjà fixé la note et les niveaux ; tu expliques, tu priorises, tu ne contredis pas une donnée.\n"
    "- Tu ne peux rien exécuter ni modifier : propose des actions claires. Certains points se corrigent depuis l'accueil de "
    "Sentinelle (bouton « Corriger »), avec l'accord de l'utilisateur ; les autres commandes sont des suggestions à copier "
    "par l'utilisateur, à vérifier avant de les lancer.\n"
    "- Structure de la première réponse : 1) Note globale et verdict en une phrase ; 2) Points critiques ; 3) À surveiller ; "
    "4) Ce qui va bien ; 5) Programmes qui communiquent : pour chacun, « ce programme envoie des données vers… ; utile pour… ; "
    "peut être bloqué si… » (si tu ne connais pas le programme, dis-le et indique comment l'identifier) ; "
    "6) Recommandations priorisées (de la plus urgente à la moins urgente).\n"
    "- Pour les questions suivantes, réponds en t'appuyant sur le même rapport."
)


def consigne(rap: dict) -> str:
    return CONSIGNE + "\n\n# Rapport Sentinelle\n" + resume_ia(rap)
