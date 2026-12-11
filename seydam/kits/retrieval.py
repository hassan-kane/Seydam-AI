"""Index de recherche hybride : BM25 (mots-clés) + embeddings (sens), fusionnés par RRF."""
from __future__ import annotations

import json
import math
import re
import threading
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np

from . import embedder

STOP = set(("le la les un une des de du et ou au aux en dans pour par sur avec sans ce cet cette ces que qui quoi dont est sont ete etre "
            "avoir ai as avons ont il elle ils elles on nous vous je tu me te se ne pas plus moins tres son sa ses leur leurs mon ma mes "
            "ton ta tes notre votre the an of to in on for and or is are was were be been it this that with as at by from what which how "
            "why when where who do does can could would should").split())
_SUFFIX = re.compile(r"(issement|ement|ation|ateur|ment|abl|iqu|ion|eur|eus)$")


def _stem(w: str) -> str:
    """Racinisation légère : pluriel, puis e muet, puis suffixes courants (trames = trame = tram)."""
    w = re.sub(r"[sx]$", "", w)
    w = re.sub(r"e+$", "", w)
    r = _SUFFIX.sub("", w)
    return r if len(r) >= 3 else w


def tokenize(s: str) -> list[str]:
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    out = []
    for w in re.split(r"[^a-z0-9]+", s):
        if len(w) > 1 and w not in STOP:
            out.append(w if len(w) <= 4 or w.isdigit() else _stem(w))
    return out


def overlap(query: str, text: str) -> bool:
    """Recouvrement de mots suffisant (au moins 2 mots et la moitié de la question) : repli quand la recherche par le sens est indisponible."""
    q, d = set(tokenize(query)), set(tokenize(text))
    return len(q) > 0 and len(q & d) >= max(2, len(q) / 2)


class Index:
    """Passages {title, text, ...métadonnées} persistés en JSON (+ vecteurs en .npy)."""

    def __init__(self, file: Path):
        self.file = Path(file)
        self.lock = threading.RLock()
        self.docs: list[dict] = []
        self.vecs: list[np.ndarray | None] = []
        try:
            docs = json.loads(self.file.read_text(encoding="utf-8"))
            vecs = np.load(self.file.with_suffix(".npy")) if self.file.with_suffix(".npy").exists() else None
            for i, d in enumerate(docs):
                v = vecs[i] if vecs is not None and d.pop("_hasVec", False) and i < len(vecs) else None
                self._add(d, v)
        except (OSError, ValueError):
            pass

    def _add(self, d: dict, vec) -> None:
        d["_tf"] = Counter(tokenize((d.get("title") or "") + " " + d["text"]))
        d["_len"] = sum(d["_tf"].values())
        self.docs.append(d)
        self.vecs.append(vec)

    def add(self, items: list[dict]) -> None:
        vecs = embedder.embed([f"title: {d.get('title') or 'none'} | text: {d['text']}" for d in items]) if items else None
        with self.lock:
            for i, d in enumerate(items):
                self._add(dict(d), vecs[i] if vecs is not None else None)

    def remove(self, pred) -> None:
        with self.lock:
            keep = [(d, v) for d, v in zip(self.docs, self.vecs) if not pred(d)]
            self.docs, self.vecs = [k[0] for k in keep], [k[1] for k in keep]

    def save(self) -> None:
        with self.lock:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            out = [{**{k: v for k, v in d.items() if not k.startswith("_")}, "_hasVec": self.vecs[i] is not None} for i, d in enumerate(self.docs)]
            self.file.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
            dims = next((v.shape[0] for v in self.vecs if v is not None), 0)
            if dims:
                np.save(self.file.with_suffix(".npy"), np.stack([v if v is not None else np.zeros(dims, np.float32) for v in self.vecs]))

    def _bm25(self, query: str, flt) -> list[tuple[int, float]]:
        q = set(tokenize(query))
        n = len(self.docs)
        avg = sum(d["_len"] for d in self.docs) / max(n, 1) or 1
        df = {t: sum(1 for d in self.docs if t in d["_tf"]) for t in q}
        scores = []
        for i, d in enumerate(self.docs):
            if flt and not flt(d):
                continue
            s = 0.0
            for t in q:
                f = d["_tf"].get(t)
                if f:
                    idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    s += idf * f * 2.4 / (f + 1.4 * (0.25 + 0.75 * d["_len"] / avg))
            if s > 0:
                scores.append((i, s))
        return sorted(scores, key=lambda x: -x[1])[:50]

    def search(self, query: str, k: int = 5, flt=None) -> list[dict]:
        with self.lock:
            if not self.docs:
                return []
            lex = self._bm25(query, flt)
            sem = []
            if any(v is not None for v in self.vecs):
                qv = embedder.embed([f"task: search result | query: {query}"])
                if qv is not None:
                    idx = [i for i, v in enumerate(self.vecs) if v is not None and (not flt or flt(self.docs[i]))]
                    if idx:
                        sims = np.stack([self.vecs[i] for i in idx]) @ qv[0]
                        sem = sorted([(idx[j], float(s)) for j, s in enumerate(sims) if s > 0.3], key=lambda x: -x[1])[:50]
            rrf: dict[int, float] = {}
            for rank, (i, _) in enumerate(lex):
                rrf[i] = rrf.get(i, 0) + 1 / (60 + rank)
            for rank, (i, _) in enumerate(sem):
                rrf[i] = rrf.get(i, 0) + 1 / (60 + rank)
            lex_max = lex[0][1] if lex else 1
            lex_of, sem_of = {i: s / lex_max for i, s in lex}, dict(sem)
            out = []
            for i, sc in sorted(rrf.items(), key=lambda x: -x[1])[:k]:
                d = {k2: v for k2, v in self.docs[i].items() if not k2.startswith("_")}
                out.append({**d, "score": sc, "lexical": lex_of.get(i, 0), "semantic": sem_of.get(i, 0), "rawLex": dict(lex).get(i, 0)})
            return out
