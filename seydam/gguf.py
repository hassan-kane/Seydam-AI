"""Lecture de l'en-tête GGUF : permet d'optimiser n'importe quel modèle importé.

Sert aussi pour un fichier distant (Hugging Face) : `read_kv` ne lit que ce qu'il faut, et s'arrête au vocabulaire
(on n'en garde que la taille), ce qui évite de télécharger les quelques Mo de tokens et de fusions.
"""
from __future__ import annotations

import math
import re
import struct
from pathlib import Path

FILE_TYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1", 10: "Q2_K", 11: "Q3_K_S", 12: "Q3_K_M",
              13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M", 16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K", 19: "IQ2_XXS", 20: "IQ2_XS",
              21: "Q2_K_S", 22: "IQ3_XS", 23: "IQ3_XXS", 24: "IQ1_S", 25: "IQ4_NL", 26: "IQ3_S", 27: "IQ3_M", 28: "IQ2_S",
              29: "IQ2_M", 30: "IQ4_XS", 31: "IQ1_M", 32: "BF16", 38: "MXFP4"}
_SCALAR = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
SMALL_ARRAY = 4096  # tableaux numériques gardés en entier (ex. têtes KV par couche des modèles hybrides)
SPLIT_RE = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)


class _Reader:
    def __init__(self, f):
        self.f = f

    def read(self, fmt):
        n = struct.calcsize("<" + fmt)
        b = self.f.read(n)
        if len(b) < n:
            raise ValueError("en-tête GGUF tronqué")
        return struct.unpack("<" + fmt, b)[0]

    def string(self):
        return self.f.read(self.read("Q")).decode("utf-8", "replace")

    def skip_string(self):
        self.f.seek(self.read("Q"), 1)

    def value(self, t):
        if t in _SCALAR:
            return self.read(_SCALAR[t])
        if t == 8:
            return self.string()
        if t == 9:
            et, n = self.read("I"), self.read("Q")
            if et in _SCALAR:
                size = struct.calcsize("<" + _SCALAR[et])
                if n <= SMALL_ARRAY:
                    return list(struct.unpack(f"<{n}{_SCALAR[et]}", self.f.read(size * n)))
                self.f.seek(size * n, 1)
            elif et == 8:
                for _ in range(n):
                    self.skip_string()
            else:
                for _ in range(n):
                    self.value(et)
            return {"arrayLength": n}
        raise ValueError(f"Type GGUF inconnu {t}")


def read_kv(f, stop_at_vocab: bool = False) -> dict:
    """Métadonnées (clé → valeur) d'un GGUF ouvert. `stop_at_vocab` : s'arrête à la liste des tokens (dont on garde la
    taille) si les clés de l'architecture ont déjà été lues — c'est le cas de tous les convertisseurs de llama.cpp."""
    if f.read(4) != b"GGUF":
        raise ValueError("Ce fichier n'est pas un GGUF")
    r = _Reader(f)
    r.read("I"); r.read("Q")
    kv = {}
    for _ in range(r.read("Q")):
        k = r.string()
        t = r.read("I")
        arch = kv.get("general.architecture")
        if stop_at_vocab and k == "tokenizer.ggml.tokens" and t == 9 and arch and f"{arch}.block_count" in kv:
            r.read("I")
            kv[k] = {"arrayLength": r.read("Q")}
            break
        kv[k] = r.value(t)
    return kv


def split_parts(path: str | Path) -> list[Path]:
    """Tous les fichiers d'un modèle en plusieurs parties (…-00001-of-00003.gguf), ou le fichier seul."""
    p = Path(path)
    m = SPLIT_RE.search(p.name)
    if not m:
        return [p]
    n = int(m[2])
    return [p.with_name(SPLIT_RE.sub(f"-{i:05d}-of-{m[2]}.gguf", p.name)) for i in range(1, n + 1)]


def meta_from_kv(kv: dict, size: int, stem: str) -> dict:
    """Champs utiles à l'optimiseur (couches, têtes KV, contexte, MoE…) à partir des métadonnées."""
    arch = kv.get("general.architecture")
    g = lambda k: kv.get(f"{arch}.{k}")  # noqa: E731
    layers = g("block_count") or 32
    heads = g("attention.head_count") or 32
    heads = max(heads) if isinstance(heads, list) else heads
    kv_heads = g("attention.head_count_kv")
    attn_layers = None
    if isinstance(kv_heads, list):  # modèles hybrides (convolution/SSM + attention) : têtes KV par couche, 0 = pas de cache
        attn_layers = sum(1 for x in kv_heads if x) or None
        kv_heads = max(kv_heads) or heads
    elif not isinstance(kv_heads, int):
        kv_heads = heads
    if attn_layers is None and isinstance(g("full_attention_interval"), int) and g("full_attention_interval") > 1:
        attn_layers = math.ceil(layers / g("full_attention_interval"))
    head_dim = g("attention.key_length") or round((g("embedding_length") or 4096) / max(heads, 1))
    experts = g("expert_count") or 0
    label = str(kv.get("general.size_label") or "")
    pm = re.search(r"([\d.]+)B", label, re.I)
    params = float(pm[1]) if pm else size / 1e9 * 1.8
    am = re.search(r"A([\d.]+)B", label, re.I)
    active = float(am[1]) if am else (params * (g("expert_used_count") or 8) / experts if experts else None)
    entry = {
        "name": kv.get("general.name") or stem, "arch": arch, "params": params,
        "layers": layers, "kvHeads": kv_heads, "headDim": head_dim,
        "vocab": (kv.get("tokenizer.ggml.tokens") or {}).get("arrayLength", 128000),
        "ctxMax": min(g("context_length") or 8192, 262144),
        "quality": min(80, 25 + 14 * math.log2(max(params, 1))),
    }
    if attn_layers and attn_layers < layers:
        entry["attnLayers"] = attn_layers
    if experts:
        entry.update(moe=True, activeParams=active, denseFraction=0.06)
    if g("attention.sliding_window"):
        entry["swa"] = {"window": g("attention.sliding_window"), "globalEvery": 6}
    return entry


def read_gguf(file: str | Path) -> dict:
    file = Path(file).resolve()
    with open(file, "rb") as f:
        kv = read_kv(f)
    size = sum(p.stat().st_size for p in split_parts(file) if p.exists())
    meta = meta_from_kv(kv, size, file.stem)
    meta["ctxMax"] = min(meta["ctxMax"], 131072)
    return {"id": "local-" + re.sub(r"[^a-z0-9.]+", "-", file.stem.lower()), **meta, "local": True, "path": str(file), "fileBytes": size,
            "quant": FILE_TYPES.get(kv.get("general.file_type"), "Q4_K_M")}
