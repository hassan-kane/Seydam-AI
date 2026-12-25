"""Plugins de la communauté : des kits (kitpkg.py) relus, acceptés et signés par l'équipe de Seydam.

Une personne propose un plugin par une demande de fusion (plugins/LISEZMOI.md). L'équipe le relit, puis signe hors ligne le
catalogue qui porte l'empreinte exacte de chaque plugin accepté. Seydam n'installe que ces fichiers-là : sans clé d'éditeur, sans
signature valable ou avec une autre empreinte, rien n'est installé. Un plugin ne lance jamais de programme sur la machine : il
apporte des compétences, des documents et des applications, affichées dans un cadre isolé (`CADRE`) sans réseau ni accès à Seydam.
Un plugin retiré du catalogue pour une bonne raison (`retires`) ne s'ouvre plus chez ceux qui l'ont déjà.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import auth, auth_web, fichiers, kitpkg, maj, skills
from .config import P

router = APIRouter()
DEPOT = "https://raw.githubusercontent.com/hassan-kane/Seydam-AI/main/plugins/catalogue/"
TYPE = "seydam-catalogue-plugins"       # la même clé signe aussi les versions de Seydam : l'un ne peut pas passer pour l'autre
MAX_CATALOGUE, MAX_PLUGIN, MAX_PLUGINS = 2 << 20, 50 << 20, 2000
LICENCES = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "MPL-2.0", "0BSD", "CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "GPL-3.0", "LGPL-3.0", "AGPL-3.0", "Unlicense"}
# Page d'une application : origine à part (ni cookies, ni stockage, ni interface de Seydam), aucune adresse joignable
CADRE = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
         "media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; webrtc 'block'; frame-ancestors 'self'")


class PluginError(Exception):
    pass


# ── Règles, les mêmes pour l'équipe (outils/plugins.py) et pour chaque Seydam ─────────────────────
def interdits(k: dict) -> list[str]:
    """Ce qu'un plugin n'a pas le droit de contenir ; `k` vient de kitpkg.read."""
    m, out = k["manifest"], []
    if k["mcp"]:
        out.append("Il ajoute des outils connectés, qui lancent des programmes ou appellent des services.")
    if k["capabilities"] is not None:
        out.append("Il change les capacités de Seydam.")
    if any(urlsplit(str(z.get("url") or "https://download.kiwix.org/")).hostname != "download.kiwix.org" for z in k["zim"]):
        out.append("Il télécharge une encyclopédie ailleurs que chez Kiwix.")
    if "." not in m["id"].strip("."):
        out.append("Son identifiant doit avoir la forme auteur.nom.")
    if m.get("license") not in LICENCES:
        out.append("Sa licence n'est pas une licence libre connue.")
    if not (m.get("author") and m.get("description")):
        out.append("Il manque l'auteur ou la description.")
    if not (k["skills"] or k["collections"] or k["apps"] or k["zim"]):
        out.append("Il est vide.")
    return out


# ── Catalogue ─────────────────────────────────────────────────────────────────
def _fichier():
    return P.home / "kits" / "catalogue.json"


def _memo() -> dict:
    try:
        d = fichiers.lire_json(_fichier())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def lire_catalogue(brut: bytes, signature: bytes) -> dict:
    """Catalogue signé par l'éditeur et bien formé, ou PluginError. Sans clé d'éditeur, aucun catalogue n'est accepté."""
    if not maj.CLE_EDITEUR or not maj.signature_ok(brut, signature):
        raise PluginError("Le catalogue des plugins n'est pas signé par l'équipe de Seydam : il est ignoré.")
    try:
        c = json.loads(brut)
        ok = c["type"] == TYPE and isinstance(c["numero"], int) and len(c["plugins"]) <= MAX_PLUGINS and isinstance(c["retires"], list) and all(
            kitpkg.ID_RE.match(p["id"]) and kitpkg.VER_RE.match(p["version"]) and re.fullmatch(r"[0-9a-f]{64}", p["sha256"]) and 0 < p["octets"] <= MAX_PLUGIN
            and all(isinstance(p[x], str) for x in ("name", "description", "author", "license")) for p in c["plugins"]) and all(
            isinstance(r["id"], str) and isinstance(r["versions"], list) and isinstance(r["raison"], str) for r in c["retires"])
    except (ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise PluginError("Le catalogue des plugins est mal formé : il est ignoré.")
    return c


def _telecharger(c: httpx.Client, adresse: str, maxi: int) -> bytes | None:
    """Corps de la réponse, ou None si le fichier n'existe pas ; s'arrête dès que la taille permise est dépassée."""
    out = bytearray()
    with c.stream("GET", adresse) as r:
        if r.status_code == 404:
            return None
        r.raise_for_status()
        for bout in r.iter_bytes():
            out += bout
            if len(out) > maxi:
                raise PluginError("Ce fichier est plus gros que prévu : il est refusé.")
    return bytes(out)


def _client() -> httpx.Client:
    return httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": "Seydam"})


def chercher() -> dict:
    """Demande le catalogue. Rien n'est envoyé d'autre que la demande."""
    if not maj.CLE_EDITEUR:         # aucune équipe pour signer : rien à demander
        return _memo()
    try:
        with _client() as c:
            brut = _telecharger(c, DEPOT + "catalogue.json", MAX_CATALOGUE)
            sig = _telecharger(c, DEPOT + "catalogue.sig", 1000) if brut is not None else None
    except httpx.HTTPError as e:
        raise PluginError("Impossible de joindre le catalogue des plugins : vérifie ta connexion Internet, puis réessaie.") from e
    avant = _memo()
    if brut is None:
        d = {**avant, "vu": time.time()}
    else:
        cat = lire_catalogue(brut, sig or b"")
        if cat["numero"] < (avant.get("catalogue") or {}).get("numero", 0):     # un ancien catalogue cacherait un retrait
            raise PluginError("Ce catalogue est plus ancien que celui déjà reçu : il est ignoré.")
        d = {"vu": time.time(), "catalogue": cat}
    _fichier().parent.mkdir(parents=True, exist_ok=True)
    fichiers.ecrire(_fichier(), json.dumps(d, ensure_ascii=False), sauvegarde=False)
    _appliquer_retraits()
    return d


def _catalogue() -> dict:
    return (_memo().get("catalogue") or {}) if maj.CLE_EDITEUR else {}


def retrait(kid: str, version: str) -> str | None:
    """Raison pour laquelle l'équipe a retiré cette version, ou None."""
    return next((r["raison"] for r in _catalogue().get("retires", []) if r["id"] == kid and (version in r["versions"] or "*" in r["versions"])), None)


def fiche(data: bytes) -> dict | None:
    """Fiche du catalogue pour ce fichier exact, ou None si l'équipe ne l'a pas validé (ou l'a retiré)."""
    h = hashlib.sha256(data).hexdigest()
    p = next((p for p in _catalogue().get("plugins", []) if p["sha256"] == h), None)
    return p if p and not retrait(p["id"], p["version"]) else None


def _appliquer_retraits() -> None:
    """Un plugin retiré n'est pas effacé (la personne décide), mais ses compétences ne sont plus choisies toutes seules."""
    for rec in kitpkg.installed():
        if rec.get("valide") and retrait(rec["id"], rec["version"]):
            for sid in rec["items"]["skills"]:
                s = skills.get(sid)
                if s and s.get("auto"):
                    skills.update(sid, {"auto": False})


def suivre() -> None:
    """Une fois par jour, avec la veille : seulement chez qui a installé un plugin, pour apprendre un retrait."""
    if any(r.get("valide") for r in kitpkg.installed()):
        try:
            chercher()
        except PluginError:
            pass


def etat() -> dict:
    c, inst = _catalogue(), {r["id"]: r for r in kitpkg.installed() if r.get("valide")}
    num = lambda v: [int(x) for x in re.findall(r"\d+", v)[:3]]     # noqa: E731
    dernier: dict[str, dict] = {}
    for p in c.get("plugins", []):
        if not retrait(p["id"], p["version"]) and (p["id"] not in dernier or num(p["version"]) > num(dernier[p["id"]]["version"])):
            dernier[p["id"]] = p
    return {"ouvert": bool(maj.CLE_EDITEUR), "vu": _memo().get("vu"), "peut": auth_web.can("savoirs.admin"),
            "plugins": [{**{x: p.get(x) for x in ("id", "name", "version", "description", "author", "license", "octets", "contenu")},
                         "installe": (inst.get(i) or {}).get("version"), "neuf": i in inst and num(p["version"]) > num(inst[i]["version"])}
                        for i, p in sorted(dernier.items(), key=lambda x: x[1]["name"].lower())],
            "retires": [{"id": i, "name": r["name"], "raison": retrait(i, r["version"])} for i, r in inst.items() if retrait(i, r["version"])]}


def apercu(kid: str, user) -> dict:
    """Télécharge la dernière version validée, la vérifie, et rend l'aperçu habituel d'un kit."""
    p = next((x for x in etat()["plugins"] if x["id"] == kid), None)
    p = p and next(x for x in _catalogue()["plugins"] if x["id"] == kid and x["version"] == p["version"])
    if not p:
        raise PluginError("Ce plugin n'est plus proposé.")
    try:
        with _client() as c:
            data = _telecharger(c, f"{DEPOT}paquets/{p['id']}-{p['version']}{kitpkg.EXT}", p["octets"])
    except httpx.HTTPError as e:
        raise PluginError("Impossible de joindre le catalogue des plugins : vérifie ta connexion Internet, puis réessaie.") from e
    if data is None or hashlib.sha256(data).hexdigest() != p["sha256"]:
        raise PluginError("Ce fichier n'est pas celui que l'équipe a validé : il est refusé.")
    k = kitpkg.read(data)
    if interdits(k) or (k["manifest"]["id"], k["manifest"]["version"]) != (p["id"], p["version"]):
        raise PluginError("Ce fichier n'est pas celui que l'équipe a validé : il est refusé.")
    return kitpkg.preview(data, user)


# ── Routes ────────────────────────────────────────────────────────────────────
async def _faire(fn, *a):
    try:
        return await asyncio.to_thread(fn, *a)
    except (PluginError, kitpkg.KitError) as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/plugins")
def plugins_etat():
    return etat()


@router.post("/api/plugins/chercher")
async def plugins_chercher():
    await _faire(chercher)
    return etat()


@router.post("/api/plugins/apercu")
async def plugins_apercu(req: Request):
    if not auth_web.can("savoirs.admin"):
        raise HTTPException(403, "Un administrateur choisit les plugins de ce Seydam.")
    return await _faire(apercu, str((await req.json()).get("id") or ""), auth_web.current())


@router.get("/api/plugins/app/{kid}/{aid}")
def plugins_app(kid: str, aid: str):
    rec = next((r for r in kitpkg.installed() if r["id"] == kid), None)
    a = rec and next((x for x in rec["items"].get("apps") or [] if x["id"] == aid), None)
    if not a or not (rec.get("valide") or auth.owner_of(rec) == (auth_web.owner_id() or auth.legacy_owner())):
        raise HTTPException(404, "Application introuvable.")
    if rec.get("valide") and retrait(kid, rec["version"]):
        raise HTTPException(410, "L'équipe de Seydam a retiré ce plugin : il ne s'ouvre plus.")
    return HTMLResponse(kitpkg.lire_app(a).decode("utf-8"), headers={"Cache-Control": "no-store"})
