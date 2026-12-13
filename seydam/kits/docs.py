"""Kit Documents : coffre Obsidian, dossiers et fichiers importés — indexés, recherchés, cités."""
from __future__ import annotations

import html
import io
import json
import os
import re
import sys
import threading
from pathlib import Path

from ..config import P
from .retrieval import Index

TEXT_EXT = {".md", ".markdown", ".txt", ".rst", ".org", ".tex", ".html", ".htm", ".csv", ".tsv", ".json", ".yaml", ".yml", ".toml", ".ini", ".xml",
            ".js", ".mjs", ".ts", ".tsx", ".jsx", ".py", ".java", ".kt", ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".sql",
            ".sh", ".ps1", ".erl", ".ex", ".swift", ".r", ".m"}
DOC_EXT = TEXT_EXT | {".pdf", ".docx", ".docm", ".odt", ".rtf", ".xlsx", ".xlsm", ".xls", ".ods", ".pptx", ".odp"}
SKIP_DIRS = {".obsidian", ".git", "node_modules", ".trash", "__pycache__", ".venv", "venv", "dist", "build"}

_index: Index | None = None
_meta_lock = threading.Lock()
status = {"indexing": False, "files": 0, "chunks": 0, "done": 0, "total": 0, "lastError": None}


def index() -> Index:
    global _index
    if _index is None:
        _index = Index(P.index / "docs.json")
    return _index


def obsidian_vaults() -> list[str]:
    """Coffres Obsidian déclarés sur la machine."""
    if sys.platform == "win32":
        cfg = Path(os.environ.get("APPDATA", "")) / "obsidian" / "obsidian.json"
    elif sys.platform == "darwin":
        cfg = Path.home() / "Library/Application Support/obsidian/obsidian.json"
    else:
        cfg = Path.home() / ".config/obsidian/obsidian.json"
    try:
        return [v["path"] for v in json.loads(cfg.read_text(encoding="utf-8"))["vaults"].values() if Path(v["path"]).exists()]
    except (OSError, ValueError, KeyError):
        return []


def html_to_text(h: str) -> str:
    h = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header|aside|form)\b.*?</\1>", " ", h)
    h = re.sub(r"(?i)<(br|/p|/div|/li|/h\d|/tr)[^>]*>", "\n", h)
    h = html.unescape(re.sub(r"<[^>]+>", " ", h))
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", h)).strip()


def read_bytes(name: str, data: bytes) -> str | None:
    ext = Path(name).suffix.lower()
    from .. import office
    if ext in office.OFFICE_EXT - {".csv", ".tsv"}:  # PDF, Word, Excel, PowerPoint, OpenDocument, RTF
        return office.read(name, data)
    if ext not in TEXT_EXT:
        return None
    t = data.decode("utf-8", "replace")
    return html_to_text(t) if ext in (".html", ".htm") else t


def read_file(f: Path) -> str | None:
    if f.suffix.lower() not in DOC_EXT or f.stat().st_size > (60e6 if f.suffix.lower() == ".pdf" else 8e6):
        return None
    return read_bytes(f.name, f.read_bytes())


def chunk(text: str, file: str) -> list[dict]:
    """Découpe par titres Markdown, puis blocs de ~1000 caractères avec recouvrement."""
    base = Path(file).name
    body = re.sub(r"^---\n.*?\n---\n", "", text, flags=re.S)  # frontmatter Obsidian
    sections, heading, buf = [], "", []
    for line in body.splitlines():
        m = re.match(r"^#{1,4}\s+(.*)", line)
        if m:
            if "".join(buf).strip():
                sections.append((heading, "\n".join(buf)))
            heading, buf = m[1].strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append((heading, "\n".join(buf)))
    out = []
    for h, t in sections:
        t = t.strip()
        for i in range(0, len(t), 1000):
            piece = t[max(0, i - 200): i + 1000].strip()
            if len(piece) >= 12:
                out.append({"title": f"{base} › {h}" if h else base, "text": piece, "file": file})
    return out


def _walk(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in filenames:
            if Path(fn).suffix.lower() in DOC_EXT:
                yield Path(dirpath) / fn


def reindex(folders: list[str]) -> dict:
    """(Ré)indexe les dossiers + la bibliothèque ; seuls les fichiers modifiés sont retraités."""
    if status["indexing"]:
        return status
    status.update(indexing=True, lastError=None)
    try:
        idx = index()
        meta_file = P.index / "docs-files.json"
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        P.library.mkdir(parents=True, exist_ok=True)
        roots = [Path(r) for r in dict.fromkeys([str(P.library), *folders]) if Path(r).exists()]
        files = [str(f) for r in roots for f in _walk(r)]
        seen = set(files)
        idx.remove(lambda d: d["file"] not in seen)
        meta = {k: v for k, v in meta.items() if k in seen}
        changed = [f for f in files if meta.get(f) != os.path.getmtime(f)]
        status.update(total=len(changed), done=0)
        for n, f in enumerate(changed, 1):
            try:
                text = read_file(Path(f))
                idx.remove(lambda d, f=f: d["file"] == f)
                if text and text.strip():
                    idx.add(chunk(text, f))
                meta[f] = os.path.getmtime(f)
            except Exception as e:  # noqa: BLE001
                status["lastError"] = f"{Path(f).name} : {e}"
            status["done"] = n
            if n % 50 == 0:
                idx.save(); meta_file.write_text(json.dumps(meta), encoding="utf-8")
        idx.save()
        P.index.mkdir(parents=True, exist_ok=True)
        meta_file.write_text(json.dumps(meta), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        status["lastError"] = str(e)
    finally:
        status["indexing"] = False
        counts()
    return status


def counts() -> dict:
    idx = index()
    status["chunks"] = len(idx.docs)
    status["files"] = len({d["file"] for d in idx.docs})
    return status


def add_upload(name: str, data: bytes, folder: Path | None = None) -> dict:
    """Fichier ajouté à la bibliothèque (ou au dossier d'une collection), indexé tout de suite."""
    safe = re.sub(r'[<>:"|?*\\/]', "_", Path(name).name)
    folder = folder or P.library
    dest = folder / safe
    folder.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    text = read_bytes(safe, data)
    if not text or not text.strip():
        return {"ok": False, "error": "Format non pris en charge ou fichier sans texte extractible."}
    idx = index()
    idx.remove(lambda d: d["file"] == str(dest))
    pieces = chunk(text, str(dest))
    idx.add(pieces)
    idx.save()
    return {"ok": True, "file": str(dest), "chunks": len(pieces)}


def search(query: str, k: int = 5, flt=None) -> list[dict]:
    return [{"title": d["title"], "file": d["file"], "text": d["text"], "score": d["score"], "lexical": d["lexical"], "semantic": d["semantic"]}
            for d in index().search(query, k, flt)]
