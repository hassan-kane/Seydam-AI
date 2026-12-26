"""Explorateur Hugging Face, verdict pour la machine, veille des modèles, installation et désinstallation.

Aucun accès réseau : les réponses de Hugging Face (recherche, fiche, arborescence, en-tête GGUF par Range) et de GitHub
(architectures de llama.cpp) sont simulées.
"""
import os
import asyncio
import json
import struct
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

GiB = 1024 ** 3
HW = {"os": {"platform": "win32", "arch": "amd64", "name": "test"},
      "cpu": {"name": "Core Ultra 9 275HX", "physicalCores": 24, "logicalCores": 24, "features": {}, "hybrid": True},
      "ram": {"total": 32 * GiB, "free": 16 * GiB, "bandwidthGBs": 90, "channels": 2},
      "gpus": [{"vendor": "nvidia", "name": "RTX 5070 Ti Laptop", "vram": 12 * GiB, "freeVram": 11 * GiB, "bandwidthGBs": 672,
                "integrated": False, "cudaVersion": "13.4", "computeCap": 12.0}],
      "disk": {"free": 500 * GiB}}


@pytest.fixture()
def home(tmp_path, monkeypatch):
    from seydam import hub
    from seydam.config import P
    for k in ("home", "models", "logs", "conversations", "index", "downloads"):
        monkeypatch.setattr(P, k, tmp_path if k == "home" else tmp_path / k)
    monkeypatch.setattr(P, "state", tmp_path / "state.json")

    def no_net(*a, **kw):
        raise AssertionError("accès réseau dans un test")
    monkeypatch.setattr(hub, "_api", no_net)
    monkeypatch.setattr(hub, "_range", no_net)
    monkeypatch.setattr(hub, "_text", no_net)
    return tmp_path


# ── Fabrique d'en-têtes GGUF ──────────────────────────────────────────────────
def _s(x: str) -> bytes:
    b = x.encode()
    return struct.pack("<Q", len(b)) + b


def gguf_bytes(arch="lfm2", layers=16, kv_heads=None, ctx=128000, vocab=1000, label="1.2B", experts=0, file_type=15) -> bytes:
    kv = [("general.architecture", 8, _s(arch)), ("general.name", 8, _s("Test Model")), ("general.size_label", 8, _s(label)),
          ("general.file_type", 4, struct.pack("<I", file_type)),
          (f"{arch}.block_count", 4, struct.pack("<I", layers)), (f"{arch}.context_length", 4, struct.pack("<I", ctx)),
          (f"{arch}.embedding_length", 4, struct.pack("<I", 2048)), (f"{arch}.attention.head_count", 4, struct.pack("<I", 32))]
    if kv_heads is None:
        kv.append((f"{arch}.attention.head_count_kv", 4, struct.pack("<I", 8)))
    else:  # tableau par couche (modèle hybride)
        kv.append((f"{arch}.attention.head_count_kv", 9, struct.pack("<IQ", 4, len(kv_heads)) + b"".join(struct.pack("<I", x) for x in kv_heads)))
    if experts:
        kv += [(f"{arch}.expert_count", 4, struct.pack("<I", experts)), (f"{arch}.expert_used_count", 4, struct.pack("<I", 4))]
    tokens = b"".join(_s(f"tok{i}") for i in range(vocab))
    kv.append(("tokenizer.ggml.tokens", 9, struct.pack("<IQ", 8, vocab) + tokens))
    kv.append(("tokenizer.ggml.merges", 9, struct.pack("<IQ", 8, vocab) + tokens))
    body = b"".join(_s(k) + struct.pack("<I", t) + v for k, t, v in kv)
    return b"GGUF" + struct.pack("<IQQ", 3, 0, len(kv)) + body + b"\0" * 64


def test_quantifications_et_penalites():
    from seydam.catalog import penalty
    from seydam.hub import quant_of
    assert quant_of("LFM2.5-24B-A2B-Uncensored-AD-IQ3_M.gguf") == "IQ3_M"
    assert quant_of("medgemma-2-26B-A4B-it-Q6_K.gguf") == "Q6_K" and quant_of("M-Q4_K_M-hip-optimized.gguf") is None
    assert quant_of("UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf") == "UD-Q4_K_XL"
    assert quant_of("gpt-oss-20b-mxfp4.gguf") == "MXFP4"
    assert quant_of("qwen2.5-7b-instruct-q4_k_m.gguf") == "Q4_K_M"
    assert quant_of("LFM2-1.2B-F16.gguf") == "F16"
    assert quant_of("README.md") is None and quant_of("model.gguf") is None
    assert penalty("Q4_K_M") == 2.6 and penalty("UD-Q4_K_M") == 2.0 and penalty("Q8_0") == 0
    assert penalty("UD-IQ3_M") == pytest.approx(6.4) and penalty("Q2_K") > penalty("Q3_K_M") > penalty("Q4_K_M")
    assert penalty("XYZ") == 2.6  # inconnue : comme Q4_K_M
    assert penalty("UD-Q2_K_XL") == pytest.approx(13.4) and penalty("Q4_K_XL") == 2.6  # variante inconnue : selon ses bits


def test_fichiers_du_depot():
    from seydam.hub import pick_mmproj, repo_files
    tree = [{"type": "file", "path": "M-Q4_K_M.gguf", "size": 5}, {"type": "file", "path": "M-Q8_0.gguf", "size": 9},
            {"type": "file", "path": "big/M-Q6_K-00001-of-00002.gguf", "size": 4}, {"type": "file", "path": "big/M-Q6_K-00002-of-00002.gguf", "size": 3},
            {"type": "file", "path": "bad/M-Q5_K_M-00001-of-00003.gguf", "size": 4},  # partie manquante : écarté
            {"type": "file", "path": "mmproj-M-f16.gguf", "size": 2}, {"type": "file", "path": "mmproj-M-Q8_0.gguf", "size": 1},
            {"type": "file", "path": "lora/M-LoRA-F16.gguf", "size": 1}, {"type": "file", "path": "imatrix.gguf", "size": 1},
            {"type": "directory", "path": "big"}, {"type": "file", "path": "README.md", "size": 1}]
    f = repo_files(tree)
    assert [(q["quant"], q["bytes"], q["parts"]) for q in f["quants"]] == [("Q4_K_M", 5, 1), ("Q6_K", 7, 2), ("Q8_0", 9, 1)]
    assert f["quants"][1]["files"] == ["big/M-Q6_K-00001-of-00002.gguf", "big/M-Q6_K-00002-of-00002.gguf"]
    assert pick_mmproj(f["mmproj"])["path"] == "mmproj-M-Q8_0.gguf"


def test_recherche_simulee(home, monkeypatch):
    from seydam import hub
    calls = []

    def api(path, params=None):
        calls.append((path, params))
        return [{"id": "LiquidAI/LFM2-1.2B-GGUF", "downloads": 10, "likes": 3, "tags": ["gguf", "base_model:quantized:LiquidAI/LFM2-1.2B"],
                 "pipeline_tag": "text-generation", "createdAt": "2026-10-01T00:00:00.000Z"},
                {"id": "someone/LFM2-1.2B-Uncensored-GGUF", "downloads": 99, "likes": 1, "tags": ["uncensored", "base_model:finetune:LiquidAI/LFM2-1.2B"]}]
    monkeypatch.setattr(hub, "_api", api)
    r = hub.search("LFM2", "recent")
    assert calls[0] == ("models", {"filter": "gguf", "sort": "createdAt", "direction": "-1", "limit": 30, "search": "LFM2"})
    assert r[0]["trusted"] and not r[0]["altered"] and r[0]["base"] == "LiquidAI/LFM2-1.2B" and r[0]["name"] == "LFM2-1.2B"
    assert not r[1]["trusted"] and r[1]["altered"] and r[1]["base"] == "LiquidAI/LFM2-1.2B"
    with pytest.raises(hub.HubError):
        hub.check_repo("../etc/passwd")


def test_entete_gguf_distant_lu_partiellement(home, monkeypatch):
    from seydam import hub
    blob = gguf_bytes(layers=16, kv_heads=[0, 0, 8, 0] * 4, vocab=50000)
    fetched = []

    def rng(url, start, end):
        fetched.append(end - start)
        return blob[start:end]
    monkeypatch.setattr(hub, "_range", rng)
    f = hub.RangeFile("https://x/m.gguf", chunk=4096)
    kv = hub.read_kv(f, stop_at_vocab=True)
    assert kv["tokenizer.ggml.tokens"] == {"arrayLength": 50000} and "tokenizer.ggml.merges" not in kv
    assert sum(fetched) < 20000 < len(blob)  # le vocabulaire (≈ 1 Mo ici) n'est pas téléchargé
    from seydam.gguf import meta_from_kv
    m = meta_from_kv(kv, 700_000_000, "x")
    assert m["layers"] == 16 and m["attnLayers"] == 4 and m["kvHeads"] == 8 and m["vocab"] == 50000 and m["params"] == 1.2


def test_cache_kv_des_modeles_hybrides():
    from seydam.optimizer import kv_bytes
    m = {"layers": 16, "kvHeads": 8, "headDim": 64}
    assert kv_bytes({**m, "attnLayers": 4}, 8192) == pytest.approx(kv_bytes(m, 8192) / 4)


def _fake_repo(monkeypatch, hub, repo="LiquidAI/LFM2.5-24B-A2B-GGUF", arch="lfm2moe", total=24e9, mm=False, sizes=None):
    sizes = sizes or {"Q4_K_M": 14.5e9, "Q8_0": 25.5e9, "F16": 48e9}
    name = repo.split("/")[1].replace("-GGUF", "")
    tree = [{"type": "file", "path": f"{name}-{q}.gguf", "size": int(s)} for q, s in sizes.items()]
    if mm:
        tree.append({"type": "file", "path": f"mmproj-{name}-F16.gguf", "size": 800_000_000})
    info = {"id": repo, "gguf": {"total": total, "architecture": arch, "context_length": 131072}, "cardData": {"license": "other", "license_name": "lfm1.0"},
            "tags": ["gguf", "text-generation", "base_model:quantized:" + repo.replace("-GGUF", "")], "pipeline_tag": "image-text-to-text" if mm else "text-generation",
            "createdAt": "2026-10-09T18:03:23.000Z", "downloads": 1000, "likes": 50}

    def api(path, params=None):
        if path.endswith("/tree/main"):
            return tree
        if path.startswith("models/"):
            return info
        raise AssertionError(path)
    monkeypatch.setattr(hub, "_api", api)
    blob = gguf_bytes(arch=arch, layers=40, kv_heads=[0, 0, 0, 8] * 10, vocab=128000, label="24B-A2B", experts=32)
    monkeypatch.setattr(hub, "_range", lambda url, s, e: blob[s:e])
    return info


def _archs(monkeypatch, hub, have=("lfm2", "lfm2moe", "qwen3"), latest="b9999", latest_have=("lfm2", "lfm2moe", "qwen3", "lfm9")):
    monkeypatch.setattr(hub, "archs_for", lambda tag: set(have) if tag == "b1000" else set(latest_have) if tag == latest else None)
    monkeypatch.setattr(hub, "latest_build", lambda: latest)


def test_fiche_et_verdict_pour_la_machine(home, monkeypatch):
    from seydam import hub
    _fake_repo(monkeypatch, hub)
    _archs(monkeypatch, hub)
    st = {"hardware": HW, "engine": {"build": "b1000", "backend": "cuda", "wsl": {"distro": "Ubuntu"}}, "goal": "balanced", "models": []}
    d = hub.details("LiquidAI/LFM2.5-24B-A2B-GGUF", st)
    assert d["arch"] == "lfm2moe" and d["moe"] and d["params"] == 24 and d["activeParams"] == 2.0 and d["ctxMax"] == 131072
    assert d["license"] == "lfm1.0" and d["support"]["status"] == "ok" and d["roles"] == ["general"] and not d["estimated"]
    assert d["meta"]["attnLayers"] == 10
    v = {x["quant"]: x for x in d["quants"]}
    assert v["Q4_K_M"]["fits"] and v["Q4_K_M"]["mode"] == "moe-hybrid" and v["Q4_K_M"]["tps"] > 20  # MoE : experts en RAM
    assert not v["F16"]["fits"]  # 48 Go : ni en VRAM ni en RAM
    assert d["recommended"] in ("Q4_K_M", "Q8_0")


def test_prise_en_charge_par_le_moteur(home, monkeypatch):
    from seydam import hub
    st = {"engine": {"build": "b1000", "backend": "cuda"}}
    _archs(monkeypatch, hub)
    assert hub.arch_support(st, "lfm2")["status"] == "ok"
    r = hub.arch_support(st, "lfm9")
    assert r["status"] == "update" and r["latest"] == "b9999" and r["canUpdate"]
    assert hub.arch_support(st, "inconnue")["status"] == "unsupported"
    monkeypatch.setattr(hub, "latest_build", lambda: None)  # hors ligne
    assert hub.arch_support(st, "lfm9")["status"] == "unknown"
    assert not hub.can_update_engine({"engine": {"build": "local", "backend": "cuda"}})


def test_architectures_lues_dans_le_code_de_llama_cpp(home, monkeypatch):
    from seydam import hub
    src = "\n".join(f'    {{ LLM_ARCH_X{i}, "arch{i}" }},' for i in range(30)) + '\n    { LLM_ARCH_LFM2, "lfm2" },'
    monkeypatch.setattr(hub, "_text", lambda url: src if "/b1234/" in url else "")
    assert "lfm2" in hub.archs_for("b1234")
    monkeypatch.setattr(hub, "_text", lambda url: (_ for _ in ()).throw(AssertionError("cache attendu")))
    assert "arch3" in hub.archs_for("b1234")  # relu depuis le cache
    assert hub.archs_for("local") is None


def test_roles_deduits():
    from seydam.hub import infer_roles
    assert infer_roles("unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF", [], "text-generation", False) == ["code"]
    assert infer_roles("bartowski/Qwen_Qwen3-30B-A3B-Thinking-2507-GGUF", [], None, False) == ["reasoning"]
    assert infer_roles("LiquidAI/LFM3-VL-2B-GGUF", [], "image-text-to-text", True) == ["general", "vision"]
    assert infer_roles("LiquidAI/LFM3-1.7B-GGUF", ["gguf"], "text-generation", False) == ["general"]


# ── Règle « apporte quelque chose » ───────────────────────────────────────────
def _inst(name, roles, quality, tps, ctx=32768):
    from seydam.modelwatch import family
    f, v = family(name)
    return {"name": name, "family": f, "version": v, "roles": roles, "quality": quality, "tps": tps, "ctxMax": ctx}


def _cand(name, roles, quality, tps, ctx=32768, support="ok", quant="Q4_K_M"):
    return {**_inst(name, roles, quality, tps, ctx), "quant": quant, "support": support}


def test_familles_et_versions():
    from seydam.modelwatch import family
    assert family("LFM2.5-24B-A2B") == ("lfm", 2.5)
    assert family("Qwen3-VL-8B-Instruct") == ("qwen", 3.0)
    assert family("Qwen4 35B-A3B") == ("qwen", 4.0)
    assert family("Mistral-Small-3.2-24B-Instruct-2506") == ("mistral-small", 3.2)
    assert family("gpt-oss 20B (OpenAI)") == ("gpt-oss", None)
    assert family("LiquidAI_LFM2.5-1.2B-Instruct") == ("lfm", 2.5)
    assert family("DeepSeek-V4.1-Flash") == ("deepseek", 4.1)


def test_regle_apporte_quelque_chose():
    from seydam.modelwatch import assess
    inst = [_inst("Qwen3 8B", ["general", "code", "reasoning"], 60, 80, 32768)]
    # 1. nouveau rôle : la vision n'est couverte par aucun modèle installé
    assert assess(_cand("LFM3-VL-2B", ["general", "vision"], 36, 300), inst, 15) == {"code": "newRole", "role": "vision"}
    # 2. plus récent dans la même famille, de taille comparable
    assert assess(_cand("Qwen4-8B", ["general"], 60, 80), inst, 15)["code"] == "newer"
    assert assess(_cand("Qwen4-0.6B", ["general"], 30, 400), inst, 15) is None  # plus récent mais bien moins capable
    # 3. aussi capable et nettement plus rapide
    r = assess(_cand("Granite-4.0-H-Small", ["general"], 59, 130), inst, 15)
    assert r["code"] == "faster" and r["than"] == "Qwen3 8B" and r["tps"] == 130
    assert assess(_cand("Granite-4.0-H-Small", ["general"], 59, 110), inst, 15) is None  # moins de 1,5×
    # 4. contexte au moins deux fois plus long
    assert assess(_cand("Granite-4.0-H-Small", ["general"], 57, 90, ctx=131072), inst, 15)["code"] == "longerCtx"
    # écartés : trop lent, architecture inconnue, rien à apporter
    assert assess(_cand("Big-70B", ["general", "vision"], 75, 3), inst, 15) is None
    assert assess(_cand("New-Arch-2B", ["vision"], 40, 200, support="unsupported"), inst, 15) is None
    assert assess(_cand("Other-7B", ["general"], 55, 85), inst, 15) is None
    # un modèle installé qui ne tient pas (0 tok/s) ne couvre pas son rôle
    assert assess(_cand("Coder-7B", ["code"], 55, 90), [_inst("Coder-30B", ["code"], 70, 0)], 15)["code"] == "newRole"


def test_veille_complete_simulee(home, monkeypatch):
    from seydam import hub, modelwatch
    now = time.time()
    iso = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now - 86400))
    lists = {
        ("recent", "LiquidAI"): [{"repo": "LiquidAI/LFM3-VL-2B-GGUF", "author": "LiquidAI", "base": "LiquidAI/LFM3-VL-2B", "created": iso, "pipeline": "image-text-to-text", "altered": False, "likes": 5},
                                 {"repo": "LiquidAI/LFM3-Audio-2B-GGUF", "author": "LiquidAI", "base": None, "created": iso, "pipeline": "any-to-any", "altered": False, "likes": 5}],
        ("recent", "bartowski"): [{"repo": "bartowski/LiquidAI_LFM3-VL-2B-GGUF", "author": "bartowski", "base": "LiquidAI/LFM3-VL-2B", "created": iso, "pipeline": "image-text-to-text", "altered": False, "likes": 5},
                                  {"repo": "bartowski/Old-1B-GGUF", "author": "bartowski", "base": None, "created": "2020-01-01T00:00:00.000Z", "pipeline": "text-generation", "altered": False, "likes": 5}],
        ("trending", None): [{"repo": "x/Qwen3-8B-Uncensored-GGUF", "author": "x", "base": "Qwen/Qwen3-8B", "created": iso, "pipeline": "text-generation", "altered": True, "likes": 900},
                             {"repo": "y/Some-7B-GGUF", "author": "y", "base": "y/Some-7B", "created": iso, "pipeline": "text-generation", "altered": False, "likes": 900}],
    }
    asked = []

    def search(q, sort, limit, author=None):
        return [{**x, "name": x["repo"].split("/")[1], "downloads": 1, "trusted": x["author"] in hub.TRUSTED} for x in lists.get((sort, author), [])]

    def details(repo, state, header=True):
        asked.append(repo)
        return {"repo": repo, "name": "LFM3-VL-2B", "author": repo.split("/")[0], "trusted": True, "recommended": "Q8_0", "roles": ["general", "vision"],
                "ctxMax": 128000, "license": "lfm1.0", "arch": "lfm3", "support": {"status": "ok"}, "mmproj": {"bytes": 400_000_000},
                "meta": {"quality": 36}, "quants": [{"quant": "Q8_0", "bytes": 1_800_000_000, "fits": True, "mode": "gpu", "tps": 250, "ctx": 32768}]}
    monkeypatch.setattr(hub, "search", search)
    monkeypatch.setattr(hub, "details", details)
    st = {"hardware": HW, "engine": {"build": "b1000", "backend": "cuda"}, "goal": "balanced", "plans": {},
          "models": [{"id": "qwen3-8b", "name": "Qwen3 8B", "quant": "Q4_K_M", "path": "x", "mmproj": None, "fileBytes": 5 * GiB, "catalog": True}]}
    r = modelwatch.run(st, now)
    assert r == {"count": 1, "new": 1, "error": None}
    assert asked == ["LiquidAI/LFM3-VL-2B-GGUF"]  # un seul dépôt par modèle de base (celui de l'éditeur) ; audio, modifié, ancien, inconnu : écartés
    w = modelwatch.public()
    res = w["results"][0]
    assert res["reason"] == {"code": "newRole", "role": "vision"} and res["bytes"] == 2_200_000_000 and res["mode"] == "gpu"
    assert "vision" in res["why"]
    assert modelwatch.run(st, now + 10)["new"] == 0  # déjà signalé : pas de seconde notification
    modelwatch.dismiss("LiquidAI/LFM3-VL-2B-GGUF")
    assert modelwatch.public()["results"] == []
    asked.clear()
    assert modelwatch.run(st, now + 20)["count"] == 0 and asked == []  # écarté par l'utilisateur : plus proposé


def test_reglages_de_la_veille_et_echeance(home, monkeypatch):
    from seydam import modelwatch
    d = modelwatch.update_settings({"orgs": "LiquidAI, unsloth  Qwen", "enabled": True, "periodH": 24})
    assert d["settings"]["orgs"] == ["LiquidAI", "unsloth", "Qwen"]
    with pytest.raises(ValueError):
        modelwatch.update_settings({"orgs": ["bad/org"]})
    monkeypatch.setattr(modelwatch, "STARTED", time.time() - 3600)
    assert modelwatch.due()
    d = modelwatch.load(); d["lastRun"] = time.time() - 3600; modelwatch.save(d)
    assert not modelwatch.due()  # moins de 24 h
    assert modelwatch.due(time.time() + 24 * 3600)
    modelwatch.update_settings({"enabled": False})
    assert not modelwatch.due(time.time() + 48 * 3600)
    monkeypatch.setattr(modelwatch, "STARTED", time.time())
    modelwatch.update_settings({"enabled": True})
    assert not modelwatch.due(modelwatch.STARTED + 60)  # jamais dans les 10 premières minutes


def test_tache_systeme_du_planificateur():
    from seydam import scheduler
    s = scheduler.Scheduler()
    s.add_system("model-watch", "Veille des modèles", lambda now: True, lambda: {"notify": 2, "text": "2 nouveaux"})
    res = asyncio.run(s.run_system("model-watch"))
    assert res["notify"] == 2 and s.feed[-1]["kind"] == "model-watch" and s.feed[-1]["count"] == 2
    s.add_system("x", "X", lambda now: True, lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert "boom" in asyncio.run(s.run_system("x"))["error"]  # une erreur n'arrête rien
    s.add_system("q", "Q", lambda now: True, lambda: {"notify": 0})
    n = len(s.feed)
    asyncio.run(s.run_system("q"))
    assert len(s.feed) == n  # rien de nouveau : pas de notification


# ── Installation, rôles, désinstallation ──────────────────────────────────────
def test_installation_enregistre_le_modele(home, monkeypatch):
    from seydam import hub, util
    from seydam.config import P
    _fake_repo(monkeypatch, hub, repo="LiquidAI/LFM3-VL-2B-GGUF", arch="lfm3", total=1.7e9, mm=True, sizes={"Q4_K_M": 1.1e9, "Q8_0": 1.8e9})
    _archs(monkeypatch, hub, have=("lfm3",))
    got = []

    def download(url, dest, label=None, on_progress=None):
        got.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(gguf_bytes(arch="lfm3", layers=24, kv_heads=[0, 4, 0] * 8, label="1.7B") if "mmproj" not in url else b"GGUF")
        if on_progress:
            on_progress({"label": label, "done": dest.stat().st_size, "total": dest.stat().st_size, "speed": 1})
        return dest
    monkeypatch.setattr(util, "download", download)
    st = {"hardware": HW, "engine": {"build": "b1000", "backend": "cuda"}, "goal": "balanced", "models": [], "plans": {}}
    prog, job = [], {}
    e = hub.install(st, "LiquidAI/LFM3-VL-2B-GGUF", "q8_0", prog.append, job, roles=["general", "code"])
    assert [u.rsplit("/", 1)[1] for u in got] == ["LFM3-VL-2B-Q8_0.gguf", "mmproj-LFM3-VL-2B-F16.gguf"]
    assert e["id"] == "hf-lfm3-vl-2b-q8-0" and e["source"] == "hf" and e["repo"] == "LiquidAI/LFM3-VL-2B-GGUF" and e["vision"]
    assert Path(e["path"]).parent == P.models / "hf" / "liquidai--lfm3-vl-2b-gguf"
    assert e["roles"] == ["general", "code", "vision"] and e["meta"]["attnLayers"] == 8 and e["meta"]["params"] == 1.7
    assert job["total"] == int(1.8e9) + 800_000_000 and prog[-1]["done"] > prog[0]["done"] - 1
    assert st["models"] == [e]
    from seydam import router
    from seydam.models import as_candidate
    from seydam.optimizer import make_plan
    assert router.roles(e) == {"general", "code", "vision"}
    p = make_plan(HW, models=[as_candidate(e)])
    assert p["mode"] == "gpu" and p["quant"] == "Q8_0"
    with pytest.raises(hub.HubError):
        hub.install(st, "LiquidAI/LFM3-VL-2B-GGUF", "Q2_K")


def test_roles_modifiables(home):
    from seydam import autopick, router
    from seydam.models import set_roles
    st = {"hardware": HW, "engine": {"backend": "cuda"}, "goal": "balanced", "plans": {},
          "models": [{"id": "qwen3-8b", "name": "Qwen3 8B", "quant": "Q4_K_M", "path": "x", "mmproj": None, "fileBytes": 5 * GiB, "catalog": True}]}
    assert router.roles(st["models"][0]) == {"general"}
    set_roles(st, "qwen3-8b", ["code", "reasoning", "inconnu"])
    assert router.roles(st["models"][0]) == {"code", "reasoning"} and st["choice"]["roles"]["code"]["id"] == "qwen3-8b"
    assert autopick._declared(st["models"][0]) == ["code", "reasoning"]
    with pytest.raises(ValueError):
        set_roles(st, "qwen3-8b", [])


def test_desinstallation(home, monkeypatch):
    from seydam import wsl
    from seydam.config import P
    from seydam.models import uninstall
    d = P.models / "hf" / "org--m"
    d.mkdir(parents=True)
    parts = [d / f"M-Q4_K_M-0000{i}-of-00002.gguf" for i in (1, 2)]
    for p in parts:
        p.write_bytes(b"GGUF")
    mm = d / "mmproj-F16.gguf"; mm.write_bytes(b"GGUF")
    shared = P.models / "shared-mmproj.gguf"; shared.write_bytes(b"GGUF")
    other = P.models / "other.gguf"; other.write_bytes(b"GGUF")
    external = home / "ailleurs" / "perso.gguf"; external.parent.mkdir(); external.write_bytes(b"GGUF")
    removed_wsl = []
    monkeypatch.setattr(wsl, "remove_models", lambda distro, names: removed_wsl.extend(names) or names)
    unc = r"\\wsl.localhost\Ubuntu-24.04\home\user\seydam-models\qwen4\Q-00001-of-00002.gguf"
    st = {"hardware": HW, "goal": "balanced", "engine": {"build": "b1", "backend": "cuda", "wsl": {"distro": "Ubuntu-24.04"}},
          "models": [{"id": "hf-m", "name": "M", "quant": "Q4_K_M", "path": str(parts[0]), "mmproj": str(mm), "fileBytes": 8, "source": "hf", "meta": {}},
                     {"id": "o", "name": "O", "quant": "Q8_0", "path": str(other), "mmproj": str(shared), "fileBytes": 4, "meta": {}},
                     {"id": "o2", "name": "O2", "quant": "Q8_0", "path": str(external), "mmproj": str(shared), "fileBytes": 4, "meta": {}},
                     {"id": "w", "name": "W", "quant": "IQ4", "path": unc, "mmproj": None, "fileBytes": 4, "catalog": False, "meta": {}}],
          "plans": {"hf-m": {"x": 1}, "o": {}}, "bench": {"hf-m": {"n": 3}}, "active": "hf-m",
          "choice": {"default": {"id": "hf-m", "manual": True}, "roles": {}}}
    r = uninstall(st, "hf-m")
    assert not any(p.exists() for p in parts) and not mm.exists() and not d.exists()  # toutes les parties, projecteur, dossier vide
    assert set(removed_wsl) == {p.name for p in parts} | {mm.name}  # copies faites par wsl.sync_models
    assert "hf-m" not in st["plans"] and "hf-m" not in st["bench"] and all(m["id"] != "hf-m" for m in st["models"])
    assert st["active"] != "hf-m" and (st["choice"].get("default") or {}).get("id") != "hf-m"
    removed_wsl.clear()
    r = uninstall(st, "o2")  # GGUF importé d'ailleurs : reste à sa place ; projecteur partagé : gardé
    assert external.exists() and shared.exists() and {k["why"] for k in r["kept"]} == {"external", "shared"} and r["removed"] == []
    assert removed_wsl == (["perso.gguf"] if os.name == "nt" else [])  # sous Windows, seule sa copie pour le moteur Linux est supprimée
    removed_wsl.clear()
    r = uninstall(st, "w")  # déjà sur le disque Linux : supprimé par WSL, chemin Linux complet (les deux parties)
    assert removed_wsl == ["/home/user/seydam-models/qwen4/Q-00001-of-00002.gguf", "/home/user/seydam-models/qwen4/Q-00002-of-00002.gguf"]


def test_wsl_copie_toutes_les_parties_et_suppression_bornee(monkeypatch):
    from seydam import wsl
    seen = {}

    def bash(d, script, *args, **kw):
        seen["args"] = args
        return True, "SEYDAM_MODELS=/home/u/seydam-models\n" + "".join(f"REMOVED={a}\n" for a in args)
    monkeypatch.setattr(wsl, "bash", bash)
    wsl.sync_models({"wsl": {"distro": "U"}}, [r"C:\m\Q-00001-of-00003.gguf", None])
    assert seen["args"] == tuple(f"/mnt/c/m/Q-0000{i}-of-00003.gguf" for i in (1, 2, 3))
    wsl.remove_models("U", ["a.gguf", "../x", "/etc/passwd", "/home/u/seydam-models/sub/b.gguf", "/home/u/seydam-models/../x"])
    assert seen["args"] == ("a.gguf", "/home/u/seydam-models/sub/b.gguf")
    assert wsl.linux_managed(r"\\wsl.localhost\Ubuntu\home\u\seydam-models\q\m.gguf") and not wsl.linux_managed("/home/u/autre/m.gguf")


# ── API HTTP (application réelle, moteur arrêté, réponses de Hugging Face simulées) ──
def test_api_http(home, monkeypatch):
    from seydam import config, hub, server
    from starlette.testclient import TestClient
    st = config.load()
    st["hardware"], st["engine"] = HW, {"build": "b1000", "backend": "cuda"}
    f = home / "models" / "x.gguf"; f.parent.mkdir(parents=True); f.write_bytes(b"GGUF")
    st["models"] = [{"id": "qwen3-8b", "name": "Qwen3 8B", "quant": "Q4_K_M", "path": str(f), "mmproj": None, "fileBytes": 5 * GiB, "catalog": True}]
    config.save(st)
    _fake_repo(monkeypatch, hub)
    _archs(monkeypatch, hub)
    c = TestClient(server.app, base_url="http://localhost:8090", client=("127.0.0.1", 50000))
    d = c.get("/api/hub/model", params={"repo": "LiquidAI/LFM2.5-24B-A2B-GGUF"}).json()
    assert d["support"]["status"] == "ok" and d["recommended"] and "files" not in d and d["installed"] == []
    assert c.get("/api/hub/model", params={"repo": "x"}).json()["code"] == "hub.bad_repo"
    w = c.get("/api/hub/watch").json()
    assert w["settings"]["enabled"] and "LiquidAI" in w["settings"]["orgs"] and w["results"] == []
    assert c.put("/api/hub/watch", json={"enabled": False}).json()["settings"]["enabled"] is False
    assert c.put("/api/models/qwen3-8b/roles", json={"roles": ["code"]}).json()["roles"] == ["code"]
    card = next(m for m in c.get("/api/status").json()["models"] if m["id"] == "qwen3-8b")
    assert card["roles"] == ["code"] and card["source"] == "catalog" and not card["external"]
    r = c.delete("/api/models/qwen3-8b").json()
    assert r["removed"] == [str(f)] and not f.exists() and config.load()["models"] == []
    assert c.delete("/api/models/qwen3-8b").status_code == 404
    other = client_other = TestClient(server.app, base_url="http://localhost:8090", client=("10.9.9.9", 50000))
    assert client_other.get("/api/hub/search", params={"q": "x"}).status_code in (401, 403)  # hors de l'ordinateur : refusé
    del other


def test_sources_fiables_et_fichiers_annexes(home, monkeypatch):
    from seydam import hub, modelwatch
    T = {o.lower() for o in hub.TRUSTED}
    row = lambda repo, base=None, rel="quantized": {"repo": repo, "author": repo.split("/")[0], "base": base, "baseRel": rel}  # noqa: E731
    assert modelwatch.reliable(row("LiquidAI/LFM3-1.7B-GGUF"), T)  # publié par l'éditeur
    assert modelwatch.reliable(row("bartowski/Qwen_Qwen4-8B-GGUF", "Qwen/Qwen4-8B"), T)  # quantification d'un modèle officiel
    assert not modelwatch.reliable(row("bartowski/Someone_Tuned-9B-GGUF", "Someone/Tuned-9B"), T)  # dérivé d'un particulier
    assert not modelwatch.reliable(row("x/Qwen4-8B-Distill-GGUF", "Qwen/Qwen4-8B", "finetune"), T)  # réglage d'un compte inconnu
    assert not modelwatch.reliable(row("bartowski/allenai_Big-2-Base-GGUF", "allenai/Big-2-Base"), T)  # modèle « base »
    # têtes de décodage spéculatif et fichiers trop petits pour le nombre de paramètres : pas des modèles
    tree = [{"type": "file", "path": "dspark-M-BF16.gguf", "size": 8_500_000_000}, {"type": "file", "path": "M-Q2_K-00001-of-00002.gguf", "size": 100},
            {"type": "file", "path": "M-Q2_K-00002-of-00002.gguf", "size": 200_000_000_000}, {"type": "file", "path": "M-Q4_K_M-draft.gguf", "size": 1}]
    assert [q["quant"] for q in hub.repo_files(tree)["quants"]] == ["Q2_K"]
    info = {"id": "o/M-GGUF", "gguf": {"total": 748e9, "architecture": "deepseek41", "context_length": 1048576}, "tags": []}
    tree2 = [{"type": "file", "path": "M-Q8_0.gguf", "size": 9_000_000_000}]
    monkeypatch.setattr(hub, "_api", lambda path, params=None: tree2 if path.endswith("/tree/main") else info)
    with pytest.raises(hub.HubError):  # 9 Go pour 748 Md de paramètres : ce n'est pas le modèle
        hub.details("o/M-GGUF", {"hardware": HW}, header=False)


def test_quantification_lue_dans_l_entete(home, monkeypatch):
    from seydam import hub
    info = {"id": "o/WeMM-2B-GGUF", "gguf": {"total": 2e9, "architecture": "qwen3", "context_length": 32768}, "tags": []}
    tree = [{"type": "file", "path": "WeMM-2B-GGUF.gguf", "size": 1_300_000_000}, {"type": "file", "path": "mmproj-F16.gguf", "size": 600_000_000}]
    monkeypatch.setattr(hub, "_api", lambda path, params=None: tree if path.endswith("/tree/main") else info)
    blob = gguf_bytes(arch="qwen3", layers=28, file_type=18, label="2B")
    monkeypatch.setattr(hub, "_range", lambda url, s, e: blob[s:e])
    _archs(monkeypatch, hub, have=("qwen3",))
    d = hub.details("o/WeMM-2B-GGUF", {"hardware": HW, "engine": {"build": "b1000", "backend": "cuda"}})
    assert [q["quant"] for q in d["quants"]] == ["Q6_K"] and d["recommended"] == "Q6_K" and d["mmproj"]["path"] == "mmproj-F16.gguf"
    from seydam import util
    names = []
    monkeypatch.setattr(util, "download", lambda url, dest, label=None, on_progress=None: names.append(dest.name) or (dest.parent.mkdir(parents=True, exist_ok=True), dest.write_bytes(blob))[1] and dest)
    e = hub.install({"hardware": HW, "engine": {"build": "b1000"}, "models": []}, "o/WeMM-2B-GGUF", "Q6_K")
    assert names == ["WeMM-2B-GGUF.gguf", "WeMM-2B-mmproj-F16.gguf"] and e["vision"] and "vision" in e["roles"]


def test_ordre_et_variete_des_propositions():
    from seydam.modelwatch import pick
    mk = lambda repo, code, role, q: {"repo": repo, "reason": {"code": code, "role": role}, "quality": q, "created": None}  # noqa: E731
    res = [mk(f"v{i}", "newRole", "vision", 40 + i) for i in range(5)] + [mk("c", "newRole", "code", 30), mk("f", "faster", "general", 70), mk("n", "newer", None, 50)]
    assert [r["repo"] for r in pick(res, 8)] == ["v4", "v3", "v2", "c", "n", "f"]


def test_mise_a_jour_du_moteur(monkeypatch):
    from seydam import engine, wsl
    old = {"build": "b1000", "backend": "cuda", "wsl": {"distro": "U", "bin": "/x"}}
    monkeypatch.setattr(wsl, "resolve_linux_build", lambda hw: ("b1000", "13.5"))
    st = {"engine": dict(old), "hardware": HW}
    assert engine.update_engine(st) == {"updated": False, "build": "b1000"} and st["engine"] == old  # déjà à jour : rien
    monkeypatch.setattr(wsl, "resolve_linux_build", lambda hw: ("b2000", "13.5"))
    monkeypatch.setattr(wsl, "install_engine", lambda b, c: {"build": b, "backend": "cuda", "wsl": {"distro": "U", "bin": "/y"}})
    r = engine.update_engine(st)
    assert r == {"updated": True, "build": "b2000", "previous": "b1000"}
    assert st["engine"]["build"] == "b2000" and st["engineWsl"] == st["engine"] and st["enginePrevious"] == old  # retour arrière possible
