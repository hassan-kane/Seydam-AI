"""Lecture de l'en-tête GGUF : permet d'optimiser n'importe quel modèle importé."""
from __future__ import annotations

import math
import re
import struct
from pathlib import Path

FILE_TYPES = {0: "F32", 1: "F16", 7: "Q8_0", 10: "Q2_K", 11: "Q3_K_S", 12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M",
              16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K", 30: "IQ4_XS", 32: "BF16", 38: "MXFP4"}
_SCALAR = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}


class _Reader:
    def __init__(self, f):
        self.f = f

    def read(self, fmt):
        n = struct.calcsize("<" + fmt)
        return struct.unpack("<" + fmt, self.f.read(n))[0]

    def string(self):
        return self.f.read(self.read("Q")).decode("utf-8", "replace")

    def value(self, t):
        if t in _SCALAR:
            return self.read(_SCALAR[t])
        if t == 8:
            return self.string()
        if t == 9:
            et, n = self.read("I"), self.read("Q")
            if et in _SCALAR:
                self.f.seek(struct.calcsize("<" + _SCALAR[et]) * n, 1)
            else:
                for _ in range(n):
                    self.value(et)
            return {"arrayLength": n}
        raise ValueError(f"Type GGUF inconnu {t}")


def read_gguf(file: str | Path) -> dict:
    file = Path(file).resolve()
    with open(file, "rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError("Ce fichier n'est pas un GGUF")
        r = _Reader(f)
        r.read("I"); r.read("Q")
        kv = {}
        for _ in range(r.read("Q")):
            k = r.string()
            kv[k] = r.value(r.read("I"))
    arch = kv.get("general.architecture")
    g = lambda k: kv.get(f"{arch}.{k}")
    heads = g("attention.head_count") or 32
    kv_heads = g("attention.head_count_kv")
    kv_heads = kv_heads if isinstance(kv_heads, int) else heads
    head_dim = g("attention.key_length") or round((g("embedding_length") or 4096) / heads)
    experts = g("expert_count") or 0
    size = file.stat().st_size
    label = str(kv.get("general.size_label") or "")
    pm = re.search(r"([\d.]+)B", label, re.I)
    params = float(pm[1]) if pm else size / 1e9 * 1.8
    am = re.search(r"A([\d.]+)B", label, re.I)
    active = float(am[1]) if am else (params * (g("expert_used_count") or 8) / experts if experts else None)
    entry = {
        "id": "local-" + re.sub(r"[^a-z0-9.]+", "-", file.stem.lower()),
        "name": kv.get("general.name") or file.stem, "arch": arch, "local": True, "path": str(file), "fileBytes": size,
        "quant": FILE_TYPES.get(kv.get("general.file_type"), "Q4_K_M"), "params": params,
        "layers": g("block_count") or 32, "kvHeads": kv_heads, "headDim": head_dim,
        "vocab": (kv.get("tokenizer.ggml.tokens") or {}).get("arrayLength", 128000),
        "ctxMax": min(g("context_length") or 8192, 131072),
        "quality": min(80, 25 + 14 * math.log2(max(params, 1))),
    }
    if experts:
        entry.update(moe=True, activeParams=active, denseFraction=0.06)
    if g("attention.sliding_window"):
        entry["swa"] = {"window": g("attention.sliding_window"), "globalEvery": 6}
    return entry
