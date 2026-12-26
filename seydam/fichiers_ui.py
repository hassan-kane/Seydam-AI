"""Fichiers de l'interface : compressés, et renvoyés seulement quand ils ont changé.

Le navigateur garde sa copie mais la fait vérifier à chaque ouverture (« no-cache » + empreinte) : une mise à jour de Seydam est vue
tout de suite, et sinon la réponse tient en quelques octets. Avant, tout (2,5 Mo) repartait à chaque page, ce qui se sentait sur téléphone.
"""
from __future__ import annotations

import gzip
import hashlib
import mimetypes
from pathlib import Path

from fastapi import Request
from fastapi.responses import Response

TEXTE = {".js", ".mjs", ".css", ".html", ".json", ".svg", ".webmanifest", ".txt"}
_vus: dict[Path, tuple] = {}   # chemin → (date, taille, empreinte, contenu, compressé ou None)


def _charger(f: Path) -> tuple:
    s = f.stat()
    v = _vus.get(f)
    if not v or v[:2] != (s.st_mtime_ns, s.st_size):
        b = f.read_bytes()
        z = gzip.compress(b, 6, mtime=0) if f.suffix in TEXTE and len(b) > 1000 else None
        v = _vus[f] = (s.st_mtime_ns, s.st_size, hashlib.sha256(b).hexdigest()[:20], b, z)
    return v


def servir(req: Request, f: Path, cache: str = "no-cache") -> Response:
    _, _, empreinte, brut, zip_ = _charger(f)
    h = {"Cache-Control": cache, "ETag": f'W/"{empreinte}"'}
    if zip_:
        h["Vary"] = "Accept-Encoding"
    if any(x.strip().removeprefix("W/") == f'"{empreinte}"' for x in req.headers.get("if-none-match", "").split(",")):
        return Response(status_code=304, headers=h)
    if zip_ and "gzip" in req.headers.get("accept-encoding", ""):
        brut, h["Content-Encoding"] = zip_, "gzip"
    genre = {".js": "text/javascript", ".mjs": "text/javascript", ".webmanifest": "application/manifest+json", ".woff2": "font/woff2", ".txt": "text/plain", "": "text/plain"}.get(f.suffix)
    return Response(brut, headers=h, media_type=genre or mimetypes.guess_type(f.name)[0] or "application/octet-stream")
