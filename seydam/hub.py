"""Explorateur Hugging Face : recherche de modèles GGUF, fiche d'un dépôt, verdict pour CETTE machine, installation.

Seules des requêtes publiques et anonymes partent vers Hugging Face (recherche, liste des fichiers, en-tête GGUF lu
par requête Range) et vers GitHub (liste des architectures connues d'une version de llama.cpp). Rien sur l'utilisateur.

Verdict : l'optimiseur (`optimizer.make_plan`) calcule pour chaque quantification si le modèle tient tout en VRAM,
en hybride (couches ou experts MoE en RAM), seulement sur le CPU, ou pas du tout, et la vitesse estimée ; la
quantification recommandée est celle que l'optimiseur retient parmi toutes (même score que pour le catalogue).
"""
from __future__ import annotations

import json
import math
import re
import shutil
import time
from pathlib import Path
from urllib.parse import quote

import httpx

from .config import P
from .gguf import SPLIT_RE, meta_from_kv, read_kv
from .util import UA

HF = "https://huggingface.co"
LLAMA_ARCH = "https://raw.githubusercontent.com/ggml-org/llama.cpp/{tag}/src/llama-arch.cpp"
SORTS = {"popular": "downloads", "recent": "createdAt", "trending": "trendingScore", "updated": "lastModified"}
# Organisations dont les GGUF sont publiés par l'éditeur du modèle ou par un quantificateur reconnu (modifiable dans la veille)
TRUSTED = ["ggml-org", "unsloth", "bartowski", "lmstudio-community", "LiquidAI", "Qwen", "mistralai", "google", "microsoft", "nvidia",
           "ibm-granite", "allenai", "deepseek-ai", "meta-llama", "HuggingFaceTB", "openai", "zai-org", "tiiuae", "CohereLabs",
           "moonshotai", "MiniMaxAI", "LGAI-EXAONE", "ServiceNow-AI", "arcee-ai", "NousResearch", "inclusionAI", "tencent",
           "stepfun-ai", "baidu", "openbmb", "swiss-ai"]
QUANTIZERS = ["ggml-org", "unsloth", "bartowski", "lmstudio-community"]  # ordre de préférence quand l'éditeur ne publie pas de GGUF
TEXT_PIPELINES = {None, "", "text-generation", "image-text-to-text", "conversational"}
QUANT_RE = re.compile(r"(?:^|[-_.])((?:UD-)?(?:I?Q\d(?:_[0-9A-Z]+)*|F16|BF16|F32|MXFP4(?:_MOE)?))(?:-\d{5}-of-\d{5})?\.gguf$", re.I)
REPO_RE = re.compile(r"^[\w.-]{1,96}/[\w.-]{1,96}$")
MMPROJ_PREF = ("Q8_0", "F16", "BF16", "F32")
# fichiers annexes qui ne sont pas le modèle : têtes de décodage spéculatif (brouillon, MTP, EAGLE, DSpark…)
AUX_RE = re.compile(r"(?:^|[-_.])(?:dspark|draft|mtp|eagle\d?|speculator)(?:[-_.]|$)", re.I)
MIN_BPW = 1.4  # bits par poids : en dessous, le fichier ne contient pas tout le modèle
HEADER_MAX = 32 * 2 ** 20


class HubError(RuntimeError):
    pass


# ── Accès réseau (remplacés par des réponses simulées dans les tests) ─────────
def _api(path: str, params=None):
    r = httpx.get(f"{HF}/api/{path}", params=params, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=30, follow_redirects=True)
    if r.status_code == 404:
        raise HubError("dépôt introuvable sur Hugging Face")
    r.raise_for_status()
    return r.json()


def _range(url: str, start: int, end: int) -> bytes:
    r = httpx.get(url, headers={"User-Agent": UA, "Range": f"bytes={start}-{end - 1}"}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.content[: end - start] if r.status_code == 206 else r.content[start:end]


def _text(url: str) -> str:
    r = httpx.get(url, headers={"User-Agent": UA}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.text


def check_repo(repo: str) -> str:
    repo = (repo or "").strip().strip("/")
    if not REPO_RE.match(repo) or ".." in repo:
        raise HubError("nom de dépôt invalide (attendu : organisation/modèle)")
    return repo


def file_url(repo: str, path: str) -> str:
    return f"{HF}/{repo}/resolve/main/{quote(path)}"


# ── Recherche ─────────────────────────────────────────────────────────────────
def _base_model(tags: list) -> str | None:
    for pre in ("base_model:quantized:", "base_model:finetune:", "base_model:"):
        b = next((t[len(pre):] for t in tags or [] if t.startswith(pre) and t.count(":") == (pre.count(":"))), None)
        if b:
            return b
    return None


def summary(x: dict, trusted: list[str] | None = None) -> dict:
    """Résumé d'un dépôt tel que le renvoie la recherche."""
    trusted = TRUSTED if trusted is None else trusted
    repo = x.get("id") or x.get("modelId")
    author = repo.split("/")[0]
    tags = x.get("tags") or []
    return {"repo": repo, "author": author, "name": display_name(repo), "downloads": x.get("downloads") or 0, "likes": x.get("likes") or 0,
            "created": x.get("createdAt"), "modified": x.get("lastModified"), "pipeline": x.get("pipeline_tag"),
            "trusted": author.lower() in {t.lower() for t in trusted}, "base": _base_model(tags),
            "baseRel": "quantized" if any(t.startswith("base_model:quantized:") for t in tags) else "finetune" if any(t.startswith("base_model:finetune:") for t in tags) else None,
            "altered": any(re.search(r"uncensor|abliterat|refusal", t, re.I) for t in [repo, *tags])}


def search(query: str, sort: str = "popular", limit: int = 30, author: str | None = None) -> list[dict]:
    query = (query or "").strip()[:100]
    params = {"filter": "gguf", "sort": SORTS.get(sort, "downloads"), "direction": "-1", "limit": max(1, min(int(limit), 100))}
    if query:
        params["search"] = query
    if author:
        params["author"] = author
    return [summary(x) for x in _api("models", params) if x.get("id") or x.get("modelId")]


def display_name(repo: str) -> str:
    return re.sub(r"[-_.]gguf$", "", repo.split("/")[-1], flags=re.I)


# ── Fichiers d'un dépôt ───────────────────────────────────────────────────────
def quant_of(path: str) -> str | None:
    m = QUANT_RE.search(path.split("/")[-1])
    return m[1].upper() if m else None


def repo_files(tree: list[dict]) -> dict:
    """Quantifications disponibles (fichiers, taille totale, parties complètes) et projecteurs vision d'un dépôt."""
    quants: dict[str, dict] = {}
    mmproj, unnamed = [], []
    for x in tree:
        path = x.get("path") or ""
        if x.get("type") not in (None, "file") or not path.lower().endswith(".gguf"):
            continue
        name = path.split("/")[-1].lower()
        if "mmproj" in name:
            mmproj.append({"path": path, "size": x.get("size") or 0})
            continue
        if "lora" in path.lower() or "imatrix" in name or name.startswith(("ggml-vocab", "vocab")) or AUX_RE.search(name):
            continue
        q = quant_of(path)
        if not q:
            if not SPLIT_RE.search(name):
                unnamed.append({"path": path, "size": x.get("size") or 0})  # quantification lue dans l'en-tête (details)
            continue
        sp = SPLIT_RE.search(name)
        g = quants.setdefault(q, {"quant": q, "files": [], "bytes": 0, "parts": int(sp[2]) if sp else 1})
        g["files"].append(path)
        g["bytes"] += x.get("size") or 0
    out = []
    for q, g in quants.items():
        g["files"].sort()
        if len(g["files"]) != g["parts"]:  # dépôt incomplet ou deux variantes au même nom : écarté
            if g["parts"] == 1 and len(g["files"]) > 1:
                g["files"], g["bytes"] = g["files"][:1], next(x.get("size") or 0 for x in tree if x.get("path") == g["files"][0])
            else:
                continue
        out.append(g)
    out.sort(key=lambda g: g["bytes"])
    return {"quants": out, "mmproj": sorted(mmproj, key=lambda m: m["path"]), "unnamed": unnamed}


def pick_mmproj(mmproj: list[dict]) -> dict | None:
    for q in MMPROJ_PREF:
        f = next((m for m in mmproj if re.search(rf"[-_.]{q}\.gguf$", m["path"], re.I)), None)
        if f:
            return f
    return mmproj[0] if mmproj else None


# ── En-tête GGUF à distance (requêtes Range, quelques dizaines de Ko en général) ──
class RangeFile:
    def __init__(self, url: str, chunk: int = 256 * 1024, limit: int = HEADER_MAX):
        self.url, self.chunk, self.limit = url, chunk, limit
        self.pos, self.base, self.data, self.fetched = 0, 0, b"", 0

    def _fetch(self, start: int, end: int) -> bytes:
        self.fetched += end - start
        if self.fetched > self.limit:
            raise HubError("en-tête GGUF trop volumineux")
        return _range(self.url, start, end)

    def read(self, n: int) -> bytes:
        end = self.pos + n
        if not (self.base <= self.pos and end <= self.base + len(self.data)):
            if self.base <= self.pos <= self.base + len(self.data):
                self.data += self._fetch(self.base + len(self.data), end + self.chunk)
            else:
                self.base, self.data = self.pos, self._fetch(self.pos, end + self.chunk)
        out = self.data[self.pos - self.base: end - self.base]
        self.pos += len(out)
        return out

    def seek(self, off: int, whence: int = 0) -> None:
        self.pos = off if whence == 0 else self.pos + off


def remote_kv(repo: str, path: str) -> dict:
    return read_kv(RangeFile(file_url(repo, path)), stop_at_vocab=True)


# ── Caractéristiques du modèle ────────────────────────────────────────────────
def hub_quality(params: float, active: float | None) -> float:
    """Même échelle que read_gguf ; pour un MoE, taille « équivalente dense » = √(total × actifs)."""
    eff = math.sqrt(params * active) if active and active < params else params
    return round(min(80, 25 + 14 * math.log2(max(eff, 1))), 1)


ROLE_RULES = [
    ("code", re.compile(r"cod(?:e|er|ing)|devstral|codestral|starcoder|deepcoder|program", re.I)),
    ("reasoning", re.compile(r"think|reason|-r1\b|\br1-|qwq|magistral|-math|maths?\b|phi-?4-?reason|deepseek-r", re.I)),
]


def infer_roles(repo: str, tags: list, pipeline: str | None, has_mmproj: bool) -> list[str]:
    """Rôles déduits du nom, des étiquettes et du type de pipeline ; l'utilisateur peut les modifier ensuite."""
    text = " ".join([repo, *[t for t in tags or [] if ":" not in t]])
    roles = [r for r, rx in ROLE_RULES if rx.search(text)]
    if has_mmproj:
        roles.append("vision")
    specialist = any(r in roles for r in ("code", "reasoning"))
    if not specialist or (re.search(r"instruct|chat|conversational", text, re.I) and "code" not in roles):
        roles.insert(0, "general")
    return list(dict.fromkeys(roles))


def model_meta(info: dict, kv: dict | None, size: int) -> dict:
    """Champs de l'optimiseur : lus dans l'en-tête GGUF quand on l'a, sinon estimés depuis l'API (marqués « estimated »)."""
    g = info.get("gguf") or {}
    repo = info.get("id") or ""
    name = display_name(repo)
    if kv:
        meta = meta_from_kv(kv, size, name)
    else:
        params = (g.get("total") or size * 1.8) / 1e9
        meta = {"name": name, "arch": g.get("architecture"), "params": params, "layers": max(16, round(9 * params ** 0.33)),
                "kvHeads": 8, "headDim": 128, "vocab": 151936, "ctxMax": g.get("context_length") or 8192, "estimated": True}
        if re.search(r"\bmoe\b|-A\d+(?:\.\d+)?B", " ".join([repo, *(info.get("tags") or [])]), re.I):
            meta.update(moe=True, denseFraction=0.06)
    if g.get("total"):
        meta["params"] = round(g["total"] / 1e9, 2)
    if g.get("context_length"):
        meta["ctxMax"] = g["context_length"]
    am = re.search(r"-A(\d+(?:\.\d+)?)B\b", repo, re.I)
    if meta.get("moe") or am:
        meta["moe"] = True
        meta.setdefault("denseFraction", 0.06)
        if am:
            meta["activeParams"] = float(am[1])
        meta["activeParams"] = meta.get("activeParams") or round(meta["params"] / 8, 2)
    meta["ctxMax"] = min(int(meta["ctxMax"]), 262144)
    meta["quality"] = hub_quality(meta["params"], meta.get("activeParams") if meta.get("moe") else None)
    meta["name"] = name
    return meta


def license_of(info: dict) -> str | None:
    c = info.get("cardData") or {}
    lic = c.get("license_name") if c.get("license") == "other" and c.get("license_name") else c.get("license")
    if not lic:
        lic = next((t.split(":", 1)[1] for t in info.get("tags") or [] if t.startswith("license:")), None)
    return lic if isinstance(lic, str) else (", ".join(lic) if isinstance(lic, list) else None)


# ── Prise en charge par le moteur installé ────────────────────────────────────
def _cache(name: str) -> Path:
    d = P.home / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def archs_for(tag: str) -> set[str] | None:
    """Architectures que la version `tag` de llama.cpp sait charger (liste LLM_ARCH_NAMES de son code source), en cache."""
    if not re.fullmatch(r"b\d+", tag or ""):
        return None
    f = _cache(f"llama-arch-{tag}.json")
    try:
        return set(json.loads(f.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    try:
        names = re.findall(r'\{\s*LLM_ARCH_\w+\s*,\s*"([\w.-]+)"\s*\}', _text(LLAMA_ARCH.format(tag=tag)))
    except httpx.HTTPError:
        return None
    if len(names) < 20:
        return None
    f.write_text(json.dumps(sorted(set(names))), encoding="utf-8")
    return set(names)


def latest_build() -> str | None:
    """Dernière publication de llama.cpp (même source que l'installation du moteur), gardée 12 h."""
    f = _cache("llama-latest.json")
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        if time.time() - d["ts"] < 12 * 3600:
            return d["tag"]
    except (OSError, ValueError, KeyError):
        pass
    from .engine import RELEASES
    from .util import get_json
    try:
        tag = next((r["tag_name"] for r in get_json(RELEASES) if re.fullmatch(r"b\d+", r.get("tag_name") or "")), None)
    except (httpx.HTTPError, ValueError):
        return None
    if tag:
        f.write_text(json.dumps({"tag": tag, "ts": time.time()}), encoding="utf-8")
    return tag


def can_update_engine(state: dict) -> bool:
    eng = state.get("engine") or {}
    return bool(re.fullmatch(r"b\d+", eng.get("build") or "")) and (bool(eng.get("wsl")) or eng.get("backend") in ("cuda", "vulkan", "cpu", "metal"))


def arch_support(state: dict, arch: str | None) -> dict:
    """ok : le moteur installé charge cette architecture ; update : seule une version plus récente la connaît ;
    unsupported : aucune version publiée ne la connaît ; unknown : impossible à vérifier (hors ligne, moteur local)."""
    build = (state.get("engine") or {}).get("build")
    out = {"arch": arch, "build": build, "latest": None, "canUpdate": can_update_engine(state)}
    if not arch:
        return {**out, "status": "unknown"}
    have = archs_for(build) if build else None
    if have is not None and arch in have:
        return {**out, "status": "ok"}
    latest = latest_build()
    out["latest"] = latest
    if latest and latest != build:
        new = archs_for(latest)
        if new is not None and arch in new:
            return {**out, "status": "update"}
        if new is not None and have is not None:
            return {**out, "status": "unsupported"}
    if have is not None and latest == build:
        return {**out, "status": "unsupported"}
    return {**out, "status": "unknown"}


# ── Verdict pour cette machine ────────────────────────────────────────────────
def engine_hw(state: dict) -> dict:
    hw = state.get("hardware") or {}
    return {**hw, "gpus": []} if (state.get("engine") or {}).get("backend") == "cpu" else hw


def candidate(repo: str, meta: dict, q: dict, mmproj: dict | None) -> dict:
    c = {**meta, "id": f"{repo}:{q['quant']}", "local": True, "quant": q["quant"], "fileBytes": q["bytes"]}
    c.setdefault("quality", 40)
    if mmproj:
        c["mmproj"] = {"gb": round((mmproj.get("size") or 0) / 1e9, 2)}
        c["vision"] = True
    return c


def verdicts(state: dict, repo: str, meta: dict, quants: list[dict], mmproj: dict | None) -> tuple[list[dict], str | None]:
    """Verdict de chaque quantification et quantification recommandée par l'optimiseur."""
    from .optimizer import make_plan
    hw = engine_hw(state)
    if not hw:
        return [{"quant": q["quant"], "bytes": q["bytes"], "fits": None} for q in quants], None
    goal = state.get("goal", "balanced")
    try:
        disk = shutil.disk_usage(P.home if P.home.exists() else Path.home()).free
    except OSError:
        disk = (hw.get("disk") or {}).get("free") or 0
    out, cands = [], []
    for q in quants:
        c = candidate(repo, meta, q, mmproj)
        p = make_plan(hw, goal=goal, models=[c])
        v = {"quant": q["quant"], "bytes": q["bytes"], "files": len(q["files"])}
        if p.get("error"):
            v.update(fits=False, mode=None)
        else:
            v.update(fits=True, mode=p["mode"], tps=p["estimates"]["tps"], ctx=p["ctx"], vram=p["estimates"]["vram"], ram=p["estimates"]["ram"])
            if p["estimates"]["tps"] < 2.0:
                v["tooSlow"] = True
        need = q["bytes"] + ((mmproj or {}).get("size") or 0)
        if disk and need > disk:
            v["noDisk"] = True
        out.append(v)
        if v["fits"] and not v.get("tooSlow") and not v.get("noDisk"):
            cands.append(c)
    best = None
    if cands:
        p = make_plan(hw, goal=goal, models=cands)
        best = None if p.get("error") else p["quant"]
    return out, best


def details(repo: str, state: dict, header: bool = True) -> dict:
    """Fiche complète d'un dépôt : quantifications, architecture, paramètres, contexte, licence, rôles,
    prise en charge par le moteur, verdict par quantification et recommandation."""
    repo = check_repo(repo)
    info = _api(f"models/{repo}", [("expand[]", k) for k in ("gguf", "cardData", "tags", "pipeline_tag", "createdAt", "lastModified",
                                                             "downloads", "likes")])
    files = repo_files(_api(f"models/{repo}/tree/main", {"recursive": "true"}))
    if header:  # fichiers sans quantification dans le nom (ex. « modele.gguf ») : lue dans l'en-tête (quelques Ko)
        from .gguf import FILE_TYPES
        have = {q["quant"] for q in files["quants"]}
        for f in files["unnamed"][:3]:
            try:
                q = FILE_TYPES.get(remote_kv(repo, f["path"]).get("general.file_type"))
            except (HubError, httpx.HTTPError, ValueError, OSError):
                continue
            if q and q not in have:
                have.add(q)
                files["quants"].append({"quant": q, "files": [f["path"]], "bytes": f["size"], "parts": 1})
        files["quants"].sort(key=lambda g: g["bytes"])
    total = (info.get("gguf") or {}).get("total")
    if total:  # garde-fou : un fichier bien trop petit pour le nombre de paramètres n'est pas le modèle complet
        files["quants"] = [q for q in files["quants"] if q["bytes"] * 8 / total >= MIN_BPW]
    if not files["quants"]:
        raise HubError("aucun fichier GGUF exploitable dans ce dépôt")
    mm = pick_mmproj(files["mmproj"])
    smallest = files["quants"][0]
    kv, header_error = None, None
    if header:
        try:
            kv = remote_kv(repo, smallest["files"][0])
        except (HubError, httpx.HTTPError, ValueError, OSError) as e:
            header_error = str(e)
    meta = model_meta(info, kv, smallest["bytes"])
    rows, best = verdicts(state, repo, meta, files["quants"], mm)
    tags = info.get("tags") or []
    return {"repo": repo, "name": meta["name"], "author": repo.split("/")[0], "trusted": repo.split("/")[0].lower() in {t.lower() for t in TRUSTED},
            "arch": meta.get("arch"), "params": meta["params"], "activeParams": meta.get("activeParams") if meta.get("moe") else None,
            "moe": bool(meta.get("moe")), "ctxMax": meta["ctxMax"], "license": license_of(info), "pipeline": info.get("pipeline_tag"),
            "created": info.get("createdAt"), "modified": info.get("lastModified"), "downloads": info.get("downloads"), "likes": info.get("likes"),
            "base": _base_model(tags), "roles": infer_roles(repo, tags, info.get("pipeline_tag"), bool(mm)),
            "mmproj": mm and {"path": mm["path"], "bytes": mm["size"]}, "estimated": bool(meta.get("estimated")), "headerError": header_error,
            "support": arch_support(state, meta.get("arch")), "quants": rows, "recommended": best, "meta": meta, "files": files}


# ── Installation ──────────────────────────────────────────────────────────────
def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", s.lower()).strip("-")


def entry_id(repo: str, quant: str) -> str:
    return f"hf-{_slug(display_name(repo))}-{_slug(quant)}"


def install(state: dict, repo: str, quant: str, on_progress=None, job: dict | None = None, roles: list[str] | None = None) -> dict:
    """Télécharge la quantification `quant` (toutes ses parties) et le projecteur vision éventuel, puis enregistre le modèle
    comme les autres (même dossier que `pull_model`, ~/.seydam-ai/models). Ne fait rien d'autre : pas de mesure."""
    from .gguf import read_kv as _kv
    from .models import _register
    from .util import download
    d = details(repo, state, header=True)
    q = next((x for x in d["files"]["quants"] if x["quant"] == (quant or "").upper()), None)
    if not q:
        raise HubError(f"{quant} indisponible dans {repo}. Disponibles : {', '.join(x['quant'] for x in d['files']['quants'])}")
    mm = pick_mmproj(d["files"]["mmproj"])
    total = q["bytes"] + ((mm or {}).get("size") or 0)
    dest = P.models / "hf" / "--".join(_slug(x) for x in repo.split("/"))
    dest.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(dest).free < total + 2 * 1024 ** 3:
        raise HubError("espace disque insuffisant")
    if job is not None:
        job["total"] = total
    done = 0

    def prog(p):
        if on_progress:
            on_progress({**p, "done": done + p["done"], "total": total})
    paths = []
    for f in q["files"] + ([mm["path"]] if mm else []):
        name = f.split("/")[-1]
        if f is not q["files"][0] and name.lower().startswith("mmproj") and d["name"].lower() not in name.lower():
            name = f"{d['name']}-{name}"  # « mmproj-F16.gguf » : nom propre au modèle (copies côte à côte dans WSL)
        local = download(file_url(repo, f), dest / name, name, prog)
        done += local.stat().st_size
        paths.append(local)
    model_files, mmproj_path = paths[: len(q["files"])], (str(paths[-1]) if mm else None)
    with open(model_files[0], "rb") as fh:
        kv = _kv(fh)
    meta = model_meta({"id": repo, "gguf": {}, "tags": []}, kv, q["bytes"])
    for k in ("params", "ctxMax"):  # valeurs de l'API (paramètres exacts, contexte d'entraînement) quand elles existent
        if d["meta"].get(k) and not d["meta"].get("estimated"):
            meta[k] = d["meta"][k]
    if d["meta"].get("activeParams") and meta.get("moe"):
        meta["activeParams"] = d["meta"]["activeParams"]
    meta["quality"] = hub_quality(meta["params"], meta.get("activeParams") if meta.get("moe") else None)
    mid = entry_id(repo, q["quant"])
    meta["id"] = mid
    if mm:
        meta["mmproj"] = {"gb": round(mm["size"] / 1e9, 2)}
        meta["vision"] = True
    from .router import ROLES
    chosen = [r for r in (roles or d["roles"]) if r in ROLES] or ["general"]
    if mm and "vision" not in chosen:
        chosen.append("vision")
    entry = {"id": mid, "name": d["name"], "quant": q["quant"], "path": str(model_files[0]), "mmproj": mmproj_path, "vision": bool(mm),
             "fileBytes": sum(p.stat().st_size for p in model_files), "source": "hf", "repo": repo, "license": d["license"], "arch": meta.get("arch"),
             "roles": chosen, "installed": time.time(), "meta": meta}
    return _register(state, entry)
