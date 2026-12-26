"""Tests : optimiseur, GGUF, arguments du moteur, recherche, bac à sable, données, Markdown d'agent."""
import struct
import tempfile
from pathlib import Path

import pytest

from seydam.catalog import by_id
from seydam.engine import server_args
from seydam.gguf import read_gguf
from seydam.kits import codeexec, data, docs
from seydam.kits.retrieval import Index, tokenize
from seydam.optimizer import kv_bytes, make_plan

GiB = 1024 ** 3


def machine(gpus, ram_gib=32, bw=90):
    return {"os": {"platform": "win32", "arch": "amd64", "name": "test"},
            "cpu": {"name": "Test CPU", "physicalCores": 8, "logicalCores": 16, "features": {}, "hybrid": False},
            "ram": {"total": ram_gib * GiB, "free": ram_gib * GiB / 2, "bandwidthGBs": bw, "channels": 2},
            "gpus": gpus, "disk": {"free": 500 * GiB}}


def nvidia(vram_gib, bw):
    return {"vendor": "nvidia", "name": "Test GPU", "vram": vram_gib * GiB, "freeVram": vram_gib * GiB - 0.3 * GiB, "bandwidthGBs": bw, "integrated": False, "cudaVersion": "13.0"}


def test_kv_cache_qwen3_8b():
    assert abs(kv_bytes(by_id("qwen3-8b"), 32768, "q8_0") / 1e9 - 2.57) < 0.1


def test_big_gpu_runs_fully_on_gpu():
    p = make_plan(machine([nvidia(24, 1008)]))
    assert p["backend"] == "cuda" and p["estimates"]["vram"] < 24 * GiB and p["estimates"]["tps"] >= 15


def test_no_gpu_uses_cpu_and_small_model():
    p = make_plan(machine([], 16, 50))
    assert p["backend"] == "cpu" and p["ngl"] == 0 and p["fileBytes"] < 6e9


def test_dense_model_split_between_gpu_and_cpu():
    p = make_plan(machine([nvidia(8, 448)]), goal="quality", model_id="qwen3-14b", quant="Q6_K")
    assert p["mode"] == "hybrid" and 0 < p["ngl"] < 40


def test_moe_experts_offloaded():
    p = make_plan(machine([nvidia(12, 672)]), model_id="qwen3-30b-a3b", quant="Q4_K_M")
    assert p["mode"] == "moe-hybrid" and 0 < p["nCpuMoe"] < 48


def test_vision_models_only_offer_published_quants():
    p = make_plan(machine([nvidia(12, 672)]), model_id="qwen3-vl-8b")
    assert p["quant"] in ("Q4_K_M", "Q8_0") and p["model"]["vision"]


def test_server_args_only_known_flags():
    p = make_plan(machine([nvidia(12, 672)]), model_id="qwen3-30b-a3b", quant="Q4_K_M")
    a = server_args({"flags": ["--jinja"], "flashTakesValue": True}, p, "m.gguf", 9000)
    assert "--jinja" in a and "--n-cpu-moe" not in a and "--flash-attn" not in a


def test_read_synthetic_gguf(tmp_path):
    out = bytearray(b"GGUF")
    u32 = lambda v: out.extend(struct.pack("<I", v))
    u64 = lambda v: out.extend(struct.pack("<Q", v))
    s = lambda t: (u64(len(t.encode())), out.extend(t.encode()))
    kvs = [("general.architecture", 8, "llama"), ("general.name", 8, "Mini"), ("general.file_type", 4, 15), ("llama.block_count", 4, 22),
           ("llama.attention.head_count", 4, 32), ("llama.attention.head_count_kv", 4, 4), ("llama.embedding_length", 4, 2048), ("llama.context_length", 4, 4096)]
    u32(3); u64(0); u64(len(kvs) + 1)
    for k, t, v in kvs:
        s(k); u32(t); s(v) if t == 8 else u32(v)
    s("tokenizer.ggml.tokens"); u32(9); u32(8); u64(3); s("a"); s("b"); s("c")
    f = tmp_path / "mini.gguf"; f.write_bytes(bytes(out))
    m = read_gguf(f)
    assert (m["layers"], m["kvHeads"], m["headDim"], m["quant"], m["vocab"], m["ctxMax"]) == (22, 4, 64, "Q4_K_M", 3, 4096)


def test_tokenize_french_accents_and_plurals():
    assert tokenize("Les trames GOAWAY") == tokenize("trame goaway")


def test_bm25_finds_relevant_passage(tmp_path, monkeypatch):
    monkeypatch.setattr("seydam.kits.retrieval.embedder.embed", lambda texts: None)
    idx = Index(tmp_path / "i.json")
    idx.add([{"title": "rfc9114.txt", "text": "GOAWAY frame type 0x07 is used to initiate graceful shutdown"},
             {"title": "cuisine.md", "text": "La recette de la tarte aux pommes"}])
    hits = idx.search("valeur du type de trame GOAWAY")
    assert hits[0]["title"] == "rfc9114.txt"
    idx.save()
    assert Index(tmp_path / "i.json").search("tarte pommes")[0]["title"] == "cuisine.md"


def test_markdown_chunks_keep_headings():
    parts = docs.chunk("---\ntags: x\n---\n# Titre\nTexte assez long pour faire un passage complet ici.\n## Sous-partie\nAutre texte assez long lui aussi.", "note.md")
    assert parts[0]["title"] == "note.md › Titre" and parts[1]["title"] == "note.md › Sous-partie"


def test_sandbox_runs_code_and_blocks_escape():
    r = codeexec.run_python("rows = read_csv('d.csv')\nprint(sum(float(r['v']) for r in rows))\nchart('bar', ['a','b'], {'v': [1, 2]})", {"d.csv": b"k;v\na;1\nb;2\n"})
    assert r["ok"] and r["stdout"].strip() == "3.0" and r["charts"][0]["type"] == "bar"
    assert "interdite" in codeexec.run_python("import subprocess; subprocess.run(['cmd'])")["stderr"]
    outside = str(Path(tempfile.gettempdir()) / "seydam-sandbox-escape.txt")
    assert "interdite" in codeexec.run_python(f"open(r'{outside}', 'w')")["stderr"]


def test_csv_profile():
    p = data.profile("ventes.csv", "mois;ventes\njanv;10\nfévr;20\n".encode())
    assert "2 lignes" in p and "ventes (numérique)" in p


def test_explicit_memory_detection():
    from seydam.agent import explicit_memory
    assert explicit_memory("Retiens que mon langage préféré est Rust.") == "L'utilisateur : son langage préféré est Rust"
    assert explicit_memory("Souviens-toi que je préfère des réponses courtes") == "L'utilisateur : préfère des réponses courtes"
    assert explicit_memory("Retiens-tu ce que je dis ?") is None
    assert explicit_memory("Quel est mon langage ?") is None


def test_relevance_overlap_rule():
    from seydam.kits.retrieval import overlap
    assert overlap("Quel est le code du local vélo ?", "Le code d'accès du local vélo est 4721.")
    assert not overlap("Fais un graphique des ventes par mois", "Le préavis est de un mois en zone tendue.")


def test_long_attachment_keeps_relevant_passage(tmp_path, monkeypatch):
    from seydam import agent
    monkeypatch.setattr("seydam.kits.retrieval.embedder.embed", lambda texts: None)
    text = "\n".join(f"Article {i} : le délai applicable est de {i % 30 + 1} jours ouvrés." for i in range(1, 1500))
    text += "\nArticle spécial : le mot de passe du coffre est ORCHIDÉE-77."
    f = tmp_path / "reglement.txt"; f.write_text(text, encoding="utf-8")
    out = agent._attachment_text({"name": "reglement.txt"}, f, text, "Quel est le mot de passe du coffre ?", limit=20000)
    assert "ORCHIDÉE-77" in out and len(out) < 24000 and "extraits" in out
    assert agent._attachment_text({"name": "court.txt"}, f, "court", "q", limit=20000) == "[Document joint « court.txt »]\ncourt"


# ── Intelligence locale : interpréteur, routeur, recherche approfondie ──
def test_sandbox_pandas_excel_and_figures():
    csv = "mois;ventes\njan;10\nfev;30\n".encode()
    r = codeexec.run_python("df = pd.read_csv('v.csv', sep=None, engine='python')\nprint(df.ventes.mean())\n"
                            "df.to_excel('out.xlsx', index=False)\nfig, ax = plt.subplots(); ax.bar(df.mois, df.ventes)", {"v.csv": csv}, timeout=120)
    assert r["ok"], r["stderr"]
    assert "20.0" in r["stdout"] and set(r["files"]) == {"out.xlsx", "figure_1.png"}
    png = next(o for o in r["outputs"] if o["name"] == "figure_1.png")["data"]
    assert png[:4] == b"\x89PNG"


def test_sandbox_still_blocks_with_pandas_loaded():
    r = codeexec.run_python("import pandas as pd\nimport socket\nsocket.create_connection(('example.com', 80))", timeout=120)
    assert not r["ok"] and "interdite" in r["stderr"]


def test_router_picks_specialists_only_when_needed():
    from seydam import router
    vl = {"id": "qwen3-vl-30b-a3b", "catalog": True, "mmproj": "x"}
    coder = {"id": "qwen3-coder-30b-a3b", "catalog": True}
    think = {"id": "gpt-oss-20b", "catalog": True}
    inst = [vl, coder, think]
    assert router.choose("Bonjour, ça va ?", False, inst, vl["id"]) == (None, "")
    fast = {"qwen3-coder-30b-a3b": 5, "gpt-oss-20b": 4}  # chargements imperceptibles : on prend le spécialiste
    assert router.choose("Corrige ce bug Python : ```x=1/0```", False, inst, vl["id"], load_s=fast)[0] == coder["id"]
    assert router.choose("Démontre que la racine de 2 est irrationnelle", False, inst, vl["id"], load_s=fast)[0] == think["id"]
    # chargements longs : en discussion on garde le modèle chargé, sauf image
    assert router.choose("Corrige ce bug Python : ```x=1/0```", False, inst, vl["id"], load_s={"qwen3-coder-30b-a3b": 40}) == (None, "")
    assert router.choose("Que vois-tu ?", True, inst, coder["id"], load_s={"qwen3-vl-30b-a3b": 40})[0] == vl["id"]
    assert router.choose("Que vois-tu ?", True, inst, coder["id"])[0] == vl["id"]
    assert router.choose("Corrige ce bug", False, [vl], vl["id"]) == (None, "")  # un seul modèle : on ne change rien
    assert router.reasoning_kwargs("gpt-oss-20b", True) == {"reasoning_effort": "medium"}
    assert router.reasoning_kwargs("gpt-oss-20b", True, "high") == {"reasoning_effort": "high"} and router.reasoning_kwargs("gpt-oss-20b", False, "high") == {"reasoning_effort": "low"}
    assert [router.effort(t) for t in ("Bonjour, ça va ?", "Écris une fonction Python", "Combien font 12 fois 13 ?", "Démontre le théorème de Pythagore", "x" * 500)] == ["low", "medium", "medium", "high", "medium"]
    assert router.effort("ajoute un bouton", projet=True) == "medium"
    assert router.reasoning_kwargs("qwen3-8b", False) == {"enable_thinking": False}
    assert router.reasoning_kwargs("qwen3-vl-30b-a3b", True) == {}


def test_new_models_fit_a_12gb_laptop():
    hw = machine([nvidia(12, 896)])
    for mid in ("gpt-oss-20b", "qwen3-30b-a3b-thinking", "qwen3-coder-30b-a3b"):
        p = make_plan(hw, model_id=mid)
        assert not p.get("error") and p["mode"] == "moe-hybrid" and p["estimates"]["tps"] > 15, (mid, p)
    assert make_plan(hw, model_id="gpt-oss-20b")["quant"] == "MXFP4"


def test_deep_research_flow(monkeypatch):
    import asyncio
    from seydam import research
    asked = []

    async def fake_ask(port, prompt, key, limit):
        asked.append(prompt[:20])
        return ["q1", "q2"] if len(asked) == 1 else ["q3"]

    async def fake_search(q, read=3, web=None, navigateur=False):
        return [{"title": f"Page {q}", "url": f"https://ex/{q}", "excerpt": f"texte {q} " * 20, "engine": "test"},
                {"title": "Doublon", "url": "https://ex/same", "excerpt": "même page", "engine": "test"}]

    monkeypatch.setattr(research, "_ask_json", fake_ask)
    monkeypatch.setattr(research.websearch, "web_search", fake_search)
    monkeypatch.setattr(research.embedder, "embed", lambda texts: None)

    async def go():
        return [ev async for ev in research.run(0, "question", None, 100000)]
    evs = asyncio.run(go())
    names = [e.get("name") for e in evs if e["type"] == "tool_start"]
    assert names == ["research_plan", "web_search", "web_search", "research_gaps", "web_search", "research_rank"]
    res = evs[-1]["results"]
    assert evs[-1]["type"] == "research_done" and len(res) == 4  # 3 pages + 1 doublon fusionné


def test_wsl_command_converts_paths_and_keeps_args_intact():
    from seydam import wsl
    eng = {"wsl": {"distro": "Ubuntu-24.04", "bin": "/home/u/eng"}}
    cmd = wsl.command(eng, ["--model", r"C:\Users\k\.seydam-ai\models\m.gguf", "--mmproj", "D:/x/p.gguf", "--port", "8091"])
    assert cmd[:4] == ["wsl.exe", "-d", "Ubuntu-24.04", "--exec"]  # --exec : aucun shell ne réinterprète les arguments
    assert cmd[-6:] == ["--model", "/mnt/c/Users/k/.seydam-ai/models/m.gguf", "--mmproj", "/mnt/d/x/p.gguf", "--port", "8091"]
    cmd = wsl.command(eng, ["--model", r"C:\a\m.gguf"], "/home/u/seydam-models")
    assert cmd[-1] == "/home/u/seydam-models/m.gguf"
    assert "exec 3<&0" in wsl.LAUNCHER  # l'arrêt de Seydam ferme l'entrée et arrête le moteur


def test_wsl_engine_loads_experts_in_ram():
    from seydam.engine import server_args
    eng = {"flags": ["--load-mode", "--n-cpu-moe", "--fit"], "wsl": {"distro": "U", "bin": "/b"}}
    plan = {"ctx": 8192, "ngl": 999, "threads": 8, "batch": 2048, "ubatch": 512, "model": {"id": "m"}, "nCpuMoe": 20}
    # mode de lecture : celui que la mesure du disque a retenu (loadmode.py), sinon le réglage par défaut du moteur
    assert "--load-mode" not in server_args(eng, plan, "m.gguf", 1)
    a = server_args(eng, {**plan, "loadMode": "dio"}, "m.gguf", 1)
    assert a[a.index("--load-mode") + 1] == "dio" and a[a.index("--n-cpu-moe") + 1] == "20"
    assert "--load-mode" not in server_args({**eng, "flags": ["--n-cpu-moe"]}, {**plan, "loadMode": "dio"}, "m.gguf", 1)


# ── Mode agent : dossier de travail ──
def test_workspace_stays_inside_root_and_backs_up(tmp_path, monkeypatch):
    from seydam import workspace as w
    from seydam.config import P
    monkeypatch.setattr(P, "home", tmp_path / "home")
    root = tmp_path / "projet"; root.mkdir(); (root / "a.txt").write_text("un\ndeux\n", encoding="utf-8")
    ws = w.Workspace(str(root), "c1")
    for bad in ("../x.txt", str(tmp_path / "x.txt"), "sous/../../x.txt"):
        with pytest.raises(w.WorkspaceError):
            ws.call("write_file", {"path": bad, "content": "x"})
    out, ev = ws.call("edit_file", {"path": "a.txt", "old_text": "deux", "new_text": "trois"})
    assert (root / "a.txt").read_text(encoding="utf-8") == "un\ntrois\n" and "+trois" in ev["change"]["diff"]
    with pytest.raises(w.WorkspaceError):  # passage absent → refus clair
        ws.call("edit_file", {"path": "a.txt", "old_text": "absent", "new_text": "x"})
    ws.call("write_file", {"path": "d/b.txt", "content": "neuf"})
    ws.call("delete_path", {"path": "a.txt"})
    assert not (root / "a.txt").exists()
    for ch in reversed(ws.changes):  # tout annuler → état d'origine
        ws.undo(ch["id"])
    assert (root / "a.txt").read_text(encoding="utf-8") == "un\ndeux\n" and not (root / "d" / "b.txt").exists()
    assert "a.txt" in ws.call("list_files", {})[0] and "a.txt:2" in ws.call("search_files", {"query": "deux"})[0]


def test_workspace_refuses_dangerous_roots(tmp_path):
    from seydam import workspace as w
    import os
    for bad in [str(Path.home()), os.path.abspath(os.sep), os.environ.get("SYSTEMROOT", "/usr")]:
        with pytest.raises(w.WorkspaceError):
            w.validate_root(bad)
    assert w.needs_approval("read_file", "ask") is False and w.needs_approval("write_file", "ask") is True
    assert w.needs_approval("write_file", "edits") is False and w.needs_approval("run_command", "edits") is True


def test_wsl_paths_and_engram_flags():
    from seydam import wsl
    from seydam.engine import server_args
    assert wsl.linux_path(r"\\wsl.localhost\Ubuntu-24.04\home\u\m\q.gguf") == "/home/u/m/q.gguf"
    assert wsl.linux_path(r"\\wsl$\Ubuntu\home\u\q.gguf") == "/home/u/q.gguf"
    eng = {"flags": ["--load-mode", "--lazy-mode", "--override-tensor", "--n-cpu-moe"], "wsl": {"distro": "U", "bin": "/b"}}
    plan = {"ctx": 8192, "ngl": 999, "threads": 8, "batch": 2048, "ubatch": 512, "model": {"id": "qwen4"}, "nCpuMoe": 20, "lazy": "per_layer_token_embd"}
    a = server_args(eng, plan, "m.gguf", 1)
    assert a[a.index("--lazy-mode") + 1] == "on" and a[a.index("--override-tensor") + 1] == "per_layer_token_embd=CPU"
    assert a[a.index("--load-mode") + 1] == "mmap"


def test_router_prefers_much_faster_model_for_role():
    from seydam import router
    slow, fast, think = ({"id": i, "catalog": True} for i in ("qwen4-35b-a3b", "qwen3-coder-30b-a3b", "gpt-oss-20b"))
    inst = [slow, fast, think]
    sp = {"qwen4-35b-a3b": 24, "qwen3-coder-30b-a3b": 45, "gpt-oss-20b": 87}
    assert router.choose("Corrige ce bug", False, inst, slow["id"], want="code", speeds=sp)[0] == fast["id"]
    sp2 = {**sp, "qwen4-35b-a3b": 40}  # écart faible : on garde le modèle chargé
    assert router.choose("Corrige ce bug", False, inst, slow["id"], want="code", speeds=sp2) == (None, "")
