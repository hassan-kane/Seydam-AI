"""Réglage automatique par machine : mode de chargement mesuré, choix du modèle et des rôles, seuil du routeur.

Aucun vrai modèle, aucun GPU : disques simulés, faux moteur (mock_llama.py) et profils matériels fictifs.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_server import MOCK, ROOT, SETUP, free_port  # noqa: E402

from seydam import autopick, loadmode, router  # noqa: E402
from seydam.catalog import by_id  # noqa: E402

G = 1024 ** 3
ENG_LINUX = {"flags": ["--load-mode", "--no-mmap"], "loadModes": ["mmap", "dio"], "build": "b1", "backend": "cuda"}
ENG_WIN = {"flags": ["--no-mmap"], "build": "b1", "backend": "cuda"}  # pas de --load-mode : mmap ou lecture simple


# ── 1. Mode de chargement ─────────────────────────────────────────────────────
def test_modes_offered_by_engine():
    assert loadmode.available(ENG_LINUX) == ["mmap", "dio", "none"]
    assert loadmode.available(ENG_WIN) == ["mmap", "none"]  # Windows natif : jamais de dio s'il n'est pas proposé
    assert loadmode.available({"flags": []}) == ["mmap"]
    assert loadmode.args(ENG_LINUX, "dio") == ["--load-mode", "dio"]
    assert loadmode.args(ENG_WIN, "dio") == []  # demandé mais indisponible : réglage par défaut
    assert loadmode.args(ENG_WIN, "none") == ["--no-mmap"] and loadmode.args(ENG_WIN, "mmap") == []
    help_txt = "--load-mode MODE        how to read the model: mmap, dio (O_DIRECT) or read\n--lazy-mode on|off"
    assert loadmode.parse_help(help_txt) == ["mmap", "dio", "read"]
    assert loadmode.parse_help("--model FNAME") is None


@pytest.mark.parametrize("probe,modes,expected", [
    ({"buffered": 216, "mmap": 216, "direct": 1500}, ["mmap", "dio", "none"], "dio"),        # WSL : cache de pages lent
    ({"buffered": 3100, "mmap": 3000, "direct": 3300}, ["mmap", "dio", "none"], "mmap"),     # NVMe rapide : gain trop faible
    ({"buffered": 90, "mmap": 30, "direct": None}, ["mmap", "dio", "none"], "none"),         # disque réseau : O_DIRECT refusé, mmap lent
    ({"buffered": 90, "mmap": 30, "direct": None}, ["mmap"], "mmap"),                       # le moteur ne propose rien d'autre
    ({"buffered": 216, "mmap": 216, "direct": 1500}, ["mmap", "none"], "mmap"),              # Windows natif sans dio
    ({}, ["mmap", "dio"], "mmap"),                                                           # aucune mesure
])
def test_decide_by_measure(probe, modes, expected):
    assert loadmode.decide(probe, modes)[0] == expected


def test_probe_simulated_slow_and_fast_disks(tmp_path, monkeypatch):
    f = tmp_path / "m.gguf"
    with open(f, "wb") as h:
        h.truncate(200 * 1024 ** 2)  # fichier creux : rien n'est réellement écrit
    disks = {"wsl-like": {"read_buffered": 216.0, "read_mmap": 216.0, "read_direct": 1500.0, "want": "dio"},
             "nvme": {"read_buffered": 3000.0, "read_mmap": 3100.0, "read_direct": 3200.0, "want": "mmap"},
             "network": {"read_buffered": 60.0, "read_mmap": 20.0, "read_direct": OSError("Invalid argument"), "want": "none"}}
    for name, d in disks.items():
        for fn in ("read_buffered", "read_mmap", "read_direct"):
            v = d[fn]

            def reader(path, off, size, v=v):
                if isinstance(v, Exception):
                    raise v
                return v
            monkeypatch.setattr(loadmode, fn, reader)
        r = loadmode.probe(ENG_LINUX, str(f))
        assert r["mode"] == d["want"], (name, r)
        assert r["date"] and r["path"] == str(f) and r["where"] == "native"
    assert "directError" in r and "Invalid argument" in r["directError"]


def test_probe_reads_a_real_file_quickly(tmp_path, monkeypatch):
    """Vraies lectures (tamponnée, mmap, directe) sur un petit fichier : le code de mesure tourne sur ce système."""
    monkeypatch.setattr(loadmode, "MIN_FILE", 4 * 1024 ** 2)
    f = tmp_path / "m.gguf"
    f.write_bytes(os.urandom(24 * 1024 ** 2))
    t0 = time.time()
    r = loadmode.probe(ENG_LINUX, str(f))
    assert time.time() - t0 < 30
    assert r["buffered"] and r["mmap"] and r["mode"] in ("dio", "mmap", "none")
    assert r["direct"] or r.get("directError")  # lecture directe mesurée, ou refus noté (jamais d'exception)
    small = tmp_path / "petit.gguf"; small.write_bytes(b"GGUF")
    s = loadmode.probe(ENG_LINUX, str(small))
    assert s["mode"] == "mmap" and s.get("skipped")


def test_wsl_dd_output_parsing():
    out = ("SIZE 18560000000\nDIRECT 134217728 bytes (134 MB, 128 MiB) copied, 0.0891 s, 1.5 GB/s\n"
           "BUFFERED 134217728 bytes (134 MB, 128 MiB) copied, 0.62 s, 216 MB/s\n")
    r = loadmode.parse_wsl(out)
    assert r["bytes"] == 18560000000 and 1400 < r["direct"] < 1500 and 200 < r["buffered"] < 210 and r["mmap"] == r["buffered"]
    assert loadmode.decide(r, ["mmap", "dio"])[0] == "dio"
    refused = loadmode.parse_wsl("DIRECT dd: failed to open '/x/m.gguf': Invalid argument\nBUFFERED 134217728 bytes copied, 1.0 s, 134 MB/s\n")
    assert refused["direct"] is None and "Invalid argument" in refused["directError"]
    assert loadmode.decide(refused, ["mmap", "dio"])[0] == "mmap"


def test_refused_mode_is_remembered_per_engine_build():
    plan = {}
    pr = {"mode": "dio", "modes": ["mmap", "dio"], "direct": 1500, "buffered": 200, "mmap": 200}
    loadmode.refuse(plan, ENG_LINUX, "dio", "O_DIRECT: Invalid argument")
    assert plan["loadMode"] == "mmap"
    loadmode.apply(plan, pr, ENG_LINUX)  # nouvelle mesure, même moteur : le refus tient
    assert plan["loadMode"] == "mmap"
    loadmode.apply(plan, pr, {**ENG_LINUX, "build": "b2"})  # moteur mis à jour : on peut réessayer
    assert plan["loadMode"] == "dio"
    assert loadmode.needs_probe({}, ENG_LINUX, "/m.gguf")
    done = {"loadProbe": {"path": "/m.gguf", "where": "native", "modes": loadmode.available(ENG_LINUX)}}
    assert not loadmode.needs_probe(done, ENG_LINUX, "/m.gguf")
    assert loadmode.needs_probe(done, ENG_LINUX, "/autre/disque/m.gguf")  # modèle déplacé : nouvelle mesure


def _serve(home, env, port, flags_extra, plan_extra):
    notes = home / "notes"; notes.mkdir()
    model = home / "m.gguf"; model.write_bytes(b"GGUF")
    eport = free_port()
    subprocess.run([sys.executable, "-c", SETUP, str(MOCK), str(model), str(port), str(eport), str(notes)], cwd=ROOT, env=env, check=True)
    st = json.loads((home / "state.json").read_text(encoding="utf-8"))
    st["engine"]["flags"] += flags_extra
    st["engine"]["loadModes"] = ["mmap", "dio"]
    st["plans"]["qwen3-8b"].update(plan_extra(str(model)))
    (home / "state.json").write_text(json.dumps(st), encoding="utf-8")
    log = open(home / "serve.log", "w", encoding="utf-8")
    return subprocess.Popen([sys.executable, "-c", f"from seydam.server import serve; serve(port={port}, open_browser=False)"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)


def _wait(port, home):
    s = {}
    for _ in range(120):
        try:
            s = httpx.get(f"http://127.0.0.1:{port}/api/status", timeout=2).json()
            if s["status"] in ("ready", "error"):
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.5)
    assert s.get("status") == "ready", (s, (home / "serve.log").read_text(encoding="utf-8", errors="replace")[-1500:])
    return s


def test_dio_refused_falls_back_and_is_remembered(tmp_path):
    home = tmp_path / "home"; home.mkdir()
    port = free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8", "MOCK_REFUSE_DIO": "1"}
    probe = lambda path: {"loadMode": "dio", "loadProbe": {"path": path, "where": "native", "modes": ["mmap", "dio"],  # noqa: E731
                                                            "mode": "dio", "direct": 1500, "buffered": 200, "date": 1}}
    proc = _serve(home, env, port, ["--load-mode"], probe)
    try:
        s = _wait(port, home)
        assert s["plan"]["loadMode"] == "mmap" and s["plan"]["loadModeRefused"] == ["dio"]
        assert "choice" in s and s["choice"]["quickLoadS"] > 0
        state = json.loads((home / "state.json").read_text(encoding="utf-8"))
        p = state["plans"]["qwen3-8b"]
        assert p["loadMode"] == "mmap" and p["loadModeRefused"][0]["mode"] == "dio" and "O_DIRECT" in p["loadModeRefused"][0]["error"]
        assert p["loadS"] is not None
        log = (home / "logs" / "engine.log").read_text(encoding="utf-8", errors="replace")
        assert "--load-mode dio" not in log  # le dernier lancement (réussi) ne retente pas la lecture directe
    finally:
        proc.kill(); proc.wait(10)


# ── 2. Modèle principal et rôles ─────────────────────────────────────────────
def _hw(ram, gpu=None, bw=50, mac=False):
    h = {"os": {"platform": "x", "arch": "x64", "name": "t"},
         "cpu": {"name": "Apple M3" if mac else "CPU", "physicalCores": 8, "logicalCores": 16, "features": {}, "hybrid": False},
         "ram": {"total": ram * G, "free": ram * G / 2, "bandwidthGBs": bw, "channels": 2}, "gpus": [], "disk": {"free": 500 * G}}
    if gpu:
        h["gpus"] = [{"vendor": "nvidia", "name": "GPU", "vram": gpu[0] * G, "freeVram": gpu[0] * G, "bandwidthGBs": gpu[1], "integrated": False}]
    if mac:  # mémoire unifiée : la « VRAM » est une part de la RAM
        h["gpus"] = [{"vendor": "apple", "name": "Apple GPU", "vram": ram * G * 0.66, "freeVram": ram * G * 0.66, "bandwidthGBs": bw,
                      "unified": True, "integrated": False}]
    return h


def _entry(mid, q="Q4_K_M"):
    c = by_id(mid)
    return {"id": mid, "name": c["name"], "quant": q, "path": f"/m/{mid}.gguf", "fileBytes": int(c["sizes"][q] * 1e9), "catalog": True,
            "mmproj": "/m/mmproj.gguf" if c.get("mmproj") else None}


MODELS = [_entry("qwen3-1.7b"), _entry("qwen3-4b"), _entry("qwen3-14b"), _entry("qwen3-30b-a3b-2507"),
          _entry("qwen3-coder-30b-a3b"), _entry("gpt-oss-20b", "MXFP4"), _entry("qwen3-vl-8b")]


def _state(hw, **kw):
    return {"hardware": hw, "engine": {"backend": "metal" if hw["gpus"] and hw["gpus"][0]["vendor"] == "apple" else "cuda"},
            "models": [dict(m) for m in MODELS], "plans": {}, "goal": "balanced", "active": "qwen3-1.7b", **kw}


def test_choice_small_laptop_without_gpu():
    st = _state(_hw(8, bw=40))
    ch = autopick.apply(st)
    assert ch["default"]["id"] in ("qwen3-1.7b", "qwen3-4b")  # seuls les petits modèles tiennent en 8 Go
    assert "vision" not in ch["roles"]  # le modèle vision ne tient pas : aucun rôle vision
    assert ch["roles"]["code"].get("fallback")  # pas de spécialiste utilisable : modèle par défaut
    assert st["active"] == ch["default"]["id"]


def test_choice_gpu_8gb_and_24gb():
    for hw in (_hw(32, (8, 272), 60), _hw(64, (24, 1008), 80)):
        ch = autopick.apply(_state(hw))
        assert ch["default"]["id"] == "qwen3-30b-a3b-2507"  # MoE : experts en RAM sur 8 Go, tout en VRAM sur 24 Go
        assert ch["roles"]["code"]["id"] == "qwen3-coder-30b-a3b" and "spécialiste code" in ch["roles"]["code"]["why"]
        assert ch["roles"]["reasoning"]["id"] == "gpt-oss-20b" and ch["roles"]["vision"]["id"] == "qwen3-vl-8b"
        assert ch["default"]["why"].startswith("choisi pour : ")


def test_choice_apple_silicon_unified_memory():
    ch = autopick.apply(_state(_hw(16, mac=True, bw=100)))
    assert ch["default"]["id"] not in ("qwen3-30b-a3b-2507", "qwen3-coder-30b-a3b")  # ne tient pas dans 16 Go unifiés
    assert ch["default"]["id"] == "qwen3-4b"  # le plus capable qui atteint la vitesse visée
    big = autopick.apply(_state(_hw(64, mac=True, bw=400)))
    assert big["default"]["id"] == "qwen3-30b-a3b-2507"


def test_measures_and_bench_drive_the_choice():
    st = _state(_hw(64, (24, 1008), 80))
    st["models"] = [m for m in st["models"] if m["id"] in ("qwen3-14b", "qwen3-30b-a3b-2507")]
    st["plans"] = {"qwen3-30b-a3b-2507": {"measured": {"tg": 50}, "loadS": 6, "estimates": {"tps": 200}},
                   "qwen3-14b": {"measured": {"tg": 45}, "loadS": 4, "estimates": {"tps": 70}}}
    st["bench"] = {"qwen3-30b-a3b-2507": {"n": 20, "pass2": 40}, "qwen3-14b": {"n": 20, "pass2": 90}}
    ch = autopick.apply(st)
    assert ch["default"]["id"] == "qwen3-14b"  # nettement plus fiable au banc
    assert ch["default"]["why"] == "choisi pour : rapide à charger (4 s), 45 tok/s, 18/20 au banc"
    st["bench"]["qwen3-30b-a3b-2507"]["pass2"] = 90
    assert autopick.apply(st)["default"]["id"] == "qwen3-30b-a3b-2507"  # fiabilité égale : le plus capable
    st["plans"]["qwen3-30b-a3b-2507"]["unifiedMemory"] = True  # déborde en mémoire partagée : bien plus lent en vrai
    assert autopick.apply(st)["default"]["id"] == "qwen3-14b"


def test_manual_choice_is_never_overwritten():
    st = _state(_hw(64, (24, 1008), 80))
    autopick.set_manual(st, "default", "qwen3-14b")
    autopick.set_manual(st, "code", "qwen3-30b-a3b-2507")
    st["bench"] = {"qwen3-14b": {"n": 20, "pass2": 10}}  # mauvais banc : l'automatique choisirait autre chose
    ch = autopick.apply(st)
    assert ch["default"] == {"id": "qwen3-14b", "name": "Qwen3 14B", "manual": True, "why": "choisi par toi"}
    assert ch["roles"]["code"]["id"] == "qwen3-30b-a3b-2507" and ch["roles"]["code"]["manual"]
    assert st["active"] == "qwen3-14b" and autopick.startup_model(st) == "qwen3-14b"
    st["active"] = "qwen3-4b"  # un changement dans l'interface ne déplace pas le choix imposé au démarrage
    assert autopick.startup_model(st) == "qwen3-14b"
    autopick.set_manual(st, "default", None)  # retour à l'automatique
    assert not st["choice"]["default"]["manual"] and st["choice"]["default"]["id"] == "qwen3-30b-a3b-2507"
    with pytest.raises(ValueError):
        autopick.set_manual(st, "default", "absent")
    pub = autopick.public(st)
    assert pub["roles"]["code"]["manual"] is True and set(pub["default"]) == {"id", "name", "why", "manual"}


def test_router_follows_role_choice():
    cur, coder, generalist = ({"id": i, "catalog": True} for i in ("qwen4-35b-a3b", "qwen3-coder-30b-a3b", "qwen3-30b-a3b-2507"))
    inst = [cur, coder, generalist]
    load = {i["id"]: 4 for i in inst}
    pref = {"code": {"id": "qwen3-coder-30b-a3b", "manual": True}}
    # le modèle chargé sait coder, mais l'utilisateur a imposé un autre modèle pour le code
    assert router.choose("Corrige ce bug", False, inst, cur["id"], load_s=load, preferred=pref)[0] == coder["id"]
    assert router.choose("Corrige ce bug", False, inst, cur["id"], load_s=load,
                         preferred={"code": {"id": "qwen3-coder-30b-a3b", "manual": False}}) == (None, "")


# ── 3. Seuil du routeur ──────────────────────────────────────────────────────
def test_quick_load_threshold_is_relative_to_machine():
    assert router.quick_load_s({}) == router.QUICK_DEFAULT_S == 8
    assert router.quick_load_s({"a": 2, "b": 30}) == 5          # machine rapide : borne basse
    assert router.quick_load_s({"a": 6, "b": 30}) == 9          # 1,5 × le plus rapide
    assert router.quick_load_s({"a": 25, "b": None}) == 20      # disque lent : borne haute
    slow_disk = {"qwen3-coder-30b-a3b": 12, "qwen3-vl-30b-a3b": 11}  # tout est lent ici : 12 s reste « rapide » pour cette machine
    vl, coder = {"id": "qwen3-vl-30b-a3b", "catalog": True, "mmproj": "x"}, {"id": "qwen3-coder-30b-a3b", "catalog": True}
    assert router.choose("Corrige ce bug Python", False, [vl, coder], vl["id"], load_s=slow_disk)[0] == coder["id"]
    fast_disk = {"qwen3-coder-30b-a3b": 12, "qwen3-vl-30b-a3b": 3}  # ici 12 s est lent comparé au reste de la machine
    assert router.choose("Corrige ce bug Python", False, [vl, coder], vl["id"], load_s=fast_disk) == (None, "")


# ── 4. Rien de propre à la machine de développement ──────────────────────────
def test_wsl_engine_version_is_resolved_not_hardcoded(monkeypatch):
    from seydam import util, wsl
    rel = [{"tag_name": "b200", "assets": [{"name": n} for n in (
        "llama-b200-bin-ubuntu-cuda-12.4-x64.tar.gz", "cudart-llama-b200-bin-ubuntu-cuda-12.4-x64.tar.gz",
        "llama-b200-bin-ubuntu-cuda-13.1-x64.tar.gz", "cudart-llama-b200-bin-ubuntu-cuda-13.1-x64.tar.gz")]}]
    monkeypatch.setattr(util, "get_json", lambda url: rel)
    assert wsl.resolve_linux_build({"gpus": [{"vendor": "nvidia", "cudaVersion": "13.2"}]}) == ("b200", "13.1")
    assert wsl.resolve_linux_build({"gpus": [{"vendor": "nvidia", "cudaVersion": "12.8"}]}) == ("b200", "12.4")  # pilote plus ancien
    assert wsl.resolve_linux_build(None, build="b999") == ("b200", "13.1")  # build Windows absente en Linux : la plus récente
    src = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "seydam").glob("*.py"))
    for bad in ("b13146", '"13.5"', "kaneh"):
        assert bad not in src
    assert not wsl.on_windows_drive("/srv/modeles/m.gguf") and wsl.on_windows_drive("/mnt/d/m.gguf")
