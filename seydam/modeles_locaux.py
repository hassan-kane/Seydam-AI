"""Ajouter un modèle déjà présent sur l'ordinateur, sans le télécharger à nouveau.

La personne choisit un dossier (ou l'un des emplacements habituels d'autres logiciels, s'il existe) : Seydam y cherche les fichiers
GGUF, lit leur en-tête et dit s'ils conviennent à la machine. Rien n'est cherché ailleurs, rien n'est déplacé ni modifié : le modèle
ajouté reste où il est, et « Désinstaller » ne fait que le retirer de Seydam.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from . import config, hub
from .config import P
from .gguf import FILE_TYPES, SPLIT_RE, meta_from_kv, read_kv, split_parts

router = APIRouter()
PROFONDEUR, MAX_ENTREES, MAX_MODELES, DUREE = 6, 50_000, 200, 20
_FAMILLE = re.compile(r"[-_.](?:UD-)?(?:I?Q\d(?:_[0-9A-Z]+)*|F16|BF16|F32|MXFP4(?:_MOE)?)$", re.I)
_vus: dict[str, dict] = {}   # clé → modèle trouvé à la dernière recherche


class LocalError(ValueError):
    pass


# ── Où chercher ──────────────────────────────────────────────────────────────
def emplacements() -> list[dict]:
    """Dossiers habituels de logiciels qui gardent des modèles GGUF, s'ils existent. Chemins fixes : le disque n'est pas parcouru."""
    m, env = Path.home(), os.environ.get
    hf = env("HF_HUB_CACHE") or (Path(env("HF_HOME")) / "hub" if env("HF_HOME") else m / ".cache/huggingface/hub")
    candidats = [("LM Studio", m / ".lmstudio/models"), ("LM Studio", m / ".cache/lm-studio/models"),
                 ("Ollama", env("OLLAMA_MODELS") or m / ".ollama/models"), ("Ollama", "/usr/share/ollama/.ollama/models"),
                 ("Hugging Face", hf),
                 ("llama.cpp", Path(env("LOCALAPPDATA") or m / ".cache") / "llama.cpp"), ("llama.cpp", m / "Library/Caches/llama.cpp")]
    out = []
    for nom, p in candidats:
        try:
            if Path(p).is_dir() and str(p) not in [x["path"] for x in out]:
                out.append({"nom": nom, "path": str(p)})
        except OSError:
            continue
    return out


# ── Lire ─────────────────────────────────────────────────────────────────────
def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", s.lower()).strip("-")


def _famille(p: Path) -> str:
    return _FAMILLE.sub("", SPLIT_RE.sub(".gguf", p.name)[:-5]).lower()


def decrire(chemin: str | Path, mmproj: str | Path | None = None, nom: str | None = None) -> dict:
    """Modèle prêt à être enregistré, lu dans l'en-tête du fichier (jamais le fichier entier). « raison » : pourquoi il ne peut pas servir."""
    p = Path(os.path.abspath(chemin))      # pas de lien suivi : dans certains dossiers, seul le lien porte le vrai nom
    parts = split_parts(p)
    entier = SPLIT_RE.sub("", p.name).removesuffix(".gguf")
    d = {"path": str(p), "name": nom or _FAMILLE.sub("", entier) or entier, "quant": hub.quant_of(p.name), "fileBytes": 0, "raison": None}
    try:
        if len([x for x in parts if x.is_file()]) < len(parts):
            return {**d, "raison": "incomplet"}
        d["fileBytes"] = sum(x.stat().st_size for x in parts)
        with open(p, "rb") as f:
            kv = read_kv(f, stop_at_vocab=True)
        meta = meta_from_kv(kv, d["fileBytes"], d["name"])
    except (OSError, ValueError, OverflowError, MemoryError, AttributeError, TypeError, ArithmeticError):
        return {**d, "raison": "illisible"}
    arch = kv.get("general.architecture")
    d["quant"] = d["quant"] or FILE_TYPES.get(kv.get("general.file_type")) or "?"
    if arch == "clip" or kv.get("general.type") in ("adapter", "mmproj", "imatrix", "vocab") or f"{arch}.pooling_type" in kv or "bert" in str(arch):
        return {**d, "raison": "annexe"}
    meta.update(name=d["name"], quality=hub.hub_quality(meta["params"], meta.get("activeParams") if meta.get("moe") else None))
    if mmproj:
        mmproj = os.path.abspath(mmproj)
        meta.update(vision=True, mmproj={"gb": round(os.path.getsize(mmproj) / 1e9, 2)})
    mid = "local-" + _slug(nom or entier)
    meta.update(id=mid, local=True, path=d["path"], fileBytes=d["fileBytes"], quant=d["quant"])
    lic = kv.get("general.license")
    return {**d, "id": mid, "mmproj": mmproj or None, "vision": bool(mmproj), "source": "local", "arch": arch,
            "license": lic if isinstance(lic, str) else None, "roles": hub.infer_roles(d["name"], [], None, bool(mmproj)), "meta": meta}


def _ollama(racine: Path) -> list[dict]:
    """Magasin d'Ollama : des fichiers sans nom, que de petits manifestes relient à un modèle et à sa version."""
    out = []
    for f in sorted((racine / "manifests").glob("*/*/*/*"))[:MAX_MODELES]:
        try:
            couches = json.loads(f.read_text("utf-8")).get("layers") if f.is_file() and f.stat().st_size < 1_000_000 else []
            role = {}
            for c in couches or []:
                m = re.fullmatch(r"sha256:([0-9a-f]{64})", c["digest"])
                if m:
                    role.setdefault(c["mediaType"].rsplit(".", 1)[-1], racine / "blobs" / f"sha256-{m[1]}")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if "model" in role:
            proj = role.get("projector")
            editeur = "" if f.parent.parent.name == "library" else f.parent.parent.name + "/"
            out.append(decrire(role["model"], proj if proj and proj.is_file() else None, f"{editeur}{f.parent.name}:{f.name}"))
    return out


def _fichiers(racine: Path) -> tuple[list[Path], bool, bool]:
    """Fichiers GGUF du dossier choisi et de ses sous-dossiers ; vrai si la recherche a été écourtée ; vrai si d'autres formats sont là."""
    from .workspace import _interdit
    fin, vus, out, autres, base = time.monotonic() + DUREE, 0, [], False, len(racine.parts)
    for d, sous, noms in os.walk(racine):
        ici = Path(d)
        sous[:] = [] if len(ici.parts) - base >= PROFONDEUR else [s for s in sorted(sous) if not s.startswith("$") and not _interdit(ici / s)]
        vus += len(noms) + len(sous)
        for n in noms:
            if n.lower().endswith(".gguf"):
                out.append(ici / n)
            autres = autres or n.lower().endswith(".safetensors")
        if vus > MAX_ENTREES or time.monotonic() > fin or len(out) > MAX_MODELES * 4:
            return out, True, autres
    return out, False, autres


def _dossier(racine: Path) -> tuple[list[dict], bool, bool]:
    fichiers, court, autres = _fichiers(racine)
    par: dict[Path, list[Path]] = {}
    for f in fichiers:
        par.setdefault(f.parent, []).append(f)
    out = []
    for fs in par.values():
        proj = [f for f in fs if "mmproj" in f.name.lower()]
        modeles = []
        for f in fs:
            sp = SPLIT_RE.search(f.name)
            premiere = split_parts(f)[0]
            if f in proj or hub.AUX_RE.search(f.name.lower()) or (sp and sp[1] != "00001" and premiere in fs):
                continue
            if premiere not in modeles:
                modeles.append(premiere)
        familles = {_famille(f) for f in modeles}
        for f in modeles:
            # projecteur vision : celui du même modèle ; dans un dossier qui mélange les modèles, son nom doit le dire
            miens = proj if len(familles) == 1 else [x for x in proj if _famille(f) in x.name.lower()]
            choisi = hub.pick_mmproj([{"path": x.name, "p": x} for x in miens])
            out.append(decrire(f, choisi and choisi["p"]))
            if len(out) >= MAX_MODELES:
                return out, True, autres
    return out, court, autres


def _avis(d: dict, state: dict, hw: dict | None = None, moteurs: dict | None = None) -> tuple[str | None, dict | None]:
    """(raison de refus, avis pour cette machine)."""
    from .models import as_candidate
    from .optimizer import make_plan
    if d["raison"]:
        return d["raison"], None
    moteurs = {} if moteurs is None else moteurs
    if d["arch"] not in moteurs:
        moteurs[d["arch"]] = hub.arch_support(state, d["arch"])["status"]
    if moteurs[d["arch"]] in ("update", "unsupported"):
        return "moteur" if moteurs[d["arch"]] == "update" else "architecture", None
    try:
        p = make_plan(hw or hub.engine_hw(state), goal=state.get("goal", "balanced"), models=[as_candidate(d)])
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        return "memoire", None
    return ("memoire", None) if p.get("error") else (None, {"mode": p["mode"], "tps": round(p["estimates"]["tps"], 1), "ctx": p["ctx"]})


def chercher(chemin: str, state: dict) -> dict:
    """Modèles GGUF d'un dossier, avec un avis pour cette machine."""
    from .workspace import _interdit
    try:
        racine = Path(chemin or "").expanduser().resolve(strict=True)
    except (OSError, ValueError, RuntimeError):
        raise LocalError("Ce dossier est introuvable.")
    if not chemin or not racine.is_dir():
        raise LocalError("Ce dossier est introuvable.")
    if _interdit(racine):
        raise LocalError("Ce dossier est réservé au système ou à Seydam : choisis celui où sont tes modèles.")
    if (racine / "manifests").is_dir() and (racine / "blobs").is_dir():
        trouves, court, autres = _ollama(racine), False, False
    else:
        trouves, court, autres = _dossier(racine)
    la = {os.path.normcase(os.path.abspath(m["path"])) for m in state.get("models") or [] if m.get("path")}
    hw, moteurs, out = hub.engine_hw(state), {}, []
    _vus.clear()
    for d in trouves:
        cle = hashlib.sha256(f"{d['path']}|{d['name']}".encode()).hexdigest()[:20]
        v = {"cle": cle, **{k: d.get(k) for k in ("name", "quant", "fileBytes", "raison", "vision")}, "fichier": Path(d["path"]).name,
             "dossier": str(Path(d["path"]).parent), "installe": os.path.normcase(d["path"]) in la, "avis": None}
        v["raison"], v["avis"] = _avis(d, state, hw, moteurs)
        if not v["raison"]:
            _vus[cle] = d
        out.append(v)
    out.sort(key=lambda v: (bool(v["raison"]), v["name"].lower(), v["fileBytes"]))
    return {"path": str(racine), "modeles": out, "ecourtee": court, "autres": autres}


# ── Ajouter ──────────────────────────────────────────────────────────────────
def ajouter(state: dict, d: dict) -> dict:
    """Enregistre le modèle là où il est. Deux fichiers différents du même nom restent deux modèles."""
    from .models import _register
    if not Path(d["path"]).is_file():
        raise LocalError("Ce fichier n'est plus là : relance la recherche.")
    pareil = next((m for m in state["models"] if m["id"] == d["id"]), None)
    if pareil and os.path.normcase(pareil.get("path") or "") != os.path.normcase(d["path"]):
        mid = f"{d['id']}-{hashlib.sha256(d['path'].encode()).hexdigest()[:6]}"
        d = {**d, "id": mid, "meta": {**d["meta"], "id": mid}}
    return _register(state, {**{k: v for k, v in d.items() if k != "raison"}, "installed": time.time()})


def _tache(d: dict) -> dict:
    from .hub_web import _label, _srv

    def work(progress, j):
        from . import autopick
        from .__main__ import tune_installed
        s = config.load()
        e = ajouter(s, d)
        config.save(s)
        try:
            tune_installed(s, e, no_tune=True)      # plan, mesure du disque, choix du modèle par défaut et des rôles
        except Exception as ex:  # noqa: BLE001 - le modèle est ajouté ; le plan sera calculé au premier chargement
            s = config.load(); autopick.apply(s); config.save(s)
            j["warning"] = str(ex)
        _label(j, f"{e['name']} installé")
        j["model"] = e["id"]
    return _srv().job("model", f"Ajout de {d['name']}", work)


@router.get("/api/models/locaux")
def locaux():
    """Emplacements connus, et si le moteur devra faire sa propre copie (moteur Linux sous Windows)."""
    return {"emplacements": emplacements(), "copie": bool((config.load().get("engine") or {}).get("wsl"))}


@router.post("/api/models/locaux/chercher")
async def locaux_chercher(req: Request):
    chemin = (await req.json()).get("path")
    try:
        return await run_in_threadpool(chercher, chemin if isinstance(chemin, str) else "", config.load())
    except LocalError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/api/models/locaux/ajouter")
async def locaux_ajouter(req: Request):
    d = _vus.get(str((await req.json()).get("cle")))
    if not d:
        raise HTTPException(404, "Ce fichier n'est plus là : relance la recherche.")

    return _tache(d)


# ── Envoyer un modèle depuis l'appareil qu'on a en main ──────────────────────
# Le navigateur envoie le fichier par morceaux. Chaque morceau est écrit tout de suite : une coupure ne fait pas recommencer, il suffit
# de rechoisir le même fichier. Les fichiers envoyés appartiennent à Seydam : retirer le modèle les supprime.
MORCEAU = 32 * 1024 * 1024
RESERVE = 2 * 1024 ** 3
ABANDON_S = 7 * 86400
_envoi_verrou = threading.Lock()


def _envois() -> Path:
    return P.models / "envois"


def _lot(lot: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{24}", lot or ""):
        raise LocalError("Cet envoi n'existe plus : recommence.")
    return _envois() / lot


def preparer_envoi(fichiers) -> dict:
    """Vérifie les noms et la place, puis dit où en est chaque fichier (reprise après une coupure)."""
    propres, vus = [], set()
    for f in fichiers if isinstance(fichiers, list) else []:
        nom = Path(str((f or {}).get("nom") or "").replace("\\", "/")).name if isinstance(f, dict) else ""
        taille, date = (f.get("taille"), f.get("date")) if nom else (0, 0)
        nom = re.sub(r'[<>:"|?*\x00-\x1f]', "_", nom).strip(" .")
        if not nom.lower().endswith(".gguf") or len(nom) > 180 or nom.lower() in vus:
            raise LocalError("Choisis un modèle au format GGUF (le nom du fichier finit par .gguf).")
        if not isinstance(taille, int) or isinstance(taille, bool) or not 0 < taille < 2 ** 42:
            raise LocalError("Ce fichier est vide.")
        vus.add(nom.lower())
        propres.append((nom, taille, str(date)[:20]))
    if not 0 < len(propres) <= 40:
        raise LocalError("Choisis un modèle au format GGUF (le nom du fichier finit par .gguf).")
    propres.sort()
    lot = hashlib.sha256(json.dumps(propres).encode()).hexdigest()[:24]
    d = _lot(lot)
    with _envoi_verrou:
        _menage(d)
        d.mkdir(parents=True, exist_ok=True)
        (d / "envoi.json").write_text(json.dumps([[n, t] for n, t, _ in propres], ensure_ascii=False), "utf-8")
        etat = [{"nom": n, "taille": t, "recu": _recu(d, n)} for n, t, _ in propres]
    if shutil.disk_usage(d).free < sum(x["taille"] - x["recu"] for x in etat) + RESERVE:
        if not any(x["recu"] for x in etat):
            shutil.rmtree(d, ignore_errors=True)
        raise LocalError("Pas assez de place sur le disque de l'ordinateur pour ce modèle.")
    return {"lot": lot, "fichiers": etat, "morceau": MORCEAU // 2}


def _menage(sauf: Path) -> None:
    """Envois commencés puis abandonnés depuis une semaine. Un lot fini n'a plus de fichier envoi.json."""
    for f in _envois().glob("*/envoi.json"):
        try:
            if f.parent != sauf and time.time() - max(x.stat().st_mtime for x in f.parent.iterdir()) > ABANDON_S:
                shutil.rmtree(f.parent, ignore_errors=True)
        except (OSError, ValueError):
            continue


def _recu(d: Path, nom: str) -> int:
    for f in (d / nom, d / (nom + ".part")):
        if f.is_file():
            return f.stat().st_size
    return 0


def _attendus(d: Path) -> dict[str, int]:
    try:
        return dict(json.loads((d / "envoi.json").read_text("utf-8")))
    except (OSError, ValueError):
        raise LocalError("Cet envoi n'existe plus : recommence.")


def ecrire_morceau(lot: str, nom: str, debut: int, octets: bytes) -> int:
    """Ajoute un morceau à sa place exacte et renvoie ce qui est reçu. Un morceau déjà écrit (réponse perdue) n'est pas écrit deux fois."""
    d = _lot(lot)
    with _envoi_verrou:
        taille = _attendus(d).get(nom)
        if taille is None:
            raise LocalError("Cet envoi n'existe plus : recommence.")
        la = _recu(d, nom)
        if debut != la or (d / nom).is_file():
            return la
        if debut == 0 and octets[:4] != b"GGUF":
            raise LocalError("Ce fichier n'est pas un modèle GGUF.")
        if la + len(octets) > taille:
            raise LocalError("Le fichier a changé pendant l'envoi : recommence.")
        part = d / (nom + ".part")
        with open(part, "ab") as f:
            f.write(octets)
        la += len(octets)
        if la == taille:
            part.replace(d / nom)
        return la


def finir_envoi(lot: str, state: dict) -> dict:
    """Tous les fichiers sont là : le modèle est lu et jugé comme un modèle trouvé sur l'ordinateur. Refusé, il est effacé."""
    d = _lot(lot)
    if any(_recu(d, n) != t or not (d / n).is_file() for n, t in _attendus(d).items()):
        raise LocalError("L'envoi n'est pas terminé.")
    trouves, _, _ = _dossier(d)
    if not trouves:
        shutil.rmtree(d, ignore_errors=True)
        raise LocalError("Ce fichier n'est pas un modèle de conversation.")
    raison, _ = _avis(trouves[0], state)
    if raison or len(trouves) > 1:
        if raison not in ("incomplet", "moteur"):      # ceux-là peuvent encore servir : une partie manque, ou le moteur va être mis à jour
            shutil.rmtree(d, ignore_errors=True)
        raise LocalError(REFUS.get(raison, "Envoie un seul modèle à la fois."))
    (d / "envoi.json").unlink(missing_ok=True)
    return trouves[0]


REFUS = {"incomplet": "Il manque une partie du modèle : choisis tous ses fichiers ensemble.", "illisible": "Ce fichier est abîmé ou illisible.", "annexe": "Ce fichier n'est pas un modèle de conversation.",
         "memoire": "Ce modèle est trop gros pour la mémoire de l'ordinateur où tourne Seydam.", "moteur": "Ce modèle demande un moteur plus récent : mets-le à jour, puis renvoie le même fichier (l'envoi ne recommencera pas).",
         "architecture": "Ce modèle n'est pas encore pris en charge par le moteur."}


@router.post("/api/models/locaux/envoi")
async def envoi_preparer(req: Request):
    try:
        return await run_in_threadpool(preparer_envoi, (await req.json()).get("fichiers"))
    except LocalError as e:
        raise HTTPException(400, str(e)) from e


@router.put("/api/models/locaux/envoi/{lot}")
async def envoi_morceau(lot: str, req: Request, nom: str, debut: int):
    blocs, n = [], 0
    async for b in req.stream():
        n += len(b)
        if n > MORCEAU:
            raise HTTPException(413, "Morceau trop gros.")
        blocs.append(b)
    try:
        return {"recu": await run_in_threadpool(ecrire_morceau, lot, nom, debut, b"".join(blocs))}
    except LocalError as e:
        raise HTTPException(400, str(e)) from e
    except OSError as e:
        raise HTTPException(507, "Pas assez de place sur le disque de l'ordinateur pour ce modèle.") from e


@router.post("/api/models/locaux/envoi/{lot}/fin")
async def envoi_fin(lot: str):
    try:
        return _tache(await run_in_threadpool(finir_envoi, lot, config.load()))
    except LocalError as e:
        raise HTTPException(400, str(e)) from e


@router.delete("/api/models/locaux/envoi/{lot}")
def envoi_annuler(lot: str):
    try:
        d = _lot(lot)
    except LocalError as e:
        raise HTTPException(400, str(e)) from e
    with _envoi_verrou:
        if (d / "envoi.json").is_file():       # un modèle déjà ajouté ne s'efface pas par ici
            shutil.rmtree(d, ignore_errors=True)
    return {"ok": True}
