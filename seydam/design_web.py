"""Routes de l'espace Design du Studio (voir design.py).

Stockage dans le projet : design/<nom>.design.json (document de toile, versionné par Git avec le projet),
historique des versions dans .seydam/design/<nom>/ (géré par Seydam, jamais par le modèle).
Garde-fous : dossier validé par workspace.validate_root, droits du projet (auth_web.check_project),
chemins confinés au projet, documents toujours validés par le schéma avant écriture.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from . import auth, auth_web, config, design, studio, workspace

router = APIRouter()
DIR = "design"
EXT = ".design.json"
MAX_VERSIONS = 80
SOLO_META = "seydam-design.json"
SOLO_ID = re.compile(r"^[a-f0-9]{10}$")


# ── Aides ─────────────────────────────────────────────────────────────────────
async def _body(req: Request) -> dict:
    try:
        b = await req.json()
    except ValueError as e:
        raise HTTPException(400, "JSON invalide") from e
    return b if isinstance(b, dict) else {}


def _project(b: dict, write: bool) -> tuple[Path, dict]:
    try:
        root = workspace.validate_root(b.get("path") or "")
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    meta = studio.load(root)
    if not meta:
        raise HTTPException(404, "Ce dossier n'est pas un projet du Studio.")
    auth_web.check_project(root, write=write)
    return root, meta


# ── Designs autonomes ─────────────────────────────────────────────────────────
# Un design peut vivre hors de tout projet : <données de Seydam>/designs/<id>/ a la même forme qu'un projet
# (design/<nom>.design.json, .seydam/design/<nom>/ pour les versions, exports/), plus seydam-design.json
# (nom, mode Projet / Libre, propriétaire, projet lié). Lier = une simple référence au dossier du projet :
# le design reste à un seul endroit, le projet le voit dans son onglet Design et « Transformer en code » écrit chez lui.
def solo_dir() -> Path:
    return config.P.home / "designs"


def _solo_meta(root: Path) -> dict | None:
    try:
        m = json.loads((root / SOLO_META).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) else None


def _solo_save(root: Path, meta: dict) -> None:
    meta["updated"] = time.time()
    _write(root / SOLO_META, json.dumps(meta, ensure_ascii=False, indent=1))


def _solo_visible(meta: dict) -> bool:
    oid, u = auth_web.owner_id(), auth_web.current()
    return not meta.get("owner") or not oid or meta["owner"] == oid or auth.can(u, "reglages.admin")


def _solo(sid) -> tuple[Path, dict]:
    if not isinstance(sid, str) or not SOLO_ID.match(sid):
        raise HTTPException(400, "Design invalide.")
    root = solo_dir() / sid
    meta = _solo_meta(root)
    if not meta or not _solo_visible(meta):
        raise HTTPException(404, "Design introuvable.")
    return root.resolve(), meta


def _same(a: str | Path, b: str | Path) -> bool:
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def _linked_project(meta: dict, write: bool) -> tuple[Path, dict] | tuple[None, None]:
    if not meta.get("project"):
        return None, None
    try:
        root = workspace.validate_root(meta["project"])
    except workspace.WorkspaceError as e:
        raise HTTPException(404, f"Projet lié introuvable : {e}") from e
    pmeta = studio.load(root)
    if not pmeta:
        raise HTTPException(404, "Le projet lié n'est plus un projet du Studio : délie le design ou lie-le à un autre projet.")
    auth_web.check_project(root, write=write)
    return root, pmeta


def a_des_designs(projet: Path) -> bool:
    """Le projet contient des designs, ou un design autonome lui est lié : son onglet Design a une raison d'être."""
    d = projet / DIR
    return (d.is_dir() and any(d.glob("*" + EXT))) or any(m.get("project") and _same(m["project"], projet) for _, m in _solos())


def _solo_summary(root: Path, meta: dict) -> dict:
    p = root / (meta.get("file") or "")
    s = _summary(root, p) if p.is_file() else {"file": meta.get("file"), "name": meta.get("name"), "frames": 0, "updated": meta.get("created", 0), "size": 0}
    proj = meta.get("project")
    pmeta = studio.load(proj) if proj and Path(proj).is_dir() else None
    return {**s, "id": root.name, "solo": True, "name": meta.get("name") or s["name"], "mode": meta.get("mode") or "libre",
            "preset": meta.get("preset"), "project": proj, "projectName": (pmeta or {}).get("name"), "broken": bool(proj and not pmeta)}


def _solos() -> list[tuple[Path, dict]]:
    d = solo_dir()
    out = []
    for r in (d.iterdir() if d.is_dir() else []):
        m = _solo_meta(r) if r.is_dir() and SOLO_ID.match(r.name) else None
        if m and _solo_visible(m):
            out.append((r.resolve(), m))
    return out


class _Ctx:
    """Où vit le design (droot) et où écrire le code (proot : le projet, ou le projet lié d'un design autonome)."""

    def __init__(self, b: dict, write: bool):
        self.solo, self.link_error = None, None
        if b.get("design"):
            self.droot, self.solo = _solo(b["design"])
            try:  # un lien cassé n'empêche pas d'ouvrir le design ; seules les actions sur le projet échouent
                self.proot, self.pmeta = _linked_project(self.solo, write=False)
            except HTTPException as e:
                self.proot, self.pmeta, self.link_error = None, None, e
            self.mode = self.solo.get("mode") or "libre"
        else:
            self.droot, self.pmeta = _project(b, write)
            self.proot, self.mode = self.droot, self.pmeta.get("mode", "projet")
        self.write = write

    def project(self, write: bool | None = None) -> tuple[Path, dict]:
        if self.link_error is not None:
            raise self.link_error
        if self.proot is None:
            raise HTTPException(400, "Ce design n'est lié à aucun projet : lie-le à un projet du Studio pour en faire le code.")
        if self.solo is not None:
            auth_web.check_project(self.proot, write=self.write if write is None else write)
        return self.proot, self.pmeta


def _inside(root: Path, rel: str, must_exist: bool = False) -> Path:
    rel = (rel or "").replace("\\", "/").strip().lstrip("/")
    if not rel or ".." in rel.split("/") or re.match(r"^[a-zA-Z]:", rel):
        raise HTTPException(400, "Chemin invalide.")
    p = (root / rel).resolve()
    if root not in p.parents:
        raise HTTPException(400, "Chemin hors du projet.")
    parts = p.relative_to(root).parts
    if ".git" in parts or ".seydam" in parts or "node_modules" in parts:
        raise HTTPException(400, "Dossier géré par Git ou par Seydam.")
    if must_exist and not p.is_file():
        raise HTTPException(404, f"Fichier introuvable : {rel}")
    return p


def _design_file(root: Path, file: str) -> Path:
    if not re.fullmatch(r"design/[\w.-]{1,80}\.design\.json", file or ""):
        raise HTTPException(400, "Fichier de design invalide.")
    return _inside(root, file)


def _write(p: Path, data: str | bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    os.replace(tmp, p)


def _load(p: Path) -> dict:
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise HTTPException(400, f"Design illisible : {e}") from e
    try:
        return design.validate(raw)[0]
    except design.DesignError as e:
        raise HTTPException(400, str(e)) from e


def _vdir(root: Path, file: str) -> Path:
    return root / ".seydam" / "design" / Path(file).name.removesuffix(EXT)


def _versions(root: Path, file: str) -> list[dict]:
    try:
        return json.loads((_vdir(root, file) / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _snapshot(root: Path, file: str, doc: dict, label: str) -> dict:
    d = _vdir(root, file)
    d.mkdir(parents=True, exist_ok=True)
    idx = _versions(root, file)
    vid = f"v{int(time.time() * 1000)}"
    _write(d / f"{vid}.json", json.dumps(doc, ensure_ascii=False))
    v = {"id": vid, "label": label[:120] or "Version", "ts": time.time(), "frames": len(doc["frames"]),
         "nodes": sum(1 for f in doc["frames"] for _ in design.walk(f["children"]))}
    idx.insert(0, v)
    for old in idx[MAX_VERSIONS:]:
        (d / f"{old['id']}.json").unlink(missing_ok=True)
    _write(d / "index.json", json.dumps(idx[:MAX_VERSIONS], ensure_ascii=False))
    return v


def _summary(root: Path, p: Path) -> dict:
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    frames = raw.get("frames") if isinstance(raw.get("frames"), list) else []
    return {"file": p.relative_to(root).as_posix(), "name": raw.get("name") or p.name, "mode": raw.get("mode") or "libre",
            "frames": len(frames), "updated": p.stat().st_mtime, "size": p.stat().st_size}


def _engine():
    from . import server
    if server.RT.info["status"] != "ready":
        raise HTTPException(503, "Le modèle n'est pas prêt : charge un modèle pour utiliser le design par l'IA.")
    return server


# ── Catalogue (formats, polices, icônes, métriques du texte) ──────────────────
@router.get("/api/design/meta")
def design_meta():
    return {"presets": design.PRESETS, "fonts": {k: {"stack": v[0], "factor": v[1]} for k, v in design.FONTS.items()},
            "icons": design.ICONS, "widths": design._W, "directions": [{"name": n, "text": t} for n, t in design.DIRECTIONS]}


# ── Documents ─────────────────────────────────────────────────────────────────
@router.post("/api/design/list")
async def design_list(req: Request):
    c = _Ctx(await _body(req), write=False)
    items, linked, free = [], [], []
    if c.solo is None:
        d = c.droot / DIR
        items = sorted((_summary(c.droot, p) for p in d.glob("*" + EXT)), key=lambda x: -x["updated"]) if d.is_dir() else []
        for r, m in await asyncio.to_thread(_solos):  # designs autonomes liés à ce projet (front-end), et ceux qu'on peut lier
            if m.get("project") and _same(m["project"], c.droot):
                linked.append(_solo_summary(r, m))
            elif not m.get("project"):
                free.append({"id": r.name, "name": m.get("name") or r.name})
        linked.sort(key=lambda x: -x["updated"])
    if c.proot is None:
        return {"designs": items, "linked": linked, "available": free, "html": [], "step": None, "codeDir": "maquettes"}
    root, meta = c.project(write=False)
    htmls = sorted(f["path"] for f in studio.tree(root) if not f["dir"] and f["path"].lower().endswith((".html", ".htm")))[:200]
    return {"designs": items, "linked": linked, "available": free, "html": htmls, "step": meta["step"],
            "codeDir": "maquettes" if meta["step"] not in ("construction", "livraison") else "pages"}


@router.post("/api/design/create")
async def design_create(req: Request):
    b = await _body(req)
    root, meta = _project(b, write=True)
    name = (b.get("name") or "Design").strip()[:80] or "Design"
    base, i = design.slug(name), 2
    p = root / DIR / f"{base}{EXT}"
    while p.exists():
        p, i = root / DIR / f"{base}-{i}{EXT}", i + 1
    doc = design.new_doc(name, b.get("preset") or "web", meta.get("mode", "projet"))  # le mode suit celui du projet du Studio
    if b.get("brief") and isinstance(b["brief"], dict):
        doc["project"]["brief"] = {k: str(v)[:2000] for k, v in b["brief"].items() if isinstance(k, str) and re.match(r"^\w{1,30}$", k)}
    _write(p, json.dumps(doc, ensure_ascii=False, indent=1))
    file = p.relative_to(root).as_posix()
    _snapshot(root, file, doc, "Création")
    return {"file": file, "doc": doc}


@router.post("/api/design/load")
async def design_load(req: Request):
    b = await _body(req)
    c = _Ctx(b, write=False)
    root = c.droot
    p = _design_file(root, b.get("file"))
    if not p.exists():
        raise HTTPException(404, "Design introuvable.")
    out = {"file": b["file"], "doc": await asyncio.to_thread(_load, p), "versions": _versions(root, b["file"])[:MAX_VERSIONS]}
    if c.solo is not None:
        out["solo"] = _solo_summary(root, c.solo)
    return out


@router.post("/api/design/save")
async def design_save(req: Request):
    b = await _body(req)
    root = _Ctx(b, write=True).droot
    p = _design_file(root, b.get("file"))
    try:
        doc, issues = await asyncio.to_thread(design.validate, b.get("doc"))
    except design.DesignError as e:
        raise HTTPException(400, str(e)) from e
    _write(p, json.dumps(doc, ensure_ascii=False, indent=1))
    v = _snapshot(root, b["file"], doc, str(b["version"])) if b.get("version") else None
    return {"ok": True, "issues": issues[:20], "version": v, "saved": time.time()}


@router.post("/api/design/delete")
async def design_delete(req: Request):
    b = await _body(req)
    root, _ = _project(b, write=True)
    p = _design_file(root, b.get("file"))
    ws = workspace.Workspace(str(root), "design")
    try:
        await asyncio.to_thread(ws.call, "delete_path", {"path": p.relative_to(root).as_posix()})
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@router.post("/api/design/versions")
async def design_versions(req: Request):
    b = await _body(req)
    root = _Ctx(b, write=False).droot
    _design_file(root, b.get("file"))
    return {"versions": _versions(root, b["file"])}


@router.post("/api/design/restore")
async def design_restore(req: Request):
    b = await _body(req)
    root = _Ctx(b, write=True).droot
    p = _design_file(root, b.get("file"))
    vid = b.get("id") or ""
    if not re.fullmatch(r"v\d{10,16}", vid):
        raise HTTPException(400, "Version invalide.")
    vf = _vdir(root, b["file"]) / f"{vid}.json"
    if not vf.exists():
        raise HTTPException(404, "Version introuvable.")
    if p.exists():
        _snapshot(root, b["file"], _load(p), "Avant retour à une version")
    doc = _load(vf)
    _write(p, json.dumps(doc, ensure_ascii=False, indent=1))
    label = next((v["label"] for v in _versions(root, b["file"]) if v["id"] == vid), vid)
    _snapshot(root, b["file"], doc, f"Retour à : {label}"[:120])
    return {"doc": doc, "versions": _versions(root, b["file"])}


# ── Design par l'IA ───────────────────────────────────────────────────────────
@router.post("/api/design/ai")
async def design_ai(req: Request):
    """action = generate (consigne → toile), piste (une proposition du mode projet, non appliquée) ou edit (retouche)."""
    b = await _body(req)
    dctx = _Ctx(b, write=True)
    mode = dctx.mode  # même choix que le Studio (ou celui du design autonome) : « Projet » (guidé) ou « Libre »
    prompt = (b.get("prompt") or "").strip()[:4000]
    if not prompt:
        raise HTTPException(400, "Décris ce que tu veux.")
    try:
        doc = design.validate(b.get("doc") or {})[0]
    except design.DesignError as e:
        raise HTTPException(400, str(e)) from e
    server = _engine()
    port = server.RT.ctx()  # modèle actif, local ou distant (providers.request)
    from . import gouvernance
    uid = auth_web.owner_id()  # gouvernance : l'étiquette du projet (ou du dossier du design) s'applique à l'envoi
    gouvernance.attacher(port, gouvernance.plus_stricte(gouvernance.defaut_utilisateur(uid), gouvernance.etiquette_espace(str(dctx.proot or dctx.droot))),
                         uid, "design")
    action = b.get("action") if b.get("action") in ("generate", "piste", "edit") else "generate"
    sel = [s for s in (b.get("selection") or []) if isinstance(s, str)][:200]
    history = []
    for m in (doc.get("chat") or [])[-6:]:  # mode libre : la conversation récente donne le fil
        history.append({"role": m["role"], "content": m["text"][:600]})
    frame = next((f for f in doc["frames"] if f["id"] == b.get("frame")), None) or (doc["frames"][0] if doc["frames"] else None)
    pre = design.PRESET.get(b.get("preset") or (frame or {}).get("preset") or "")
    w, h = (pre["w"], pre["h"]) if pre else ((frame["w"], frame["h"]) if frame else (1440, 1024))
    label = pre["label"] if pre else "format libre"
    assets: dict = {}
    if action == "edit":
        text, scope = design.edit_prompt(doc, prompt, sel, assets)
    else:
        text, scope = design.generate_prompt(prompt, w, h, label, doc["project"].get("brief") if mode == "projet" else None,
                                             b.get("direction")), "doc"
    busy = auth_web.busy_enter()
    server.ACTIVE["n"] += 1
    t0 = time.time()
    try:
        res, issues, tries = await asyncio.to_thread(design.ask, port, text, history if mode == "libre" else None)
    except design.DesignError as e:
        raise HTTPException(422, str(e)) from e
    except gouvernance.Refus as e:  # règle de sortie : message clair et traduit
        raise HTTPException(403, str(e)) from e
    except Exception as e:  # noqa: BLE001 — moteur injoignable, délai…
        raise HTTPException(502, f"Moteur injoignable : {e}") from e
    finally:
        server.ACTIVE["n"] -= 1
        server.ACTIVE["last"] = time.time()
        auth_web.busy_exit(busy)
    res = design.restore_assets(res, assets)
    if res.get("nodes") and action != "edit":  # éléments sans cadre : on les pose dans un cadre au format demandé
        res = {**res, "frames": [{"name": label, "w": w, "h": h, "children": res["nodes"]}]}
        res.pop("nodes")
    msg = (res.get("message") or "").strip()[:1000]
    out = {"message": msg, "issues": issues[:20], "tries": tries, "seconds": round(time.time() - t0, 1), "scope": scope}
    if action == "piste":
        frames = [f for f in design.validate({"frames": res.get("frames") or []})[0]["frames"]]
        for f in frames:
            f["x"], f["y"] = 0, 0
            if pre:
                f["preset"] = pre["id"]
        out["piste"] = {"name": b.get("name") or "Piste", "direction": (b.get("direction") or "")[:300], "message": msg, "frames": frames}
        return out
    if action == "generate" and frame and not frame["children"] and res.get("frames"):
        first = res["frames"][0]  # le cadre vide est rempli plutôt que d'en ajouter un à côté
        res["frames"][0] = {**first, "id": frame["id"], "x": frame["x"], "y": frame["y"], "preset": frame.get("preset"),
                            "w": first.get("w", frame["w"]), "h": first.get("h", frame["h"])}
    new_doc, changed = design.merge(doc, res, sel)
    out.update(doc=new_doc, changed=changed)
    return out


@router.post("/api/design/format")
async def design_format(req: Request):
    """{prompt} → le format que Seydam retient pour cette demande (quand la personne lui a laissé le choix)."""
    from . import gouvernance
    b = await _body(req)
    dctx = _Ctx(b, write=True)
    prompt = (b.get("prompt") or "").strip()[:4000]
    if not prompt:
        raise HTTPException(400, "Décris ce que tu veux.")
    server = _engine()
    port, uid = server.RT.ctx(), auth_web.owner_id()
    gouvernance.attacher(port, gouvernance.plus_stricte(gouvernance.defaut_utilisateur(uid), gouvernance.etiquette_espace(str(dctx.proot or dctx.droot))), uid, "design")
    busy = auth_web.busy_enter()
    server.ACTIVE["n"] += 1
    try:
        return await asyncio.to_thread(design.choisir_format, port, prompt)
    except gouvernance.Refus as e:
        raise HTTPException(403, str(e)) from e
    except Exception as e:  # noqa: BLE001 — moteur injoignable, délai…
        raise HTTPException(502, f"Moteur injoignable : {e}") from e
    finally:
        server.ACTIVE["n"] -= 1
        server.ACTIVE["last"] = time.time()
        auth_web.busy_exit(busy)


# ── Plusieurs écrans en une demande ───────────────────────────────────────────
@router.post("/api/design/ecrans")
async def design_ecrans(req: Request):
    """{prompt, preset} → liste d'écrans à relire ; avec {plan, i, modele} → l'écran i, dessiné et relié aux autres."""
    from . import ecrans, gouvernance
    b = await _body(req)
    dctx = _Ctx(b, write=True)
    prompt = (b.get("prompt") or "").strip()[:4000]
    if not prompt:
        raise HTTPException(400, "Décris ce que tu veux.")
    pre = design.PRESET.get(b.get("preset") or "") or design.PRESET["mobile"]
    w, h, label = pre["w"], pre["h"], pre["label"]
    server = _engine()
    port = server.RT.ctx()
    uid = auth_web.owner_id()
    gouvernance.attacher(port, gouvernance.plus_stricte(gouvernance.defaut_utilisateur(uid), gouvernance.etiquette_espace(str(dctx.proot or dctx.droot))), uid, "design")

    existants = [x for x in b.get("existants") or [] if isinstance(x, dict)][:40] if isinstance(b.get("existants"), list) else []

    def plan():
        q = ecrans.consigne_plan(prompt, w, h, label, ecrans.couleurs(b.get("modele")), [str(x.get("nom"))[:60] for x in existants])
        for essai in (1, 2):
            brut = design._chat(port, [{"role": "user", "content": q}], 2500)
            try:
                lu = design._repair_json(brut[brut.find("{"):])
                return {"plan": ecrans.nettoyer({**lu, "existants": existants} if isinstance(lu, dict) else {})}
            except (design.DesignError, ValueError):
                if essai == 2:
                    raise design.DesignError("La liste des écrans n'a pas pu être lue : reformule la demande ou réessaie.") from None

    def dessiner():
        p = ecrans.nettoyer(b["plan"])
        i = b.get("i") if isinstance(b.get("i"), int) else -1
        if not 0 <= i < len(p["ecrans"]):
            raise HTTPException(400, "demande invalide")
        modele = None
        if isinstance(b.get("modele"), dict):
            modele = design.strip_assets({k: v for k, v in b["modele"].items() if k in ("name", "w", "h", "fill", "children")}, {})
        f, issues = ecrans.dessiner(port, prompt, p, i, modele, pre)
        return {"cadre": f, "issues": issues[:20]}

    busy = auth_web.busy_enter()
    server.ACTIVE["n"] += 1
    try:
        return await asyncio.to_thread(dessiner if isinstance(b.get("plan"), dict) else plan)
    except design.DesignError as e:
        raise HTTPException(422, str(e)) from e
    except gouvernance.Refus as e:
        raise HTTPException(403, str(e)) from e
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 — moteur injoignable, délai…
        raise HTTPException(502, f"Moteur injoignable : {e}") from e
    finally:
        server.ACTIVE["n"] -= 1
        server.ACTIVE["last"] = time.time()
        auth_web.busy_exit(busy)


# ── Conversions et exports ────────────────────────────────────────────────────
@router.post("/api/design/svg")
async def design_svg(req: Request):
    b = await _body(req)
    try:
        doc = design.validate(b.get("doc") or {})[0]
        return {"svg": await asyncio.to_thread(design.to_svg, doc, b.get("frame"))}
    except design.DesignError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/api/design/code")
async def design_code(req: Request):
    """« Transformer en code » : pages HTML + CSS responsive écrites dans le projet, avec l'adresse de l'aperçu."""
    b = await _body(req)
    c = _Ctx(b, write=True)
    root, meta = c.project()  # design autonome : le code va dans le projet lié
    try:
        doc = design.validate(b.get("doc") or {})[0]
        res = await asyncio.to_thread(design.to_code, doc, [f for f in (b.get("frames") or []) if isinstance(f, str)] or None, b.get("base"))
    except design.DesignError as e:
        raise HTTPException(400, str(e)) from e
    d = (b.get("dir") or "").strip().strip("/\\")
    base_dir = _inside(root, d + "/x").parent if d else root
    written = []
    for name, data in res["files"].items():
        p = _inside(root, (base_dir / name).relative_to(root).as_posix())
        _write(p, data)
        written.append(p.relative_to(root).as_posix())
    pages = [{**pg, "file": (base_dir / pg["file"]).relative_to(root).as_posix(),
              "url": studio.mockup_url(meta, root, (base_dir / pg["file"]).relative_to(root).as_posix())} for pg in res["pages"]]
    if b.get("file"):  # le design retient où vit son code (pour régénérer au même endroit)
        try:
            p = _design_file(c.droot, b["file"])
            if p.exists():
                cur = _load(p)
                cur["code"] = {"dir": d, "file": pages[0]["file"], "updated": time.strftime("%Y-%m-%d %H:%M")}
                _write(p, json.dumps(cur, ensure_ascii=False, indent=1))
        except HTTPException:
            pass
    return {"files": written, "pages": pages}


@router.post("/api/design/import-code")
async def design_import_code(req: Request):
    """« Importer depuis le code » : renvoie la page (pour la mesure fidèle dans le navigateur) et une conversion approchée faite ici."""
    b = await _body(req)
    root, meta = _Ctx(b, write=False).project()
    p = _inside(root, b.get("file") or "", must_exist=True)
    if p.suffix.lower() not in (".html", ".htm"):
        raise HTTPException(400, "Choisis une page HTML.")
    html = p.read_text(encoding="utf-8", errors="replace")
    # feuilles de style locales intégrées : pour la conversion sans navigateur, et pour la mesure dans le navigateur
    # (le cadre de mesure hérite de la politique de sécurité de l'interface, qui bloque les feuilles d'un autre port)
    inline, measured = html, html
    for tag, href in re.findall(r"""(<link[^>]+href=["']([^"'?#]+\.css)["'][^>]*>)""", html, re.I):
        if re.match(r"^(https?:)?//", href):
            continue
        css = (p.parent / href).resolve()
        if root in css.parents and css.is_file():
            text = css.read_text(encoding="utf-8", errors="replace")
            inline += "<style>" + text + "</style>"
            measured = measured.replace(tag, "<style>" + text.replace("</", "<\\/") + "</style>", 1)
    width = float(b.get("width") or 1440)
    frame = await asyncio.to_thread(design.html_to_frame, inline, max(320, min(3840, width)), p.stem)
    rel = p.relative_to(root).as_posix()
    url = studio.mockup_url(meta, root, rel)
    return {"html": measured, "base": url.rsplit("/", 1)[0] + "/", "url": url, "file": rel, "frame": design.validate({"frames": [frame]})[0]["frames"][0]}


@router.post("/api/design/asset")
async def design_asset(req: Request):
    """Image du projet → image intégrée (data URL) pour la toile et les exports."""
    b = await _body(req)
    root, _ = _Ctx(b, write=False).project()
    p = _inside(root, b.get("file") or "", must_exist=True)
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml"}.get(p.suffix.lower())
    if not mime or p.stat().st_size > 8_000_000:
        raise HTTPException(400, "Image non prise en charge (PNG, JPEG, GIF, WebP ou SVG de 8 Mo au plus).")
    return {"src": f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()}


@router.post("/api/design/export-save")
async def design_export_save(req: Request):
    """Enregistre un export (PNG, SVG, PDF produit par l'interface) dans exports/ du projet."""
    b = await _body(req)
    c = _Ctx(b, write=True)
    root = c.project()[0] if c.proot is not None else c.droot  # design autonome non lié : dans son propre dossier
    ext = b.get("ext")
    if ext not in ("png", "svg", "pdf"):
        raise HTTPException(400, "Format d'export inconnu.")
    try:
        data = base64.b64decode(b.get("data") or "", validate=True)
    except ValueError as e:
        raise HTTPException(400, "Données d'export invalides.") from e
    if len(data) > 60_000_000:
        raise HTTPException(413, "Export trop lourd.")
    p = _inside(root, f"exports/{design.slug(b.get('name') or 'design')}.{ext}")
    _write(p, data)
    return {"file": p.relative_to(root).as_posix() if root != c.droot or c.solo is None else str(p), "size": len(data)}


# ── Designs autonomes : liste, création, réglages, liaison à un projet ───────
@router.post("/api/design/solo/list")
async def solo_list(req: Request):
    await _body(req)
    items = [_solo_summary(r, m) for r, m in await asyncio.to_thread(_solos)]
    return {"designs": sorted(items, key=lambda x: -x["updated"])}


@router.post("/api/design/solo/create")
async def solo_create(req: Request):
    b = await _body(req)
    name = (b.get("name") or "Design").strip()[:80] or "Design"
    mode = b.get("mode") if b.get("mode") in ("projet", "libre") else "libre"
    preset = b.get("preset") if b.get("preset") in design.PRESET or b.get("preset") == design.AUTO else "web"
    sid = os.urandom(5).hex()
    root = solo_dir() / sid
    doc = design.new_doc(name, preset, mode)
    if b.get("brief") and isinstance(b["brief"], dict):
        doc["project"]["brief"] = {k: str(v)[:2000] for k, v in b["brief"].items() if isinstance(k, str) and re.match(r"^\w{1,30}$", k)}
    file = f"{DIR}/{design.slug(name)}{EXT}"
    _write(root / file, json.dumps(doc, ensure_ascii=False, indent=1))
    meta = {"id": sid, "name": name, "mode": mode, "preset": preset, "file": file, "project": None,
            "owner": auth_web.owner_id(), "created": time.time()}
    _solo_save(root, meta)
    _snapshot(root, file, doc, "Création")
    return {"id": sid, "file": file, "doc": doc, "solo": _solo_summary(root.resolve(), meta)}


@router.post("/api/design/solo/meta")
async def solo_meta(req: Request):
    """Renomme le design autonome ou change sa façon de travailler (Projet / Libre)."""
    b = await _body(req)
    root, meta = _solo(b.get("design"))
    if b.get("mode") in ("projet", "libre"):
        meta["mode"] = b["mode"]
    if isinstance(b.get("name"), str) and b["name"].strip():
        meta["name"] = b["name"].strip()[:80]
    _solo_save(root, meta)
    return {"solo": _solo_summary(root, meta)}


@router.post("/api/design/solo/link")
async def solo_link(req: Request):
    """Lie le design à un projet du Studio (il en devient le front-end), en crée un au besoin, ou le délie (project vide)."""
    b = await _body(req)
    root, meta = _solo(b.get("design"))
    path = (b.get("project") or "").strip()
    if not path:
        meta["project"] = None
        _solo_save(root, meta)
        return {"solo": _solo_summary(root, meta)}
    try:
        proot = workspace.validate_root(path)
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    if not studio.load(proot):
        if not b.get("create"):
            raise HTTPException(404, "Ce dossier n'est pas un projet du Studio.")
        auth_web.require_host()
        try:
            await asyncio.to_thread(studio.create, str(proot), (b.get("name") or meta.get("name") or proot.name)[:80], "web", "debutant",
                                    f"Front-end conçu dans le design « {meta.get('name')} ».", meta.get("mode") or "libre")
        except workspace.WorkspaceError as e:
            raise HTTPException(400, str(e)) from e
        if auth_web.owner_id():
            auth.set_project(str(proot), owner=auth_web.owner_id())
    auth_web.check_project(proot, write=True)
    meta["project"] = str(proot)
    _solo_save(root, meta)
    return {"solo": _solo_summary(root, meta)}


@router.post("/api/design/solo/delete")
async def solo_delete(req: Request):
    """Corbeille des designs autonomes : le dossier est déplacé dans designs/.corbeille/ (récupérable à la main)."""
    b = await _body(req)
    root, _ = _solo(b.get("design"))
    trash = solo_dir() / ".corbeille"
    trash.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(os.replace, root, trash / f"{root.name}-{int(time.time())}")
    return {"ok": True}
