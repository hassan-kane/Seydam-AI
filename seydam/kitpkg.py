"""Kits : paquets installables « .seydamkit » (export, import avec aperçu et accord, désinstallation propre).

Format (version 1) : une archive zip contenant
- ``manifest.json`` : {"format": "seydamkit", "formatVersion": 1, "id": "editeur.nom-du-kit", "name", "version" (x.y.z),
  "description", "author", "license", "homepage", "created", "contents": {...}, "files": {chemin: sha256}}
  « contents » : "apps" (version 2 : [{id, name, description}], une page HTML autonome dans apps/ID/index.html), "skills" (fichiers skills/*.json), "collections" ([{id, name, description, files: [chemins]}]),
  "zim" (références de paquets Kiwix : name, flavour, title, url, size, sha256 — jamais le .zim lui-même),
  "capabilities" (réglage des capacités proposé, ou null), "mcp" ([{name, kind, entry, secrets: [noms]}] — sans valeur secrète).
- ``signature.json`` (facultatif) : signature Ed25519 de l'empreinte du manifeste :
  {"algorithm": "ed25519", "publicKey": base64, "keyFingerprint": sha256(clé publique), "signature": base64}.

Empreinte du kit = SHA-256 du manifeste ; chaque fichier est vérifié contre l'empreinte listée dans « files ».
Un kit modifié après signature est refusé ; un kit non signé reste installable, avec un avertissement.

Préparation de la boutique : ``catalog_entry`` donne la fiche qu'un index de boutique publierait (id, version, empreinte,
éditeur, contenu, taille), et les clés d'éditeurs de confiance sont rangées dans kits-trust.json.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path

from . import fichiers
from . import config, knowledge, skills
from .config import P

FORMAT = "seydamkit"
FORMAT_VERSION = 2          # 2 : applications ; un kit sans application reste en version 1, lisible par un ancien Seydam
MAX_APP, MAX_APPS = 2 << 20, 8
EXT = ".seydamkit"
MAX_TOTAL = 200 * 1024 * 1024
MAX_FILES = 2000
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
VER_RE = re.compile(r"^\d+\.\d+\.\d+([.-][0-9A-Za-z.-]+)?$")
PATH_RE = re.compile(r"^(manifest\.json|signature\.json|skills/[A-Za-z0-9_.-]+\.json|apps/[a-z0-9-]{1,40}/index\.html|collections/[A-Za-z0-9_-]+/[^/\\:*?\"<>|]+)$")


class KitError(Exception):
    pass


def _installed_file() -> Path:
    return P.home / "kits-installed.json"


def _staging() -> Path:
    return P.home / "kits" / "attente"


def _apps() -> Path:
    return P.home / "kits" / "apps"


def lire_app(a: dict) -> bytes:
    return (_apps() / a["dossier"] / f"{a['id']}.html").read_bytes()


def _keys() -> Path:
    return P.home / "keys"


def installed() -> list[dict]:
    try:
        return fichiers.lire_json(_installed_file())
    except (OSError, ValueError):
        return []


def _save_installed(items: list[dict]) -> None:
    P.home.mkdir(parents=True, exist_ok=True)
    fichiers.ecrire(_installed_file(), json.dumps(items, ensure_ascii=False, indent=1))


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def pretty_fp(h: str) -> str:
    return " ".join(h[i:i + 4].upper() for i in range(0, min(len(h), 32), 4))


# ── Clés de signature ─────────────────────────────────────────────────────────
def _private_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    f = _keys() / "kits-ed25519.pem"
    if f.exists():
        return serialization.load_pem_private_key(f.read_bytes(), None)
    k = Ed25519PrivateKey.generate()
    _keys().mkdir(parents=True, exist_ok=True)
    f.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    return k


def _pub_raw(k) -> bytes:
    from cryptography.hazmat.primitives import serialization
    return k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def own_fingerprint() -> str:
    return sha256(_pub_raw(_private_key()))


def trusted() -> set[str]:
    try:
        t = set(json.loads((P.home / "kits-trust.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        t = set()
    return t | {own_fingerprint()}


def trust(fp: str) -> None:
    t = trusted() - {own_fingerprint()} | {fp}
    (P.home / "kits-trust.json").write_text(json.dumps(sorted(t)), encoding="utf-8")


def sign(manifest_bytes: bytes) -> dict:
    k = _private_key()
    pub = _pub_raw(k)
    return {"algorithm": "ed25519", "publicKey": base64.b64encode(pub).decode(), "keyFingerprint": sha256(pub),
            "signature": base64.b64encode(k.sign(hashlib.sha256(manifest_bytes).digest())).decode()}


def check_signature(manifest_bytes: bytes, sig: dict | None) -> dict:
    if not sig:
        return {"status": "non signé", "trusted": False}
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        pub = base64.b64decode(sig["publicKey"])
        if sig.get("algorithm") != "ed25519" or sha256(pub) != sig.get("keyFingerprint"):
            raise ValueError
        Ed25519PublicKey.from_public_bytes(pub).verify(base64.b64decode(sig["signature"]), hashlib.sha256(manifest_bytes).digest())
    except Exception:  # noqa: BLE001
        return {"status": "invalide", "trusted": False}
    fp = sig["keyFingerprint"]
    return {"status": "signé", "keyFingerprint": fp, "keyPretty": pretty_fp(fp), "trusted": fp in trusted(), "own": fp == own_fingerprint()}


# ── Export ────────────────────────────────────────────────────────────────────
def _skill_export(s: dict) -> dict:
    keep = ("name", "slug", "description", "instructions", "examples", "tools", "sources", "tests", "auto", "icon")
    return {k: s.get(k) for k in keep}


def export(meta: dict, skill_ids: list[str], coll_ids: list[str], zim_ids: list[str], capabilities: bool, mcp_names: list[str],
           user=None, signed: bool = True, apps: list[dict] | None = None) -> tuple[str, bytes]:
    """Construit le kit ; renvoie (nom de fichier, octets). Les secrets des outils connectés ne sont jamais exportés."""
    kid = (meta.get("id") or "").strip().lower() or "perso." + skills.slugify(meta.get("name") or "kit")
    if not ID_RE.match(kid):
        raise KitError("Identifiant de kit invalide (minuscules, chiffres, points et tirets).")
    version = (meta.get("version") or "1.0.0").strip()
    if not VER_RE.match(version):
        raise KitError("Version invalide : utilise la forme 1.0.0.")
    name = (meta.get("name") or "").strip()[:80]
    if not name:
        raise KitError("Donne un nom au kit.")
    files: dict[str, bytes] = {}
    contents = {"skills": [], "collections": [], "zim": [], "capabilities": None, "mcp": []}
    coll_map = {}
    for cid in coll_ids:
        c = knowledge.get_collection(cid)
        if not c or (user is not None and not knowledge.can(c, user)):
            raise KitError("Collection introuvable.")
        entry = {"id": cid, "name": c["name"], "description": c.get("description", ""), "files": []}
        for f in knowledge.collection_files(cid):
            p = f"collections/{cid}/{f['name']}"
            files[p] = (knowledge.coll_dir(cid) / f["name"]).read_bytes()
            entry["files"].append(p)
        contents["collections"].append(entry)
        coll_map[f"collection:{cid}"] = f"collection:{cid}"
    pk = knowledge.load()["packages"]
    for pid in zim_ids:
        p = pk.get(pid)
        if not p:
            raise KitError("Paquet .zim introuvable.")
        contents["zim"].append({"id": pid, "name": p.get("name"), "flavour": p.get("flavour"), "title": p["title"], "lang": p.get("lang"),
                                "url": p.get("url"), "size": p.get("size"), "sha256": p.get("sha256")})
    for sid in skill_ids:
        s = skills.get(sid)
        if not s or (user is not None and not knowledge.can(s, user)):
            raise KitError("Compétence introuvable.")
        d = _skill_export(s)
        # une source qui ne voyage pas avec le kit est retirée (la bibliothèque personnelle n'est jamais exportée)
        d["sources"] = [r for r in d["sources"] if r in coll_map or (r.startswith("zim:") and r[4:] in zim_ids)]
        p = f"skills/{s['slug']}.json"
        files[p] = json.dumps(d, ensure_ascii=False, indent=1).encode()
        contents["skills"].append(p)
    if capabilities:
        contents["capabilities"] = {"kits": config.load()["kits"]}
    if mcp_names:
        from . import mcp
        cfg = mcp.load_config()
        for n in mcp_names:
            kind = "mcp" if n in cfg["mcpServers"] else "openapi" if n in cfg["openapi"] else None
            if not kind:
                raise KitError(f"Outil connecté introuvable : {n}")
            e = dict(cfg["mcpServers" if kind == "mcp" else "openapi"][n])
            secrets = sorted({*(e.get("env") or {}), *(e.get("headers") or {})})
            e.pop("env", None); e.pop("headers", None); e.pop("disabledTools", None); e["approval"] = "ask"
            if kind == "openapi":
                spec = mcp._specs_dir() / f"{n}.json"
                if spec.exists():
                    e["spec"] = spec.read_text(encoding="utf-8")
            contents["mcp"].append({"name": n, "kind": kind, "entry": e, "secrets": secrets})
    for a in apps or []:
        aid = skills.slugify(str(a.get("name") or "")).replace("_", "-")[:40] or "application"
        html = str(a.get("html") or "").encode("utf-8")
        if not html.strip() or len(html) > MAX_APP or len(apps) > MAX_APPS or f"apps/{aid}/index.html" in files:
            raise KitError("Application vide, trop lourde (2 Mo au plus) ou en double.")
        files[f"apps/{aid}/index.html"] = html
        contents.setdefault("apps", []).append({"id": aid, "name": str(a["name"]).strip()[:80], "description": str(a.get("description") or "").strip()[:400]})
    manifest = {"format": FORMAT, "formatVersion": 2 if apps else 1, "id": kid, "name": name, "version": version,
                "description": (meta.get("description") or "").strip()[:1000], "author": (meta.get("author") or "").strip()[:120],
                "license": (meta.get("license") or "").strip()[:60], "homepage": (meta.get("homepage") or "").strip()[:300],
                "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "seydam": __import__("seydam").__version__,
                "contents": contents, "files": {p: sha256(b) for p, b in files.items()}}
    mb = json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", mb)
        if signed:
            z.writestr("signature.json", json.dumps(sign(mb), indent=1))
        for p, b in files.items():
            z.writestr(p, b)
    return f"{kid}-{version}{EXT}", buf.getvalue()


# ── Lecture et vérification ───────────────────────────────────────────────────
def read(data: bytes) -> dict:
    """Ouvre un kit, vérifie sa structure, ses empreintes et sa signature. Ne crée ni n'exécute rien."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise KitError("Ce fichier n'est pas un kit Seydam (archive illisible).") from e
    infos = z.infolist()
    if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_TOTAL:
        raise KitError("Kit trop volumineux.")
    names = set()
    for i in infos:
        n = i.filename
        if i.is_dir():
            continue
        if n.startswith(("/", "\\")) or ".." in n.split("/") or ":" in n or not PATH_RE.match(n):
            raise KitError(f"Chemin interdit dans le kit : {n}")
        names.add(n)
    if "manifest.json" not in names:
        raise KitError("Kit sans manifeste (manifest.json).")
    mb = z.read("manifest.json")
    try:
        m = json.loads(mb)
    except ValueError as e:
        raise KitError("Manifeste illisible.") from e
    if m.get("format") != FORMAT:
        raise KitError("Ce fichier n'est pas un kit Seydam.")
    if not isinstance(m.get("formatVersion"), int) or m["formatVersion"] > FORMAT_VERSION:
        raise KitError("Ce kit demande une version plus récente de Seydam AI.")
    if not ID_RE.match(str(m.get("id") or "")) or not VER_RE.match(str(m.get("version") or "")) or not m.get("name"):
        raise KitError("Manifeste incomplet (id, nom ou version).")
    listed = m.get("files") or {}
    extra = names - set(listed) - {"manifest.json", "signature.json"}
    if extra:
        raise KitError("Fichier non déclaré dans le manifeste : " + sorted(extra)[0])
    for p, h in listed.items():
        if p not in names:
            raise KitError(f"Fichier manquant : {p}")
        if sha256(z.read(p)) != h:
            raise KitError(f"Empreinte incorrecte pour {p} : le kit a été modifié.")
    sig = None
    if "signature.json" in names:
        try:
            sig = json.loads(z.read("signature.json"))
        except ValueError:
            sig = {"invalid": True}
    s = check_signature(mb, sig)
    if s["status"] == "invalide":
        raise KitError("Signature invalide : le kit a été modifié après sa signature, ou elle est abîmée. Installation refusée.")
    c = m.get("contents") or {}
    skill_data = []
    for p in c.get("skills") or []:
        if p not in listed:
            raise KitError(f"Compétence non déclarée : {p}")
        try:
            skill_data.append(skills.validate(json.loads(z.read(p))))
        except (ValueError, skills.SkillError) as e:
            raise KitError(f"Compétence invalide ({p}) : {e}") from e
    colls = []
    for col in c.get("collections") or []:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", str(col.get("id") or "")):
            raise KitError("Collection mal formée.")
        fs = [p for p in col.get("files") or [] if p in listed and p.startswith(f"collections/{col['id']}/")]
        colls.append({"id": col["id"], "name": str(col.get("name") or col["id"])[:80], "description": str(col.get("description") or "")[:400],
                      "files": fs, "bytes": sum(z.getinfo(p).file_size for p in fs)})
    zims = [{k: x.get(k) for k in ("id", "name", "flavour", "title", "lang", "url", "size", "sha256")} for x in c.get("zim") or []]
    for x in zims:
        if x.get("url") and not re.match(r"^https://", str(x["url"])):
            raise KitError("Les paquets .zim d'un kit doivent être téléchargés en HTTPS.")
    mcps = []
    for x in c.get("mcp") or []:
        if x.get("kind") not in ("mcp", "openapi") or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", str(x.get("name") or "")):
            raise KitError("Outil connecté mal formé.")
        mcps.append({"name": x["name"], "kind": x["kind"], "entry": _clean_entry(x["kind"], x.get("entry")),
                     "secrets": [str(s) for s in x.get("secrets") or [] if re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", str(s))]})
    caps = (c.get("capabilities") or {}).get("kits")
    if caps is not None:
        caps = {k: bool(v) for k, v in caps.items() if k in config.DEFAULT_KITS}
    apps = []
    for a in c.get("apps") or []:
        p = f"apps/{a.get('id')}/index.html" if isinstance(a, dict) else ""
        if m["formatVersion"] < 2 or p not in listed or z.getinfo(p).file_size > MAX_APP or len(apps) >= MAX_APPS or p in {x["chemin"] for x in apps}:
            raise KitError("Application mal formée.")
        try:
            z.read(p).decode("utf-8")
        except UnicodeDecodeError as e:
            raise KitError("Application mal formée.") from e
        apps.append({"id": a["id"], "name": str(a.get("name") or a["id"])[:80], "description": str(a.get("description") or "")[:400], "chemin": p})
    if {p for p in listed if p.startswith("apps/")} != {x["chemin"] for x in apps}:
        raise KitError("Application mal formée.")
    return {"manifest": m, "fingerprint": sha256(mb), "signature": s, "apps": apps, "skills": skill_data, "collections": colls, "zim": zims,
            "mcp": mcps, "capabilities": caps, "zip": z}


# Champs qu'un kit peut fournir pour un outil connecté. Le reste (variables d'environnement avec valeurs, dossier de
# travail, niveau d'accord, outils désactivés) est ignoré : l'aperçu montre exactement ce qui sera lancé.
MCP_KEYS = {"mcp": ("command", "args", "url", "type"), "openapi": ("baseUrl", "spec")}


def _clean_entry(kind: str, e) -> dict:
    e = e if isinstance(e, dict) else {}
    out = {k: e[k] for k in MCP_KEYS[kind] if k in e}
    if "args" in out and not isinstance(out["args"], list):
        raise KitError("Outil connecté mal formé (args).")
    return out


def _command_line(x: dict) -> str:
    e = x["entry"]
    if x["kind"] == "openapi":
        return "API " + (e.get("baseUrl") or e.get("url") or "")
    if e.get("url"):
        return e["url"]
    return " ".join([str(e.get("command") or ""), *[str(a) for a in e.get("args") or []]]).strip()


def _valide(data: bytes) -> bool:
    """Ce fichier exact figure-t-il au catalogue signé de l'équipe ?"""
    from . import plugins
    return plugins.fiche(data) is not None


def _apps_permises(k: dict, valide: bool) -> bool:
    """Une application s'installe si l'équipe l'a validée, ou si elle a été faite sur ce Seydam même (pour l'essayer avant de la proposer)."""
    return valide or bool(k["signature"].get("own"))


def preview(data: bytes, user) -> dict:
    """Aperçu avant installation : contenu, risques, ce qui demande un accord. Le kit est mis en attente (jeton)."""
    k = read(data)
    m = k["manifest"]
    _staging().mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    (_staging() / f"{token}{EXT}").write_bytes(data)
    for f in _staging().glob(f"*{EXT}"):  # attentes abandonnées depuis plus d'un jour
        if time.time() - f.stat().st_mtime > 86400:
            f.unlink(missing_ok=True)
    cur = config.load()["kits"]
    have_slugs = {s["slug"] for s in skills.visible(user) if knowledge.can(s, user, "edit")}
    have_pk = {(p.get("name"), p.get("flavour") or "") for p in knowledge.load()["packages"].values()}
    prev = next((i for i in installed() if i["id"] == m["id"]), None)
    risks = []
    valide = _valide(data)
    if k["apps"] and not _apps_permises(k, valide):
        risks.append("Ce kit contient des applications que l'équipe de Seydam n'a pas validées : il ne peut pas être installé.")
    if valide:
        pass
    elif k["signature"]["status"] == "non signé":
        risks.append("Kit non signé : son origine ne peut pas être vérifiée.")
    elif not k["signature"]["trusted"]:
        risks.append("Signé par un éditeur que tu n'as pas encore marqué comme de confiance.")
    if k["mcp"]:
        risks.append("Ce kit ajoute des outils connectés qui lancent des programmes ou appellent des services : ils ne seront ajoutés que si tu les coches.")
    caps_diff = [{"id": n, "from": cur.get(n, False), "to": v} for n, v in (k["capabilities"] or {}).items() if cur.get(n, False) != v]
    if caps_diff:
        risks.append("Ce kit propose de changer les capacités activées.")
    return {
        "token": token, "valide": valide, "refuse": bool(k["apps"]) and not _apps_permises(k, valide),
        "apps": [{x: a[x] for x in ("id", "name", "description")} for a in k["apps"]], "id": m["id"], "name": m["name"], "version": m["version"], "description": m.get("description", ""),
        "author": m.get("author", ""), "license": m.get("license", ""), "homepage": m.get("homepage", ""), "created": m.get("created"),
        "fingerprint": k["fingerprint"], "fingerprintPretty": pretty_fp(k["fingerprint"]), "signature": k["signature"],
        "previous": prev and {"version": prev["version"], "installed": prev["installed"]},
        "skills": [{"name": s["name"], "slug": s["slug"], "description": s["description"], "tools": s["tools"], "tests": len(s["tests"]),
                    "examples": len(s["examples"]), "conflict": s["slug"] in have_slugs and not prev} for s in k["skills"]],
        "collections": [{"id": c["id"], "name": c["name"], "files": len(c["files"]), "bytes": c["bytes"]} for c in k["collections"]],
        "zim": [{**z, "installed": (z.get("name"), z.get("flavour") or "") in have_pk} for z in k["zim"]],
        "capabilities": k["capabilities"] and caps_diff,
        "mcp": [{"name": x["name"], "kind": x["kind"], "run": _command_line(x), "secrets": x["secrets"]} for x in k["mcp"]],
        "needsAdmin": bool(k["mcp"] or caps_diff or k["zim"]), "risks": risks,
    }


def install(token: str, consent: dict, user, owner: str | None, is_admin: bool, host: bool) -> dict:
    """Installe un kit mis en attente. « consent » : {accept: true, mcp: [noms cochés], capabilities: bool, zim: [ids cochés]}.
    Rien qui s'exécute (outils connectés) n'est ajouté sans être coché ; réglages et paquets demandent un administrateur."""
    if not re.fullmatch(r"[a-f0-9]{32}", token or ""):
        raise KitError("Jeton invalide.")
    f = _staging() / f"{token}{EXT}"
    if not f.exists():
        raise KitError("Aperçu expiré : importe de nouveau le fichier.")
    if not consent.get("accept"):
        raise KitError("L'installation demande ton accord explicite.")
    data = f.read_bytes()
    k = read(data)
    m, valide = k["manifest"], _valide(data)
    if k["apps"] and not _apps_permises(k, valide):
        raise KitError("Ce kit contient des applications que l'équipe de Seydam n'a pas validées : il ne peut pas être installé.")
    deja = next((i for i in installed() if i["id"] == m["id"]), None)
    if deja and not is_admin and deja.get("owner") != owner:
        raise KitError("Ce kit est déjà installé par un autre compte : demande à un administrateur.")
    want_mcp = [x for x in k["mcp"] if x["name"] in set(consent.get("mcp") or [])]
    want_zim = [x for x in k["zim"] if (x.get("id") or x.get("name")) in set(consent.get("zim") or [])]
    want_caps = bool(consent.get("capabilities")) and k["capabilities"] is not None
    if (want_mcp or want_zim or want_caps) and not is_admin:
        raise KitError("Les outils connectés, les capacités et les paquets d'encyclopédie d'un kit ne peuvent être installés que par un administrateur.")
    if want_mcp and not host:
        raise KitError("Les outils connectés demandent l'accès à la machine hôte.")
    # Mise à jour : la nouvelle version est installée d'abord, l'ancienne n'est retirée qu'une fois la nouvelle en place.
    # Si l'installation échoue, seule la nouvelle est défaite et l'ancienne reste intacte.
    prev = next((i for i in installed() if i["id"] == m["id"]), None)
    prev_mcp = {(x["kind"], x["name"]) for x in (prev["items"]["mcp"] if prev else [])}
    kept_mcp: set[tuple[str, str]] = set()
    rec = {"id": m["id"], "name": m["name"], "version": m["version"], "fingerprint": k["fingerprint"], "signature": k["signature"]["status"],
           "keyFingerprint": k["signature"].get("keyFingerprint"), "owner": owner, "installed": time.time(), "author": m.get("author", ""),
           "description": m.get("description", ""), "valide": valide,
           "items": {"apps": [], "skills": [], "collections": [], "mcp": [], "zim": [], "zimPending": [], "capabilitiesBefore": None}}
    try:
        if k["apps"]:
            ici = uuid.uuid4().hex
            rec["items"]["apps"] = [{"id": a["id"], "name": a["name"], "description": a["description"], "dossier": ici} for a in k["apps"]]
            (_apps() / ici).mkdir(parents=True)
            for a in k["apps"]:
                (_apps() / ici / f"{a['id']}.html").write_bytes(k["zip"].read(a["chemin"]))
        partage = {"visibility": "tous"} if valide and is_admin else {}          # choisi par un administrateur, validé par l'équipe : pour tous les comptes
        idmap = {}
        for c in k["collections"]:
            new = knowledge.create_collection({"name": c["name"], "description": c["description"], **partage}, owner, kit=m["id"])
            idmap[f"collection:{c['id']}"] = f"collection:{new['id']}"
            for p in c["files"]:
                knowledge.add_file(new["id"], p.rsplit("/", 1)[-1], k["zip"].read(p))
            rec["items"]["collections"].append(new["id"])
        zim_ids = {}
        for z in k["zim"]:
            have = next((p for p in knowledge.load()["packages"].values() if p.get("name") == z.get("name") and (p.get("flavour") or "") == (z.get("flavour") or "")), None)
            if have:
                zim_ids[f"zim:{z.get('id')}"] = f"zim:{have['id']}"
            elif z in want_zim:
                rec["items"]["zimPending"].append(z)
        for s in k["skills"]:
            s = {**s, **partage, "sources": [idmap.get(r) or zim_ids.get(r) or r for r in s["sources"]]}
            rec["items"]["skills"].append(skills.create(s, owner, kit=m["id"])["id"])
        if want_mcp:
            from . import mcp
            for x in want_mcp:
                e = {**x["entry"], "approval": "ask"}  # un outil venu d'un kit demande toujours l'accord avant d'agir
                if x["secrets"]:
                    e["env" if x["kind"] == "mcp" and not e.get("url") else "headers"] = {s: "" for s in x["secrets"]}
                base = mcp.safe_name(x["name"])
                if (x["kind"], base) in prev_mcp:  # même outil que l'ancienne version : on le garde tel que l'utilisateur l'a réglé (secrets compris)
                    kept_mcp.add((x["kind"], base))
                    rec["items"]["mcp"].append({"name": base, "kind": x["kind"]})
                    continue
                taken = set(mcp.load_config()["mcpServers" if x["kind"] == "mcp" else "openapi"])
                name, n = base, 2
                while name in taken:  # ne jamais remplacer une source déjà configurée
                    name = f"{mcp.safe_name(x['name'])[:28]}-{n}"; n += 1
                name = mcp.save_server(name, e, x["kind"])
                rec["items"]["mcp"].append({"name": name, "kind": x["kind"]})
        if want_caps:
            st = config.load()
            rec["items"]["capabilitiesBefore"] = dict(st["kits"])
            st["kits"] = {kk: bool(k["capabilities"].get(kk, st["kits"].get(kk, False))) for kk in config.DEFAULT_KITS}
            st["kitPreset"] = next((n for n, v in config.PRESETS.items() if v == st["kits"]), "personnalise")
            config.save(st)
    except Exception:
        _rollback({**rec, "items": {**rec["items"], "mcp": [x for x in rec["items"]["mcp"] if (x["kind"], x["name"]) not in kept_mcp]}})
        raise
    if prev:  # la nouvelle version est en place : on retire ce qui reste de l'ancienne
        before = prev["items"].get("capabilitiesBefore")
        if want_caps and before is not None:
            rec["items"]["capabilitiesBefore"] = before  # « avant » = l'état d'origine, pas celui laissé par l'ancienne version
        _rollback({**prev, "items": {**prev["items"], "zim": [],
                                      "mcp": [x for x in prev["items"]["mcp"] if (x["kind"], x["name"]) not in kept_mcp],
                                      "capabilitiesBefore": None if want_caps else before}})
        rec["items"]["zim"] = sorted(set(rec["items"]["zim"]) | set(prev["items"].get("zim") or []))  # paquets déjà téléchargés : gardés
    items = [i for i in installed() if i["id"] != m["id"]] + [rec]
    _save_installed(items)
    f.unlink(missing_ok=True)
    return rec


def _rollback(rec: dict) -> None:
    for d in {a["dossier"] for a in rec["items"].get("apps") or []}:
        shutil.rmtree(_apps() / d, ignore_errors=True)
    for sid in rec["items"]["skills"]:
        try:
            skills.delete(sid)
        except skills.SkillError:
            pass
    for cid in rec["items"]["collections"]:
        try:
            knowledge.delete_collection(cid)
        except knowledge.KnowledgeError:
            pass
    if rec["items"]["mcp"]:
        from . import mcp
        for x in rec["items"]["mcp"]:
            mcp.remove_server(x["name"], x["kind"])
    if rec["items"].get("capabilitiesBefore") is not None:
        st = config.load(); st["kits"] = rec["items"]["capabilitiesBefore"]
        st["kitPreset"] = next((n for n, v in config.PRESETS.items() if v == st["kits"]), "personnalise")
        config.save(st)
    for pid in rec["items"].get("zim") or []:
        try:
            knowledge.remove_package(pid)
        except knowledge.KnowledgeError:
            pass


def uninstall(kid: str, delete_zim: bool = False) -> dict:
    """Retire tout ce que le kit a ajouté : compétences, collections (et leurs fichiers), outils connectés, réglage des
    capacités d'avant ; les paquets .zim téléchargés pour lui seulement si demandé (ils peuvent servir ailleurs)."""
    items = installed()
    rec = next((i for i in items if i["id"] == kid), None)
    if not rec:
        raise KitError("Kit non installé.")
    r = {**rec, "items": {**rec["items"], "zim": rec["items"]["zim"] if delete_zim else []}}
    _rollback(r)
    _save_installed([i for i in items if i["id"] != kid])
    return rec


def add_downloaded_zim(kid: str, ref_id: str | None, pid: str) -> None:
    """Paquet d'un kit téléchargé après l'installation : rattaché au kit, et ses compétences pointent vers lui."""
    items = installed()
    rec = next((i for i in items if i["id"] == kid), None)
    if not rec:
        return
    rec["items"]["zim"] = sorted(set(rec["items"]["zim"]) | {pid})
    rec["items"]["zimPending"] = [z for z in rec["items"]["zimPending"] if (z.get("id") or z.get("name")) != ref_id]
    _save_installed(items)
    if ref_id:
        for sid in rec["items"]["skills"]:
            s = skills.get(sid)
            if s and f"zim:{ref_id}" in s["sources"]:
                skills.update(sid, {"sources": [f"zim:{pid}" if r == f"zim:{ref_id}" else r for r in s["sources"]]})


def catalog_entry(data: bytes) -> dict:
    """Fiche qu'un index de boutique publierait pour ce kit (préparation : aucune boutique n'est interrogée)."""
    k = read(data)
    m = k["manifest"]
    return {"id": m["id"], "name": m["name"], "version": m["version"], "description": m.get("description", ""), "author": m.get("author", ""),
            "license": m.get("license", ""), "fingerprint": k["fingerprint"], "publisher": k["signature"].get("keyFingerprint"),
            "size": len(data), "formatVersion": m["formatVersion"],
            "contents": {"skills": len(k["skills"]), "collections": len(k["collections"]), "zim": [z.get("name") for z in k["zim"]],
                         "mcp": [x["name"] for x in k["mcp"]], "capabilities": k["capabilities"] is not None}}


def cleanup_staging() -> None:
    shutil.rmtree(_staging(), ignore_errors=True)
