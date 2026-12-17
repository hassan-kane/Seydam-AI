"""Modèles open source proposés (GGUF sur Hugging Face).

Tailles en Go décimaux = fichiers réels. L'architecture (couches, têtes KV, dimension)
sert au calcul du cache KV. quality : score relatif (plus haut = meilleur).
"""
from __future__ import annotations

import re


def _m(**kw):
    return kw


CATALOG = [
    _m(id="qwen3-1.7b", name="Qwen3 1.7B", repo="bartowski/Qwen_Qwen3-1.7B-GGUF", license="Apache-2.0",
       params=2.03, layers=28, kvHeads=8, headDim=128, vocab=151936, ctxMax=32768, quality=30,
       sizes={"Q4_K_M": 1.28, "Q6_K": 1.67, "Q8_0": 2.17}, tags=["rapide", "raisonnement"]),
    _m(id="llama3.2-3b", name="Llama 3.2 3B Instruct", repo="bartowski/Llama-3.2-3B-Instruct-GGUF", license="Llama 3.2",
       params=3.21, layers=28, kvHeads=8, headDim=128, vocab=128256, ctxMax=131072, quality=36,
       sizes={"Q4_K_M": 2.02, "Q6_K": 2.64, "Q8_0": 3.42}, tags=["rapide"]),
    _m(id="qwen3-4b", name="Qwen3 4B", repo="bartowski/Qwen_Qwen3-4B-GGUF", license="Apache-2.0",
       params=4.02, layers=36, kvHeads=8, headDim=128, vocab=151936, ctxMax=32768, quality=48,
       sizes={"Q4_K_M": 2.50, "Q6_K": 3.31, "Q8_0": 4.28}, tags=["raisonnement", "outils"]),
    _m(id="llama3.1-8b", name="Llama 3.1 8B Instruct", repo="bartowski/Meta-Llama-3.1-8B-Instruct-GGUF", license="Llama 3.1",
       params=8.03, layers=32, kvHeads=8, headDim=128, vocab=128256, ctxMax=131072, quality=52,
       sizes={"Q4_K_M": 4.92, "Q6_K": 6.60, "Q8_0": 8.54}, tags=["polyvalent"]),
    _m(id="mistral-nemo-12b", name="Mistral Nemo 12B", repo="bartowski/Mistral-Nemo-Instruct-2407-GGUF", license="Apache-2.0",
       params=12.2, layers=40, kvHeads=8, headDim=128, vocab=131072, ctxMax=131072, quality=56,
       sizes={"Q4_K_M": 7.48, "Q6_K": 10.06, "Q8_0": 13.02}, tags=["français"]),
    _m(id="qwen3-8b", name="Qwen3 8B", repo="bartowski/Qwen_Qwen3-8B-GGUF", license="Apache-2.0",
       params=8.19, layers=36, kvHeads=8, headDim=128, vocab=151936, ctxMax=32768, quality=60,
       sizes={"Q4_K_M": 5.03, "Q6_K": 6.73, "Q8_0": 8.71}, tags=["raisonnement", "code", "outils"]),
    _m(id="gemma3-12b", name="Gemma 3 12B", repo="bartowski/google_gemma-3-12b-it-GGUF", license="Gemma",
       params=11.8, layers=48, kvHeads=8, headDim=256, vocab=262144, ctxMax=131072, quality=64,
       swa={"window": 1024, "globalEvery": 6}, sizes={"Q4_K_M": 7.30, "Q6_K": 9.66, "Q8_0": 12.51}, tags=["multilingue"]),
    _m(id="qwen3-14b", name="Qwen3 14B", repo="bartowski/Qwen_Qwen3-14B-GGUF", license="Apache-2.0",
       params=14.8, layers=40, kvHeads=8, headDim=128, vocab=151936, ctxMax=32768, quality=68,
       sizes={"Q4_K_M": 9.00, "Q6_K": 12.12, "Q8_0": 15.70}, tags=["raisonnement", "code", "outils"]),
    _m(id="qwen3-30b-a3b", name="Qwen3 30B-A3B (MoE)", repo="bartowski/Qwen_Qwen3-30B-A3B-GGUF", license="Apache-2.0",
       params=30.5, activeParams=3.3, moe=True, denseFraction=0.06, layers=48, kvHeads=4, headDim=128, vocab=151936, ctxMax=32768, quality=72,
       sizes={"Q4_K_M": 18.63, "Q6_K": 25.10, "Q8_0": 32.48}, tags=["MoE", "raisonnement", "code", "outils"]),
    _m(id="mistral-small-24b", name="Mistral Small 3.2 24B", repo="bartowski/mistralai_Mistral-Small-3.2-24B-Instruct-2506-GGUF", license="Apache-2.0",
       params=23.6, layers=40, kvHeads=8, headDim=128, vocab=131072, ctxMax=131072, quality=74,
       sizes={"Q4_K_M": 14.33, "Q6_K": 19.35, "Q8_0": 25.05}, tags=["français", "code"]),
    # ── Générations 2025 : plus fortes à taille égale ──
    # reasoning : "toggle" = réflexion activable, "always" = réfléchit toujours, "effort" = niveau réglable (gpt-oss)
    _m(id="gpt-oss-20b", name="gpt-oss 20B (OpenAI)", repo="ggml-org/gpt-oss-20b-GGUF", license="Apache-2.0", quants=["MXFP4"], reasoning="effort",
       params=20.9, activeParams=3.6, moe=True, denseFraction=0.08, layers=24, kvHeads=8, headDim=64, vocab=201088, ctxMax=131072, quality=74,
       swa={"window": 128, "globalEvery": 2}, sizes={"MXFP4": 12.11}, tags=["MoE", "raisonnement", "outils", "maths"], roles=["reasoning"]),
    _m(id="qwen3-30b-a3b-thinking", name="Qwen3 30B-A3B Thinking 2507", repo="bartowski/Qwen_Qwen3-30B-A3B-Thinking-2507-GGUF", license="Apache-2.0",
       reasoning="always", params=30.5, activeParams=3.3, moe=True, denseFraction=0.06, layers=48, kvHeads=4, headDim=128, vocab=151936, ctxMax=131072,
       quality=76, quants=["Q4_K_M", "Q8_0"], sizes={"Q4_K_M": 18.63, "Q8_0": 32.48}, tags=["MoE", "raisonnement", "maths", "outils"], roles=["reasoning"]),
    _m(id="qwen3-30b-a3b-2507", name="Qwen3 30B-A3B Instruct 2507", repo="bartowski/Qwen_Qwen3-30B-A3B-Instruct-2507-GGUF", license="Apache-2.0",
       params=30.5, activeParams=3.3, moe=True, denseFraction=0.06, layers=48, kvHeads=4, headDim=128, vocab=151936, ctxMax=131072,
       quality=74, quants=["Q4_K_M", "Q8_0"], sizes={"Q4_K_M": 18.63, "Q8_0": 32.48}, tags=["MoE", "polyvalent", "français", "outils"], roles=["general"]),
    _m(id="qwen3-coder-30b-a3b", name="Qwen3 Coder 30B-A3B", repo="unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF", license="Apache-2.0",
       params=30.5, activeParams=3.3, moe=True, denseFraction=0.06, layers=48, kvHeads=4, headDim=128, vocab=151936, ctxMax=131072,
       quality=70, quants=["Q4_K_M", "Q8_0"], sizes={"Q4_K_M": 18.56, "Q8_0": 32.48}, tags=["MoE", "code", "agent", "outils"], roles=["code"]),
    # ── Vision (projecteur mmproj chargé en plus) ──
    _m(id="qwen3-vl-2b", name="Qwen3-VL 2B", repo="Qwen/Qwen3-VL-2B-Instruct-GGUF", license="Apache-2.0", vision=True, quants=["Q4_K_M", "Q8_0"],
       params=2.1, layers=28, kvHeads=8, headDim=128, vocab=151936, ctxMax=65536, quality=34,
       mmproj={"quant": "Q8_0", "gb": 0.45}, sizes={"Q4_K_M": 1.11, "Q8_0": 1.83}, tags=["vision", "rapide", "outils"]),
    _m(id="qwen3-vl-4b", name="Qwen3-VL 4B", repo="Qwen/Qwen3-VL-4B-Instruct-GGUF", license="Apache-2.0", vision=True, quants=["Q4_K_M", "Q8_0"],
       params=4.4, layers=36, kvHeads=8, headDim=128, vocab=151936, ctxMax=65536, quality=50,
       mmproj={"quant": "Q8_0", "gb": 0.45}, sizes={"Q4_K_M": 2.50, "Q8_0": 4.28}, tags=["vision", "outils"]),
    _m(id="qwen3-vl-8b", name="Qwen3-VL 8B", repo="Qwen/Qwen3-VL-8B-Instruct-GGUF", license="Apache-2.0", vision=True, quants=["Q4_K_M", "Q8_0"],
       params=8.8, layers=36, kvHeads=8, headDim=128, vocab=151936, ctxMax=65536, quality=61,
       mmproj={"quant": "Q8_0", "gb": 0.75}, sizes={"Q4_K_M": 5.03, "Q8_0": 8.71}, tags=["vision", "outils"]),
    _m(id="qwen3-vl-30b-a3b", name="Qwen3-VL 30B-A3B (MoE)", repo="Qwen/Qwen3-VL-30B-A3B-Instruct-GGUF", license="Apache-2.0", vision=True,
       quants=["Q4_K_M", "Q8_0"], params=30.5, activeParams=3.3, moe=True, denseFraction=0.06, layers=48, kvHeads=4, headDim=128, vocab=151936,
       ctxMax=65536, quality=72, mmproj={"quant": "Q8_0", "gb": 0.71}, sizes={"Q4_K_M": 18.56, "Q8_0": 32.48}, tags=["vision", "MoE", "outils"], roles=["vision", "general"]),
    # ── Génération 2026 ──
    # Qwen4 : couches hybrides (attention tous les 4 blocs, SSM ailleurs), 256 experts dont 8 actifs, vision native,
    # et une table « engram » (per_layer_token_embd, ~11,5 Go) consultée par n-grammes : laissée sur le SSD, lue à la demande.
    _m(id="qwen4-35b-a3b", name="Qwen4 35B-A3B", repo="unsloth/Qwen4-35B-A3B-GGUF", license="Apache-2.0", vision=True, reasoning="toggle",
       quants=["UD-IQ4_XS", "UD-Q4_K_M"], params=35.0, activeParams=3.0, moe=True, denseFraction=0.06, layers=41, kvHeads=2, headDim=256, vocab=248320,
       ctxMax=262144, quality=80, mmproj={"quant": "F16", "gb": 0.9}, engram={"tensor": "per_layer_token_embd", "gb": 11.52},
       sizes={"UD-IQ4_XS": 32.04, "UD-Q4_K_M": 35.18}, files={"UD-IQ4_XS": ["UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf", "UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf"], "UD-Q4_K_M": ["UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf", "UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf"]},
       tags=["vision", "MoE", "raisonnement", "code", "outils", "engram"], roles=["general", "vision", "reasoning", "code"]),
]

# Quantifications, de la plus fidèle à la plus compacte (penalty = perte de qualité estimée)
QUANTS = [("MXFP4", 0.3), ("Q8_0", 0), ("UD-Q4_K_M", 2.0), ("Q6_K", 0.6), ("Q5_K_M", 1.3), ("Q4_K_M", 2.6), ("IQ4_XS", 3.6), ("Q3_K_M", 7.5)]
PENALTY = dict(QUANTS)
# Autres quantifications rencontrées sur Hugging Face (perte estimée, même échelle). Préfixe « UD- » ou « AD- » :
# quantification dynamique (couches sensibles gardées plus fines), un peu meilleure à taille égale.
_MORE = {"F32": 0, "F16": 0, "BF16": 0, "Q5_K_S": 1.5, "Q5_0": 1.6, "Q5_1": 1.5, "Q4_K_S": 3.0, "Q4_0": 3.4, "Q4_1": 3.2, "IQ4_NL": 3.2,
         "Q3_K_L": 6.0, "Q3_K_S": 9.0, "IQ3_M": 7.0, "IQ3_S": 8.0, "IQ3_XS": 9.0, "IQ3_XXS": 10.0, "Q2_K_L": 13.0, "Q2_K": 14.0,
         "IQ2_M": 15.0, "IQ2_S": 17.0, "IQ2_XS": 18.0, "IQ2_XXS": 20.0, "IQ1_M": 28.0, "IQ1_S": 32.0, "MXFP4_MOE": 0.3}


def penalty(q: str) -> float:
    """Perte de qualité estimée d'une quantification. Variante inconnue (ex. Q4_K_XL) : d'après son nombre de bits ;
    rien de reconnaissable : 2,6 (Q4_K_M)."""
    q = (q or "").upper()
    if q in PENALTY:
        return PENALTY[q]
    base = re.sub(r"^[A-Z]{2}-", "", q)
    p = PENALTY.get(base, _MORE.get(base))
    if p is None:
        bits = re.match(r"^I?Q(\d)", base)
        p = {1: 30.0, 2: 14.0, 3: 7.5, 4: 2.6, 5: 1.3, 6: 0.6, 8: 0.0}.get(int(bits[1]), 2.6) if bits else 2.6
    return max(0.0, p - 0.6) if base != q else p


def file_size(m: dict, q: str) -> float | None:
    s = m.get("sizes", {})
    if q in s:
        return s[q] * 1e9
    q4, q6 = s.get("Q4_K_M"), s.get("Q6_K")
    est = {"Q5_K_M": (q4 + q6) / 2 if q4 and q6 else None, "IQ4_XS": q4 * 0.9 if q4 else None, "Q3_K_M": q4 * 0.8 if q4 else None}.get(q)
    return est * 1e9 if est else None


def by_id(mid: str) -> dict | None:
    return next((m for m in CATALOG if m["id"] == mid), None)
