"""Connaissances : sources que le modèle peut consulter et citer.

- **Encyclopédie hors ligne** : paquets Kiwix .zim (Wikipédia, Wiktionnaire, Stack Exchange, médecine…). Catalogue de paquets
  proposés (taille indicative, actualisable depuis la bibliothèque Kiwix), téléchargement à la demande avec reprise et
  vérification (taille, SHA-256 publié par Kiwix quand il existe, somme de contrôle interne du ZIM), recherche et lecture
  d'articles (voir zim.py). Les paquets sont communs à la machine et gérés par les administrateurs.
- **Connaissances personnelles** : la bibliothèque de documents (kits/docs.py) et des **collections** nommées qui regroupent
  des fichiers déposés et des dossiers. Une collection appartient à son créateur (« owner ») et peut être partagée.

État : ~/.seydam-ai/knowledge.json ; paquets dans ~/.seydam-ai/knowledge/zim ; fichiers des collections dans
~/.seydam-ai/library/collections/<id>/ (indexés avec le reste de la bibliothèque).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from . import fichiers
from . import auth, zim, zimindex
from .config import P

KIWIX_URL = "https://library.kiwix.org"
UA = "SeydamAI/1.0 (+local)"
_LOCK = threading.RLock()
_ARCHIVES: dict[str, object] = {}
CANCEL: dict[str, threading.Event] = {}
GB = 1024 ** 3
MB = 1024 ** 2

# Paquets proposés : nom Kiwix, variante (maxi = avec images, nopic = sans images, mini = introductions seulement),
# taille indicative (la taille exacte et l'adresse du dernier paquet sont lues dans le catalogue Kiwix au téléchargement).
CATALOG = [
    {"name": "wikipedia_fr_all", "flavour": "nopic", "title": "Wikipédia en français (sans images)", "category": "Encyclopédie", "lang": "fr", "approx": 16 * GB},
    {"name": "wikipedia_fr_all", "flavour": "mini", "title": "Wikipédia en français (introductions)", "category": "Encyclopédie", "lang": "fr", "approx": 6 * GB},
    {"name": "wikipedia_fr_all", "flavour": "maxi", "title": "Wikipédia en français (complète, avec images)", "category": "Encyclopédie", "lang": "fr", "approx": 38 * GB},
    {"name": "wikipedia_en_all", "flavour": "nopic", "title": "Wikipedia in English (no pictures)", "category": "Encyclopédie", "lang": "en", "approx": 55 * GB},
    {"name": "wikipedia_en_all", "flavour": "mini", "title": "Wikipedia in English (introductions)", "category": "Encyclopédie", "lang": "en", "approx": 13 * GB},
    {"name": "vikidia_fr_all", "flavour": "maxi", "title": "Vikidia, l'encyclopédie des 8-13 ans", "category": "Encyclopédie", "lang": "fr", "approx": 1 * GB},
    {"name": "wiktionary_fr_all", "flavour": "nopic", "title": "Wiktionnaire en français", "category": "Dictionnaire", "lang": "fr", "approx": 2 * GB},
    {"name": "wiktionary_en_all", "flavour": "nopic", "title": "Wiktionary in English", "category": "Dictionnaire", "lang": "en", "approx": 8 * GB},
    {"name": "wikivoyage_fr_all", "flavour": "nopic", "title": "Wikivoyage en français", "category": "Voyage", "lang": "fr", "approx": 200 * MB},
    {"name": "wikibooks_fr_all", "flavour": "nopic", "title": "Wikilivres en français", "category": "Manuels", "lang": "fr", "approx": 300 * MB},
    {"name": "wikipedia_en_medicine", "flavour": "nopic", "title": "Wikipedia Medicine (English)", "category": "Médecine", "lang": "en", "approx": 1 * GB},
    {"name": "mdwiki_en_all", "flavour": "maxi", "title": "MDWiki — médecine (English)", "category": "Médecine", "lang": "en", "approx": 2 * GB},
    {"name": "stackoverflow.com_en_all", "flavour": "nopic", "title": "Stack Overflow (programmation)", "category": "Questions-réponses", "lang": "en", "approx": 75 * GB},
    {"name": "superuser.com_en_all", "flavour": "nopic", "title": "Super User (informatique)", "category": "Questions-réponses", "lang": "en", "approx": 3 * GB},
    {"name": "askubuntu.com_en_all", "flavour": "nopic", "title": "Ask Ubuntu (Linux)", "category": "Questions-réponses", "lang": "en", "approx": 2 * GB},
    {"name": "math.stackexchange.com_en_all", "flavour": "nopic", "title": "Mathematics Stack Exchange", "category": "Questions-réponses", "lang": "en", "approx": 6 * GB},
    {"name": "cooking.stackexchange.com_en_all", "flavour": "nopic", "title": "Seasoned Advice (cuisine)", "category": "Questions-réponses", "lang": "en", "approx": 250 * MB},
    {"name": "devdocs_en_python", "flavour": "", "title": "Documentation Python (DevDocs)", "category": "Documentation", "lang": "en", "approx": 15 * MB},
]


class KnowledgeError(Exception):
    pass


# ── État ──────────────────────────────────────────────────────────────────────
def _file() -> Path:
    return P.home / "knowledge.json"


def zim_dir() -> Path:
    return P.home / "knowledge" / "zim"


def coll_root() -> Path:
    return P.library / "collections"


def load() -> dict:
    try:
        d = fichiers.lire_json(_file())
    except (OSError, ValueError):
        d = {}
    d.setdefault("packages", {}); d.setdefault("collections", {}); d.setdefault("catalogCache", {}); d.setdefault("catalogUrl", None)
    return d


def save(d: dict) -> None:
    P.home.mkdir(parents=True, exist_ok=True)
    fichiers.ecrire(_file(), json.dumps(d, ensure_ascii=False, indent=1))


def catalog_url() -> str:
    return (os.environ.get("SEYDAM_KIWIX_URL") or load().get("catalogUrl") or KIWIX_URL).rstrip("/")


# ── Paquets .zim installés ────────────────────────────────────────────────────
def _pid(path: Path) -> str:
    return re.sub(r"[^a-z0-9_.-]+", "-", path.stem.lower())[:60] or uuid.uuid4().hex[:8]


def archive(pid: str):
    """Paquet ouvert (gardé en cache) ; KnowledgeError s'il est absent ou illisible."""
    with _LOCK:
        if pid in _ARCHIVES:
            return _ARCHIVES[pid]
        e = load()["packages"].get(pid)
        if not e or not Path(e["file"]).exists():
            raise KnowledgeError("Paquet introuvable.")
        try:
            _ARCHIVES[pid] = zim.open_zim(e["file"])
        except (zim.ZimError, OSError) as ex:
            raise KnowledgeError(str(ex)) from ex
        return _ARCHIVES[pid]


def _forget(pid: str) -> None:
    with _LOCK:
        a = _ARCHIVES.pop(pid, None)
        if a:
            try:
                a.close()
            except Exception:  # noqa: BLE001
                pass


def register_file(path: str | Path, owner: str | None = None, info: dict | None = None, kit: str | None = None) -> dict:
    """Ajoute un .zim (téléchargé, déposé dans le dossier des paquets, ou déjà présent ailleurs sur la machine)."""
    path = Path(path).resolve()
    if path.suffix.lower() != ".zim" or not zim.is_zim(path):
        raise KnowledgeError("Ce fichier n'est pas un paquet .zim valide.")
    try:
        z = zim.open_zim(path)
        meta, count, fulltext = z.metadata(), z.article_count, z.has_fulltext()
        z.close()
    except (zim.ZimError, OSError) as e:
        raise KnowledgeError(f"Paquet illisible : {e}") from e
    info = info or {}
    with _LOCK:
        d = load()
        pid = next((k for k, v in d["packages"].items() if os.path.normcase(v["file"]) == os.path.normcase(str(path))), None) or _pid(path)
        while pid in d["packages"] and os.path.normcase(d["packages"][pid]["file"]) != os.path.normcase(str(path)):
            pid += "-2"
        old = d["packages"].get(pid, {})
        d["packages"][pid] = {
            "id": pid, "file": str(path), "title": info.get("title") or meta.get("Title") or path.stem,
            "description": meta.get("Description") or info.get("description") or "", "lang": meta.get("Language") or info.get("lang") or "",
            "name": meta.get("Name") or info.get("name") or "", "flavour": meta.get("Flavour") or info.get("flavour") or "",
            "date": meta.get("Date") or "", "size": path.stat().st_size, "articles": count, "fulltext": fulltext,
            "indexe": bool(old.get("indexe")) and old.get("size") == path.stat().st_size and old.get("date") == (meta.get("Date") or ""),
            "enabled": old.get("enabled", True), "owner": old.get("owner") or owner, "added": old.get("added") or time.time(),
            "url": info.get("url") or old.get("url"), "sha256": info.get("sha256") or old.get("sha256"),
            "verified": info.get("verified", old.get("verified")), "kits": sorted(set(old.get("kits") or []) | ({kit} if kit else set())),
            "managed": str(path).startswith(str(zim_dir().resolve())),
        }
        save(d)
    _forget(pid)
    return d["packages"][pid]


def scan() -> None:
    """Enregistre les .zim déposés à la main dans le dossier des paquets."""
    if not zim_dir().exists():
        return
    known = {os.path.normcase(v["file"]) for v in load()["packages"].values()}
    for f in zim_dir().glob("*.zim"):
        if os.path.normcase(str(f.resolve())) not in known:
            try:
                register_file(f)
            except KnowledgeError:
                pass


def resume_paquets(pk: list[dict]) -> str:
    """Ce que l'encyclopédie installée couvre, en une ligne : les disciplines, puis les autres paquets."""
    from . import sciences
    dom = {p["id"]: sciences.domaine_de(p) for p in pk}
    noms = list(dict.fromkeys(d for d in dom.values() if d)) + [p["title"] for p in pk if not dom[p["id"]]][:6]
    return ", ".join(noms)


def index_file(pid: str) -> Path:
    return P.home / "knowledge" / "index" / f"{pid}.db"


def _etat_index(p: dict) -> dict:
    """« pret » : recherche dans tout le texte ; « encours » ; « titres » : recherche sur les titres seulement."""
    j = zimindex.etat(p["id"])
    if j is not None:
        return {"index": "encours", "indexFait": j["fait"], "indexTotal": j["total"]}
    return {"index": "pret" if p.get("indexe") and index_file(p["id"]).exists() else "titres"}


def indexer_manquants() -> int:
    """Lance en tâche de fond l'index plein texte des paquets qui n'en ont pas (un à la fois, basse priorité)."""
    n = 0
    for p in packages():
        if p["missing"] or p["index"] != "titres" or (p.get("articles") or 0) > zimindex.ARTICLES_MAX:
            continue
        cle = f"{p['size']}-{p.get('date')}-{zimindex.VERSION}"
        if p.get("indexEchec") == cle:      # déjà essayé sans succès avec ce fichier
            continue

        def fini(ok, pid=p["id"], c=cle):
            with _LOCK:
                d = load()
                if pid in d["packages"]:
                    d["packages"][pid].update(indexe=ok, indexEchec=None if ok else c)
                    save(d)
                else:
                    index_file(pid).unlink(missing_ok=True)
        n += zimindex.lancer(p["id"], Path(p["file"]), index_file(p["id"]), fini)
    return n


def packages() -> list[dict]:
    scan()
    out = []
    for p in load()["packages"].values():
        out.append({**p, "missing": not Path(p["file"]).exists(), **_etat_index(p)})
    return sorted(out, key=lambda p: p["title"].lower())


def enabled_packages(only: list[str] | None = None) -> list[dict]:
    return [p for p in packages() if p["enabled"] and not p["missing"] and (only is None or p["id"] in only)]


def set_enabled(pid: str, on: bool) -> dict:
    with _LOCK:
        d = load()
        if pid not in d["packages"]:
            raise KnowledgeError("Paquet introuvable.")
        d["packages"][pid]["enabled"] = bool(on)
        save(d)
        return d["packages"][pid]


def remove_package(pid: str, delete_file: bool = True) -> None:
    """Retire un paquet ; le fichier n'est effacé que s'il a été téléchargé par Seydam (jamais un fichier ajouté depuis ailleurs)."""
    _forget(pid)
    with _LOCK:
        d = load()
        e = d["packages"].pop(pid, None)
        if not e:
            raise KnowledgeError("Paquet introuvable.")
        save(d)
    zimindex.arreter(pid)
    index_file(pid).unlink(missing_ok=True)
    f = Path(e["file"])
    if delete_file and f.exists() and zim_dir().resolve() in f.resolve().parents:
        f.unlink()


def partials() -> list[dict]:
    """Téléchargements interrompus (reprise possible)."""
    if not zim_dir().exists():
        return []
    return [{"file": f.name[:-5], "done": f.stat().st_size} for f in zim_dir().glob("*.zim.part")]


# ── Catalogue Kiwix (OPDS) ────────────────────────────────────────────────────
ATOM = "{http://www.w3.org/2005/Atom}"


def parse_opds(xml: str) -> list[dict]:
    """Entrées d'un flux OPDS de la bibliothèque Kiwix : nom, variante, titre, langue, taille et adresse du .zim."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise KnowledgeError(f"Catalogue illisible : {e}") from e
    out = []
    for en in root.iter(ATOM + "entry"):
        def t(tag):
            x = en.find(ATOM + tag)
            return (x.text or "").strip() if x is not None and x.text else ""
        link = next((l for l in en.findall(ATOM + "link") if (l.get("type") or "") == "application/x-zim"), None)
        if link is None:
            continue
        href = link.get("href") or ""
        url = href[:-6] if href.endswith(".meta4") else href
        out.append({"name": t("name"), "flavour": t("flavour"), "title": t("title"), "description": t("summary"),
                    "lang": t("language"), "category": t("category"), "url": url, "size": int(link.get("length") or 0) or None,
                    "date": t("updated")[:10], "articles": int(t("articleCount") or 0) or None})
    return out


def _get(url: str, timeout: float = 30) -> httpx.Response:
    r = httpx.get(url, headers={"User-Agent": UA}, timeout=timeout, follow_redirects=True)
    r.raise_for_status()
    return r


def resolve(name: str, flavour: str = "") -> dict:
    """Dernière version d'un paquet dans le catalogue Kiwix (adresse et taille exactes)."""
    try:
        r = httpx.get(f"{catalog_url()}/catalog/v2/entries", params={"name": name, "count": 50},
                      headers={"User-Agent": UA}, timeout=30, follow_redirects=True)
        r.raise_for_status()
        items = parse_opds(r.text)
    except httpx.HTTPError as e:
        raise KnowledgeError(f"Catalogue Kiwix injoignable : {e}") from e
    items = [i for i in items if i["name"] == name and (i["flavour"] or "") == (flavour or "")] or [i for i in items if i["name"] == name]
    if not items:
        raise KnowledgeError(f"Paquet absent du catalogue Kiwix : {name} {flavour}".strip())
    return sorted(items, key=lambda i: i["date"] or "", reverse=True)[0]


def refresh_catalog() -> dict:
    """Actualise taille, date et adresse de chaque paquet proposé."""
    d = load()
    errors = []
    for c in CATALOG:
        key = f"{c['name']}|{c['flavour']}"
        try:
            r = resolve(c["name"], c["flavour"])
            d["catalogCache"][key] = {"url": r["url"], "size": r["size"], "date": r["date"], "articles": r["articles"], "checked": time.time()}
        except KnowledgeError as e:
            errors.append(str(e))
            if "injoignable" in str(e):
                break
    with _LOCK:
        cur = load(); cur["catalogCache"] = d["catalogCache"]; save(cur)
    return {"errors": errors[:3]}


def search_remote(q: str, lang: str = "") -> list[dict]:
    """Recherche libre dans la bibliothèque Kiwix (tous les paquets publiés)."""
    params = {"q": q, "count": 40}
    if lang:
        params["lang"] = lang
    try:
        r = httpx.get(f"{catalog_url()}/catalog/v2/entries", params=params, headers={"User-Agent": UA}, timeout=30, follow_redirects=True)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise KnowledgeError(f"Catalogue Kiwix injoignable : {e}") from e
    return parse_opds(r.text)


def catalog() -> list[dict]:
    d = load()
    have = {(p.get("name"), p.get("flavour") or "") for p in d["packages"].values()}
    out = []
    for c in CATALOG:
        cache = d["catalogCache"].get(f"{c['name']}|{c['flavour']}") or {}
        out.append({**c, "size": cache.get("size"), "date": cache.get("date"), "url": cache.get("url"),
                    "installed": (c["name"], c["flavour"]) in have})
    return out


# ── Téléchargement avec reprise et vérification ───────────────────────────────
def _safe_name(url: str) -> str:
    n = re.sub(r"[^A-Za-z0-9_.-]+", "_", url.split("?")[0].rstrip("/").rsplit("/", 1)[-1])
    if not n.lower().endswith(".zim"):
        raise KnowledgeError("L'adresse ne désigne pas un fichier .zim.")
    return n


def _expected_sha256(url: str) -> str | None:
    """Kiwix publie un fichier .sha256 à côté de chaque paquet ; absent : on se contente des autres vérifications."""
    try:
        r = httpx.get(url + ".sha256", headers={"User-Agent": UA}, timeout=20, follow_redirects=True)
        if r.status_code == 200:
            m = re.search(r"\b([a-fA-F0-9]{64})\b", r.text)
            return m[1].lower() if m else None
    except httpx.HTTPError:
        pass
    return None


def verify_file(path: Path, sha256: str | None, progress=None) -> dict:
    """Une seule lecture : SHA-256 du fichier et somme MD5 interne du ZIM."""
    import struct
    size = path.stat().st_size
    with open(path, "rb") as f:
        h = f.read(80)
        if len(h) < 80 or struct.unpack_from("<I", h)[0] != zim.MAGIC:
            return {"ok": False, "error": "Ce n'est pas un paquet ZIM (en-tête invalide)."}
        pos = struct.unpack_from("<Q", h, 72)[0]
        f.seek(0)
        sha, md5, done = hashlib.sha256(), hashlib.md5(), 0
        tail = b""
        while True:
            chunk = f.read(1 << 22)
            if not chunk:
                break
            sha.update(chunk)
            if done < pos:
                md5.update(chunk[:max(0, pos - done)])
            if done + len(chunk) > pos:
                tail += chunk[max(0, pos - done):]
            done += len(chunk)
            if progress:
                progress({"label": "Vérification", "done": done, "total": size, "speed": 0})
    if sha256 and sha.hexdigest() != sha256.lower():
        return {"ok": False, "error": "Empreinte SHA-256 différente de celle publiée : fichier abîmé."}
    if pos and pos + 16 <= size and md5.digest() != tail[:16]:
        return {"ok": False, "error": "Somme de contrôle interne du paquet incorrecte : fichier abîmé."}
    return {"ok": True, "sha256": sha.hexdigest()}


def download(item: dict, progress=None, cancel: threading.Event | None = None, owner: str | None = None, kit: str | None = None) -> dict:
    """Télécharge un paquet (reprise après coupure grâce au fichier .part), le vérifie puis l'enregistre."""
    if not item.get("url"):
        item = {**item, **resolve(item["name"], item.get("flavour") or "")}
    url = item["url"]
    if not re.match(r"^https?://", url):
        raise KnowledgeError("Adresse de téléchargement invalide.")
    zim_dir().mkdir(parents=True, exist_ok=True)
    dest = zim_dir() / _safe_name(url)
    if dest.exists():
        return register_file(dest, owner, item, kit)
    part = dest.with_name(dest.name + ".part")
    start = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": UA}
    if start:
        headers["Range"] = f"bytes={start}-"
    label = item.get("title") or dest.name
    try:
        with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=httpx.Timeout(30, read=120)) as r:
            if r.status_code == 416:  # déjà complet
                total = start
            else:
                if r.status_code >= 400:
                    raise KnowledgeError(f"Téléchargement impossible (HTTP {r.status_code}).")
                if r.status_code != 206:
                    start = 0
                total = start + int(r.headers.get("content-length") or 0)
                done, t0, last = start, time.time(), 0.0
                with open(part, "ab" if start else "wb") as f:
                    for chunk in r.iter_bytes():  # au fil de l'eau : une coupure ne perd rien
                        if cancel is not None and cancel.is_set():
                            raise KnowledgeError("Téléchargement mis en pause : il reprendra là où il s'est arrêté.")
                        f.write(chunk)
                        done += len(chunk)
                        now = time.time()
                        if progress and now - last > 0.25:
                            last = now
                            progress({"label": label, "done": done, "total": total, "speed": (done - start) / max(now - t0, 1e-3)})
    except httpx.HTTPError as e:
        raise KnowledgeError(f"Connexion interrompue ({e}) : relance pour reprendre le téléchargement.") from e
    size = part.stat().st_size
    if item.get("size") and size != item["size"]:
        if size > item["size"]:
            part.unlink(missing_ok=True)
        raise KnowledgeError(f"Taille inattendue ({size} octets au lieu de {item['size']}).")
    v = verify_file(part, item.get("sha256") or _expected_sha256(url), progress)
    if not v["ok"]:
        part.unlink(missing_ok=True)
        raise KnowledgeError(v["error"] + " Il a été supprimé : relance le téléchargement.")
    part.replace(dest)
    return register_file(dest, owner, {**item, "sha256": v["sha256"], "verified": True}, kit)


# ── Recherche et lecture ──────────────────────────────────────────────────────
def article_link(pid: str, path: str) -> str:
    from urllib.parse import quote
    return f"/api/knowledge/zim/{quote(pid)}/page?path={quote(path)}"


def _anglais(p: dict) -> bool:
    return (p.get("lang") or "").lower()[:2] == "en"


def _classer(cands: list[dict], query: str, query_en: str) -> list[dict]:
    """Les passages les plus utiles d'abord, toutes sources confondues : mots rares de la question retrouvés dans le passage
    et dans le titre, rang donné par la source, puis proximité de sens si le modèle de recherche par le sens est installé."""
    from .kits import embedder
    from .kits.retrieval import tokenize
    mots = [set(tokenize(c["article"])) | set(tokenize(c["text"])) for c in cands]
    for c, m in zip(cands, mots):
        q = set(tokenize(query_en if c["en"] else query)) or {""}
        poids = {t: math.log(1 + len(cands) / (1 + sum(t in x for x in mots))) + 0.1 for t in q}
        titre = set(tokenize(c["article"]))
        c["score"] = (sum(w for t, w in poids.items() if t in m) + 0.6 * sum(w for t, w in poids.items() if t in titre)) / (1.6 * sum(poids.values())) + 0.15 / (1 + c["rang"])
        if len(c["text"]) < 300:        # page de renvoi ou sommaire : passe après un vrai contenu
            c["score"] *= 0.7
    cands = sorted(cands, key=lambda c: -c["score"])[:24]
    if len(cands) > 3 and embedder.installed():
        v = embedder.embed([f"task: search result | query: {query}"] + [f"title: {c['article']} | text: {c['text'][:700]}" for c in cands])
        if v is not None:
            sens = v[1:] @ v[0]
            bas, haut = float(sens.min()), float(sens.max())
            for c, s in zip(cands, sens):
                c["score"] = 0.5 * c["score"] + 0.5 * (float(s) - bas) / (haut - bas + 1e-6)
            cands.sort(key=lambda c: -c["score"])
    return [c for c in cands if c["score"] >= 0.55 * cands[0]["score"]]     # mieux vaut trois bons articles que six moyens


def search_zim(query: str, only: list[str] | None = None, k: int = 3, query_en: str = "") -> list[dict]:
    """Articles pertinents de tous les paquets activés, avec les passages les plus proches de la question.
    `query_en` : la même recherche en anglais, pour les sources anglaises."""
    paquets = enabled_packages(only)
    query_en = (query_en or "").strip() or query

    def chercher(p: dict) -> list[dict]:
        q, out = query_en if _anglais(p) else query, []
        try:
            z = archive(p["id"])
            idx = index_file(p["id"])
            paths = zimindex.chercher(idx, q, k + 2) if p.get("index") == "pret" else z.search(q, k)
        except (KnowledgeError, zim.ZimError, RuntimeError, sqlite3.Error):
            return []
        for rang, path in enumerate(paths):
            try:
                a = z.read(path)
            except (zim.ZimError, RuntimeError, KeyError):
                continue
            if a["text"].strip():
                out.append({"title": f"{a['title']} — {p['title']}", "article": a["title"], "text": zim.best_passages(a["text"], q),
                            "link": article_link(p["id"], a["path"]), "package": p["id"], "packageTitle": p["title"], "path": a["path"], "kind": "zim",
                            "en": _anglais(p), "rang": rang})
        return out
    if len(paquets) > 1:
        with ThreadPoolExecutor(min(8, len(paquets))) as ex:
            cands = [c for r in ex.map(chercher, paquets) for c in r]
        par_source, vus, garde = {}, set(), []
        for c in _classer(cands, query, query_en):       # au plus trois articles par source, pour croiser les points de vue
            cle = c["article"].lower()        # le même article figure dans plusieurs encyclopédies par thème
            if par_source.get(c["package"], 0) < 3 and cle not in vus:
                vus.add(cle)
                par_source[c["package"]] = par_source.get(c["package"], 0) + 1
                garde.append(c)
    else:
        garde = [c for p in paquets for c in chercher(p)]
    return [{x: v for x, v in c.items() if x not in ("en", "rang", "score")} for c in garde[: max(k, 1) * 2]]


def read_article(pid: str, path: str) -> dict:
    if not (load()["packages"].get(pid) or {}).get("enabled", False):
        raise KnowledgeError("Paquet introuvable ou désactivé.")
    z = archive(pid)
    try:
        a = z.read(path)
    except (zim.ZimError, RuntimeError, KeyError) as e:
        raise KnowledgeError(str(e)) from e
    return {"title": a["title"], "path": a["path"], "text": a["text"], "package": pid, "link": article_link(pid, a["path"])}


def find_article(title: str, only: list[str] | None = None) -> dict | None:
    """Article par titre exact ou suggestion (outil lire_article)."""
    for p in enabled_packages(only):
        try:
            z = archive(p["id"])
            for cand in [title.replace(" ", "_"), title, *z.suggest(title, 3)]:
                try:
                    return read_article(p["id"], cand)
                except KnowledgeError:
                    continue
        except KnowledgeError:
            continue
    return None


# ── Collections de documents personnels ───────────────────────────────────────
def _uid(user_or_id) -> str:
    if isinstance(user_or_id, dict):
        return user_or_id["id"]
    return user_or_id or auth.legacy_owner()


def can(item: dict, user_or_id, need: str = "read") -> bool:
    """Droit d'un compte sur une collection (ou une compétence) : propriétaire, partage, ou visibilité « tous »."""
    uid = _uid(user_or_id)
    if auth.owner_of(item) == uid or (isinstance(user_or_id, dict) and user_or_id.get("implicit") and not item.get("owner")):
        return True
    lvl = (item.get("shares") or {}).get(uid) or ("read" if item.get("visibility") == "tous" else None)
    return lvl == "edit" if need == "edit" else bool(lvl) and need == "read"


def collections(user=None) -> list[dict]:
    out = []
    for c in load()["collections"].values():
        if user is None or can(c, user):
            files = collection_files(c["id"])
            out.append({**c, "files": files, "fileCount": len(files) + 0, "bytes": sum(f["size"] for f in files),
                        "mine": user is None or can(c, user, "edit")})
    return sorted(out, key=lambda c: c["name"].lower())


def get_collection(cid: str) -> dict | None:
    return load()["collections"].get(cid)


def _clean_coll(data: dict, host: bool) -> dict:
    name = str(data.get("name") or "").strip()[:80]
    if not name:
        raise KnowledgeError("Donne un nom à la collection.")
    folders = [str(f).strip() for f in data.get("folders") or [] if str(f).strip()]
    if folders and not host:
        raise KnowledgeError("Seul un compte avec accès à la machine hôte peut relier des dossiers.")
    bad = [f for f in folders if not Path(f).is_dir()]
    if bad:
        raise KnowledgeError("Dossier introuvable : " + ", ".join(bad))
    vis = data.get("visibility") if data.get("visibility") in ("privé", "tous") else "privé"
    return {"name": name, "description": str(data.get("description") or "").strip()[:400], "folders": folders, "visibility": vis}


def create_collection(data: dict, owner: str | None, host: bool = False, kit: str | None = None) -> dict:
    c = {"id": uuid.uuid4().hex[:10], **_clean_coll(data, host), "owner": owner, "shares": {}, "created": time.time(), "kit": kit}
    with _LOCK:
        d = load(); d["collections"][c["id"]] = c; save(d)
    coll_dir(c["id"]).mkdir(parents=True, exist_ok=True)
    return c


def update_collection(cid: str, data: dict, host: bool = False) -> dict:
    with _LOCK:
        d = load()
        c = d["collections"].get(cid)
        if not c:
            raise KnowledgeError("Collection introuvable.")
        merged = _clean_coll({**c, **data, "folders": data.get("folders", c.get("folders"))}, host or data.get("folders") == c.get("folders"))
        c.update(merged)
        save(d)
        return c


def delete_collection(cid: str) -> None:
    from .kits import docs
    with _LOCK:
        d = load()
        if not d["collections"].pop(cid, None):
            raise KnowledgeError("Collection introuvable.")
        save(d)
    folder = coll_dir(cid)
    if folder.exists():
        prefix = str(folder)
        idx = docs.index()
        idx.remove(lambda x: str(x["file"]).startswith(prefix)); idx.save()
        shutil.rmtree(folder, ignore_errors=True)


def coll_dir(cid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{6,32}", cid or ""):
        raise KnowledgeError("identifiant invalide")
    return coll_root() / cid


def collection_files(cid: str) -> list[dict]:
    d = coll_dir(cid)
    if not d.exists():
        return []
    return sorted(({"name": f.name, "size": f.stat().st_size} for f in d.iterdir() if f.is_file() and not f.name.endswith(".tmp")),
                  key=lambda f: f["name"].lower())


def add_file(cid: str, name: str, data: bytes) -> dict:
    from .kits import docs
    if not get_collection(cid):
        raise KnowledgeError("Collection introuvable.")
    r = docs.add_upload(name, data, folder=coll_dir(cid))
    if not r["ok"]:
        raise KnowledgeError(r["error"])
    return r


def remove_file(cid: str, name: str) -> None:
    from .kits import docs
    f = (coll_dir(cid) / Path(name).name)
    idx = docs.index()
    idx.remove(lambda x: x["file"] == str(f)); idx.save()
    f.unlink(missing_ok=True)


def index_folders(global_folders: list[str]) -> list[str]:
    """Dossiers à indexer : ceux de la bibliothèque, plus ceux reliés à des collections."""
    extra = [f for c in load()["collections"].values() for f in c.get("folders") or []]
    return list(dict.fromkeys([*global_folders, *extra]))


def _in(file: str, c: dict) -> bool:
    f = os.path.normcase(str(file))
    roots = [str(coll_root() / c["id"]), *(c.get("folders") or [])]
    return any(f.startswith(os.path.normcase(r.rstrip("\\/")) + os.sep) for r in roots)


def doc_filter(user_or_id):
    """Filtre de la bibliothèque : les fichiers d'une collection privée ne sont visibles que de ceux qui y ont accès."""
    hidden = [c for c in load()["collections"].values() if not can(c, user_or_id)]
    root = os.path.normcase(str(coll_root()))
    hidden_roots = [os.path.normcase(str(coll_root() / c["id"])) + os.sep for c in hidden]
    if not hidden_roots:
        return None
    return lambda d: not (os.path.normcase(d["file"]).startswith(root) and any(os.path.normcase(d["file"]).startswith(h) for h in hidden_roots))


def search_docs(query: str, k: int = 5, user_or_id=None, only: list[str] | None = None) -> list[dict]:
    """Bibliothèque (filtrée selon les droits) ou seulement certaines collections."""
    from .kits import docs
    if only is not None:
        cols = [c for c in load()["collections"].values() if c["id"] in only and can(c, user_or_id)]
        if not cols:
            return []
        return docs.search(query, k, flt=lambda d: any(_in(d["file"], c) for c in cols))
    return docs.search(query, k, flt=doc_filter(user_or_id))


def search_sources(query: str, refs: list[str], user_or_id=None, k: int = 4) -> list[dict]:
    """Sources liées à une compétence : « docs » (toute la bibliothèque), « collection:<id> », « zim:<id> »."""
    out = []
    cols = [r.split(":", 1)[1] for r in refs if r.startswith("collection:")]
    zims = [r.split(":", 1)[1] for r in refs if r.startswith("zim:")]
    if "docs" in refs:
        out += [{**h, "kind": "doc"} for h in search_docs(query, k, user_or_id)]
    elif cols:
        out += [{**h, "kind": "doc"} for h in search_docs(query, k, user_or_id, only=cols)]
    if zims:
        out += search_zim(query, zims, k=2)
    return out


def describe_ref(ref: str) -> str:
    d = load()
    if ref == "docs":
        return "Bibliothèque de documents"
    kind, _, rid = ref.partition(":")
    if kind == "collection":
        return "Collection « " + (d["collections"].get(rid) or {}).get("name", rid) + " »"
    if kind == "zim":
        return (d["packages"].get(rid) or {}).get("title", rid)
    return ref


ENGINE_HELP = "Il manque le module « zstandard » : relance l'installation de Seydam pour lire les paquets récents."


def status() -> dict:
    return {"backend": zim.backend_name(), "libzim": zim.libzim_available(), "zstd": zim.zstd_available() or zim.libzim_available(),
            "engineHelp": None if zim.libzim_available() or zim.zstd_available() else ENGINE_HELP}
