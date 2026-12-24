"""Lecture des paquets Kiwix .zim (Wikipédia, Wiktionnaire, Stack Exchange, médecine…) hors ligne.

Deux moteurs, même interface (``open_zim``) :
- **libzim** (bibliothèque officielle d'openZIM, roues précompilées pour Windows, Linux et macOS) : recherche plein texte
  dans l'index Xapian du paquet, suggestions de titres, lecture des articles, vérification de la somme de contrôle.
- **lecteur intégré** (repli, Python pur) quand libzim n'est pas installable : lit le format ZIM directement
  (clusters non compressés, xz, et zstd si le module « zstandard » est présent). L'index Xapian n'étant pas lisible
  sans libzim, la recherche se fait sur les **titres** (préfixes et mots), puis les candidats sont classés selon leur texte.
"""
from __future__ import annotations

import hashlib
import html
import json
import lzma
import re
import struct
import threading
from collections import OrderedDict
from pathlib import Path

MAGIC = 72173914
NO_PAGE = 0xFFFFFFFF
NO_POS = 0xFFFFFFFFFFFFFFFF
REDIRECT, LINKTARGET, DELETED = 0xFFFF, 0xFFFE, 0xFFFD
TEXT_MIMES = ("text/html", "text/plain", "text/markdown")


class ZimError(Exception):
    pass


def libzim_available() -> bool:
    try:
        import libzim.reader  # noqa: F401
        return True
    except ImportError:
        return False


def zstd_available() -> bool:
    try:
        import zstandard  # noqa: F401
        return True
    except ImportError:
        return False


def backend_name() -> str:
    return "libzim" if libzim_available() else "intégré"


def html_to_text(raw: bytes | str) -> str:
    from .kits.docs import html_to_text as h2t
    t = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    return h2t(t)


def best_passages(text: str, query: str, n: int = 2, size: int = 900) -> str:
    """Les passages d'un article qui recouvrent le mieux la question (début de l'article si aucun)."""
    from .kits.retrieval import tokenize
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 40]
    blocks, buf = [], ""
    for p in paras:
        if len(buf) + len(p) > size and len(buf) > size // 4:    # un titre seul ne fait pas un passage
            blocks.append(buf); buf = ""
        buf = (buf + "\n" + p).strip()
    if buf:
        blocks.append(buf)
    if not blocks:
        return text[:size * n].strip()
    q = set(tokenize(query))
    scored = sorted(((len(q & set(tokenize(b))), -i, b) for i, b in enumerate(blocks)), reverse=True)
    picked = [s for s in scored[:n] if s[0] > 0] or [(0, 0, blocks[0])]
    picked.sort(key=lambda s: -s[1])  # ordre de l'article
    return "\n[…]\n".join(s[2][:size] for s in picked)


def page_cours(path: str) -> str | None:
    """Cours LibreTexts : « index/page_12 » n'est qu'un renvoi, le texte est dans « content/page_content_12.json »."""
    m = re.fullmatch(r"index/page_(\d+)", path)
    return f"content/page_content_{m[1]}.json" if m else None


def html_cours(titre: str, brut: bytes) -> bytes:
    try:
        corps = json.loads(brut).get("htmlBody") or ""
    except (ValueError, AttributeError):
        return b""
    return f"<html><body><h1>{html.escape(titre)}</h1>{corps}</body></html>".encode()


# ── Lecteur intégré (format ZIM, Python pur) ──────────────────────────────────
class PureZim:
    """Lecteur ZIM minimal : en-tête, entrées, redirections, clusters (aucune, xz, zstd), titres et métadonnées."""

    backend = "intégré"

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.f = open(self.path, "rb")
        h = self.f.read(80)
        if len(h) < 80 or struct.unpack_from("<I", h)[0] != MAGIC:
            self.f.close()
            raise ZimError("Ce fichier n'est pas un paquet ZIM valide.")
        self.major, self.minor = struct.unpack_from("<HH", h, 4)
        self.uuid = h[8:24].hex()
        (self.entry_count, self.cluster_count, self.url_ptr, self.title_ptr, self.cluster_ptr, self.mime_pos,
         self.main_page, _layout, self.checksum_pos) = struct.unpack_from("<IIQQQQIIQ", h, 24)
        self.size = self.path.stat().st_size
        self.mimes = self._mimes()
        self.new_ns = self.major >= 6 and self.minor >= 1
        self.ns = "C" if self.new_ns else "A"
        self._clusters: OrderedDict[int, tuple[bytes, list[int]]] = OrderedDict()
        self._titles: list[int] | None = None

    def close(self) -> None:
        self.f.close()

    def _read(self, pos: int, n: int) -> bytes:
        with self.lock:
            self.f.seek(pos)
            return self.f.read(n)

    def _mimes(self) -> list[str]:
        raw = self._read(self.mime_pos, 8192)
        out = []
        for s in raw.split(b"\0"):
            if not s:
                break
            out.append(s.decode("utf-8", "replace"))
        return out

    def _dirent(self, idx: int) -> dict:
        if not 0 <= idx < self.entry_count:
            raise ZimError("entrée hors limites")
        pos = struct.unpack("<Q", self._read(self.url_ptr + 8 * idx, 8))[0]
        raw = self._read(pos, 4096)
        mime, plen, ns = struct.unpack_from("<HBc", raw, 0)
        d = {"index": idx, "ns": ns.decode("latin-1"), "mime": mime}
        off = 8
        if mime == REDIRECT:
            d["redirect"] = struct.unpack_from("<I", raw, off)[0]; off += 4
        elif mime not in (LINKTARGET, DELETED):
            d["cluster"], d["blob"] = struct.unpack_from("<II", raw, off); off += 8
        while raw.count(b"\0", off) < 2 and len(raw) < 65536:  # titre très long : on relit plus loin
            raw = self._read(pos, len(raw) * 2)
        end = raw.index(b"\0", off)
        d["url"] = raw[off:end].decode("utf-8", "replace")
        end2 = raw.index(b"\0", end + 1)
        d["title"] = raw[end + 1:end2].decode("utf-8", "replace") or d["url"]
        d["mimetype"] = self.mimes[mime] if mime < len(self.mimes) else ""
        return d

    def _cluster(self, n: int) -> tuple[bytes, list[int]]:
        if n in self._clusters:
            self._clusters.move_to_end(n)
            return self._clusters[n]
        start = struct.unpack("<Q", self._read(self.cluster_ptr + 8 * n, 8))[0]
        end = struct.unpack("<Q", self._read(self.cluster_ptr + 8 * (n + 1), 8))[0] if n + 1 < self.cluster_count else self.checksum_pos
        raw = self._read(start, end - start)
        info, body = raw[0], raw[1:]
        comp, ext = info & 0x0F, bool(info & 0x10)
        if comp in (0, 1):
            data = body
        elif comp == 4:
            data = lzma.LZMADecompressor().decompress(body)
        elif comp == 5:
            try:
                import zstandard
            except ImportError as e:
                raise ZimError("Il manque le module « zstandard » : relance l'installation de Seydam pour lire ce paquet.") from e
            data = zstandard.ZstdDecompressor().decompressobj().decompress(body)
        else:
            raise ZimError(f"Compression de cluster non prise en charge ({comp}).")
        w = 8 if ext else 4
        first = struct.unpack_from("<Q" if ext else "<I", data, 0)[0]
        offs = list(struct.unpack_from(("<%dQ" if ext else "<%dI") % (first // w), data, 0))
        self._clusters[n] = (data, offs)
        if len(self._clusters) > 6:
            self._clusters.popitem(last=False)
        return data, offs

    def _blob(self, d: dict) -> bytes:
        data, offs = self._cluster(d["cluster"])
        b = d["blob"]
        return data[offs[b]:offs[b + 1]]

    def _resolve(self, d: dict) -> dict:
        for _ in range(16):
            if d["mime"] != REDIRECT:
                return d
            d = self._dirent(d["redirect"])
        raise ZimError("Trop de redirections.")

    def _find(self, ns: str, url: str) -> dict | None:
        key = (ns + url).encode("utf-8")
        lo, hi = 0, self.entry_count
        while lo < hi:
            mid = (lo + hi) // 2
            d = self._dirent(mid)
            k = (d["ns"] + d["url"]).encode("utf-8")
            if k == key:
                return d
            if k < key:
                lo = mid + 1
            else:
                hi = mid
        return None

    # ── interface commune ──
    def metadata(self) -> dict:
        out = {}
        for k in ("Title", "Description", "Language", "Creator", "Publisher", "Date", "Name", "Flavour", "Tags", "Source", "License"):
            d = self._find("M", k)
            if d and d["mime"] < len(self.mimes):
                out[k] = self._blob(d).decode("utf-8", "replace")
        return out

    @property
    def article_count(self) -> int:
        t = self._title_list()
        if len(t) > 5000:
            return len(t)
        return sum(1 for i in t if (d := self._dirent(i))["ns"] == self.ns and d["mime"] < len(self.mimes))

    def main_path(self) -> str | None:
        if self.main_page != NO_PAGE:
            d = self._resolve(self._dirent(self.main_page))
            return d["url"]
        d = self._find("W", "mainPage")
        return self._resolve(d)["url"] if d else None

    def _title_list(self) -> list[int]:
        """Indices des articles triés par titre (liste d'en-tête, ou listing « X/listing/titleOrdered » des ZIM récents)."""
        if self._titles is None:
            if self.title_ptr not in (0, NO_POS):
                raw = self._read(self.title_ptr, 4 * self.entry_count)
                idx = list(struct.unpack("<%dI" % self.entry_count, raw))
            else:
                d = self._find("X", "listing/titleOrdered/v1") or self._find("X", "listing/titleOrdered/v0")
                raw = self._blob(d) if d else b""
                idx = list(struct.unpack("<%dI" % (len(raw) // 4), raw))
            self._titles = idx
        return self._titles

    def _title_key(self, i: int) -> tuple[str, str]:
        d = self._dirent(i)  # ordre du format : espace de noms, puis titre
        return d["ns"], d["title"]

    def suggest(self, query: str, k: int = 10) -> list[str]:
        """Titres commençant par la requête (respect de la casse du paquet, puis première lettre en majuscule)."""
        titles = self._title_list()
        out: list[str] = []
        q = query.strip()
        for variant in dict.fromkeys([q, q[:1].upper() + q[1:], q.capitalize(), q.lower()]):
            if not variant:
                continue
            lo, hi = 0, len(titles)
            while lo < hi:
                mid = (lo + hi) // 2
                if self._title_key(titles[mid]) < (self.ns, variant):
                    lo = mid + 1
                else:
                    hi = mid
            for i in titles[lo:lo + k * 2]:
                d = self._dirent(i)
                if d["ns"] != self.ns or not d["title"].startswith(variant):
                    break
                if d["mime"] < len(self.mimes) and d["url"] not in out:
                    out.append(d["url"])
            if len(out) >= k:
                break
        return out[:k]

    def search(self, query: str, k: int = 5) -> list[str]:
        """Sans index plein texte : titres proches de la requête (expression entière puis chaque mot), classés par leur texte."""
        from .kits.retrieval import tokenize
        words = [w for w in re.findall(r"\w[\w'-]*", query) if len(w) > 2]
        cands: list[str] = []
        for q in [query, *sorted(words, key=len, reverse=True)]:
            for p in self.suggest(q, 8):
                if p not in cands:
                    cands.append(p)
            if len(cands) >= 30:
                break
        if len(self._title_list()) <= 5000:  # petit paquet : on peut parcourir tous les articles
            for i in self._title_list():
                d = self._dirent(i)
                if d["ns"] == self.ns and d["mime"] < len(self.mimes) and d["url"] not in cands:
                    cands.append(d["url"])
        qt = set(tokenize(query))
        scored = []
        for p in cands[:300]:
            try:
                art = self.read(p)
            except ZimError:
                continue
            tt = tokenize(art["title"])
            body = set(tokenize(art["text"][:20000]))
            s = 3 * len(qt & set(tt)) + len(qt & body)
            if s > 0:
                scored.append((s, p))
        scored.sort(key=lambda x: -x[0])
        return [p for _, p in scored[:k]]

    def read(self, path: str) -> dict:
        d = self._find(self.ns, path) or (self._find("A", path) if self.ns != "A" else None)
        if not d:
            raise ZimError(f"Article introuvable : {path}")
        d = self._resolve(d)
        raw = self._blob(d)
        if (cours := page_cours(d["url"])) and (j := self._find(d["ns"], cours)):
            raw = html_cours(d["title"], self._blob(j)) or raw
        text = html_to_text(raw) if d["mimetype"].startswith("text/html") else raw.decode("utf-8", "replace") if d["mimetype"].startswith("text/") else ""
        return {"path": d["url"], "title": d["title"], "mimetype": d["mimetype"], "html": raw if d["mimetype"].startswith("text/") else b"",
                "text": text, "raw": raw}

    def has_fulltext(self) -> bool:
        return False

    def verify(self, progress=None) -> bool:
        return verify_checksum(self.path, progress)


# ── libzim ────────────────────────────────────────────────────────────────────
class LibZim:
    backend = "libzim"

    def __init__(self, path: str | Path):
        from libzim.reader import Archive
        self.path = Path(path)
        try:
            self.a = Archive(str(path))
        except RuntimeError as e:
            raise ZimError(f"Paquet ZIM illisible : {e}") from e
        self.uuid = str(self.a.uuid)

    def close(self) -> None:
        self.a = None

    def metadata(self) -> dict:
        out = {}
        for k in self.a.metadata_keys:
            if k.startswith("Illustration"):
                continue
            try:
                out[k] = bytes(self.a.get_metadata(k)).decode("utf-8", "replace")
            except (RuntimeError, KeyError):
                pass
        return out

    @property
    def article_count(self) -> int:
        return self.a.article_count

    def main_path(self) -> str | None:
        try:
            e = self.a.main_entry
            while e.is_redirect:
                e = e.get_redirect_entry()
            return e.path
        except RuntimeError:
            return None

    def suggest(self, query: str, k: int = 10) -> list[str]:
        from libzim.suggestion import SuggestionSearcher
        res = list(SuggestionSearcher(self.a).suggest(query).get_results(0, k))
        if res or self.a.has_title_index or self.a.article_count > 5000:
            return res
        q = query.strip().lower()  # petit paquet sans index de titres : parcours direct
        return [e.path for e in self.a.iter_by_title() if not e.is_redirect and e.title.lower().startswith(q)][:k]

    def _scan(self, query: str, k: int) -> list[str]:
        """Petit paquet sans index plein texte : lecture de chaque article et recouvrement de mots."""
        from .kits.retrieval import tokenize
        qt = set(tokenize(query))
        scored = []
        for e in self.a.iter_by_title():
            if e.is_redirect:
                continue
            art = self.read(e.path)
            s = 3 * len(qt & set(tokenize(art["title"]))) + len(qt & set(tokenize(art["text"][:20000])))
            if s:
                scored.append((s, e.path))
        return [p for _, p in sorted(scored, key=lambda x: -x[0])[:k]]

    def has_fulltext(self) -> bool:
        return bool(self.a.has_fulltext_index)

    def search(self, query: str, k: int = 5) -> list[str]:
        if self.a.has_fulltext_index:
            from libzim.search import Query, Searcher
            res = list(Searcher(self.a).search(Query().set_query(query)).get_results(0, k))
            if res:
                return res
        if self.a.article_count <= 5000:
            return self._scan(query, k)
        return self.suggest(query, k)

    def read(self, path: str) -> dict:
        try:
            e = self.a.get_entry_by_path(path)
        except KeyError as ex:
            raise ZimError(f"Article introuvable : {path}") from ex
        for _ in range(16):
            if not e.is_redirect:
                break
            e = e.get_redirect_entry()
        it = e.get_item()
        raw = bytes(it.content)
        if cours := page_cours(e.path):
            try:
                raw = html_cours(e.title, bytes(self.a.get_entry_by_path(cours).get_item().content)) or raw
            except KeyError:
                pass
        mt = it.mimetype or ""
        text = html_to_text(raw) if mt.startswith("text/html") else raw.decode("utf-8", "replace") if mt.startswith("text/") else ""
        return {"path": e.path, "title": e.title, "mimetype": mt, "html": raw if mt.startswith("text/") else b"", "text": text, "raw": raw}

    def verify(self, progress=None) -> bool:
        return bool(self.a.check())


def open_zim(path: str | Path, prefer: str = "auto"):
    """Ouvre un paquet avec libzim si disponible, sinon avec le lecteur intégré."""
    if prefer != "pure" and libzim_available():
        return LibZim(path)
    return PureZim(path)


def verify_checksum(path: str | Path, progress=None) -> bool:
    """Somme de contrôle MD5 interne du ZIM (16 octets à la position indiquée par l'en-tête)."""
    path = Path(path)
    with open(path, "rb") as f:
        h = f.read(80)
        if len(h) < 80 or struct.unpack_from("<I", h)[0] != MAGIC:
            return False
        pos = struct.unpack_from("<Q", h, 72)[0]
        if pos in (0, NO_POS) or pos + 16 > path.stat().st_size:
            return False
        f.seek(0)
        md5, done = hashlib.md5(), 0
        while done < pos:
            chunk = f.read(min(1 << 22, pos - done))
            if not chunk:
                return False
            md5.update(chunk); done += len(chunk)
            if progress:
                progress(done, pos)
        return md5.digest() == f.read(16)


def is_zim(path: str | Path) -> bool:
    try:
        with open(path, "rb") as f:
            return struct.unpack("<I", f.read(4))[0] == MAGIC
    except (OSError, struct.error):
        return False
