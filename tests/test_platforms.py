"""Couche plateforme : choix du moteur, nom des archives officielles, repli WSL, migration des modèles, dossier des données.
Chaque plateforme est simulée (sys.platform, platform.machine, GPU) : aucun GPU ni accès réseau nécessaire."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from seydam import platforms as P  # noqa: E402

GiB = 1024 ** 3
WIN, MAC_ARM, MAC_X64, LIN, LIN_ARM = (P.current("win32", "AMD64"), P.current("darwin", "arm64"), P.current("darwin", "x86_64"),
                                       P.current("linux", "x86_64"), P.current("linux", "aarch64"))


def hw(*gpus, plat=("win32", "amd64")):
    return {"os": {"platform": plat[0], "arch": plat[1]}, "gpus": list(gpus)}


NV = {"vendor": "nvidia", "name": "RTX", "vram": 12 * GiB, "integrated": False, "cudaVersion": "13.4", "computeCap": 12.0}
AMD = {"vendor": "amd", "name": "Radeon RX 7800 XT", "vram": 16 * GiB, "integrated": False}
INTEL_ARC = {"vendor": "intel", "name": "Intel Arc B580", "vram": 12 * GiB, "integrated": False}
IGPU = {"vendor": "intel", "name": "Intel(R) Graphics", "vram": 1 * GiB, "integrated": True}
APPLE = {"vendor": "apple", "name": "Apple M3 GPU", "vram": 24 * GiB, "integrated": False, "unified": True}


# ── Système et architecture ──────────────────────────────────────────────────
def test_normalisation_os_et_architecture():
    assert WIN == {"os": "windows", "arch": "x64"}
    assert MAC_ARM == {"os": "macos", "arch": "arm64"} and MAC_X64 == {"os": "macos", "arch": "x64"}
    assert LIN == {"os": "linux", "arch": "x64"} and LIN_ARM == {"os": "linux", "arch": "arm64"}
    assert P.current("linux2", "x86_64")["os"] == "linux"
    assert P.plat_of(hw(plat=("darwin", "arm64"))) == MAC_ARM


# ── Choix du backend ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("gpus,plat,rocm,expected", [
    ([NV, IGPU], WIN, False, ["cuda", "vulkan", "cpu"]),         # Windows + NVIDIA
    ([AMD], WIN, False, ["vulkan", "cpu"]),                      # Windows + AMD : Vulkan
    ([INTEL_ARC], WIN, False, ["vulkan", "cpu"]),                # Windows + Intel Arc : Vulkan
    ([IGPU], WIN, False, ["cpu"]),                               # graphique intégré seul : CPU
    ([], WIN, False, ["cpu"]),
    ([APPLE], MAC_ARM, False, ["metal"]),                        # Apple Silicon : Metal (mémoire unifiée)
    ([], MAC_X64, False, ["cpu"]),                               # Mac Intel : CPU
    ([NV], LIN, False, ["cuda", "vulkan", "cpu"]),
    ([AMD], LIN, False, ["vulkan", "cpu"]),                      # ROCm absent : Vulkan
    ([AMD], LIN, True, ["rocm", "vulkan", "cpu"]),               # runtime ROCm installé : ROCm d'abord
    ([AMD], LIN_ARM, True, ["vulkan", "cpu"]),                   # pas de build ROCm arm64
    ([NV], LIN_ARM, False, ["cuda", "vulkan", "cpu"]),
    ([{**NV, "vram": 1 * GiB}], WIN, False, ["cpu"]),            # carte trop petite
])
def test_chaine_des_backends(gpus, plat, rocm, expected):
    assert P.backend_chain({"gpus": gpus}, plat, rocm_installed=rocm) == expected


# ── Noms des archives officielles ────────────────────────────────────────────
TAG = "b5000"
NAMES = [
    "cudart-llama-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-13.5-x64.zip", "cudart-llama-bin-win-cuda-13.5-arm64.zip",
    f"cudart-llama-{TAG}-bin-ubuntu-cuda-12.8-x64.tar.gz", f"cudart-llama-{TAG}-bin-ubuntu-cuda-13.5-x64.tar.gz",
    f"cudart-llama-{TAG}-bin-ubuntu-cuda-13.5-arm64.tar.gz",
    f"llama-{TAG}-bin-macos-arm64.tar.gz", f"llama-{TAG}-bin-ubuntu-arm64.tar.gz", f"llama-{TAG}-bin-ubuntu-x64.tar.gz",
    f"llama-{TAG}-bin-ubuntu-cuda-12.8-x64.tar.gz", f"llama-{TAG}-bin-ubuntu-cuda-13.5-x64.tar.gz", f"llama-{TAG}-bin-ubuntu-cuda-13.5-arm64.tar.gz",
    f"llama-{TAG}-bin-ubuntu-rocm-10.0-x64.tar.gz", f"llama-{TAG}-bin-ubuntu-vulkan-x64.tar.gz", f"llama-{TAG}-bin-ubuntu-vulkan-arm64.tar.gz",
    f"llama-{TAG}-bin-ubuntu-s390x.tar.gz", f"llama-{TAG}-bin-ubuntu-openvino-2026.5.1-x64.tar.gz",
    f"llama-{TAG}-bin-win-cpu-arm64.zip", f"llama-{TAG}-bin-win-cpu-x64.zip", f"llama-{TAG}-bin-win-cuda-12.4-x64.zip",
    f"llama-{TAG}-bin-win-cuda-13.5-x64.zip", f"llama-{TAG}-bin-win-cuda-13.5-arm64.zip", f"llama-{TAG}-bin-win-vulkan-x64.zip",
    f"llama-{TAG}-bin-win-vulkan-arm64.zip", f"llama-{TAG}-bin-win-rocm-10.0-x64.zip", f"llama-{TAG}-bin-win-sycl-x64.zip",
    f"llama-{TAG}-xcframework.zip",
]
RELEASE = {"tag_name": TAG, "assets": [{"name": n, "browser_download_url": f"https://example.invalid/{n}", "size": 1,
                                        "digest": "sha256:" + "ab" * 32} for n in NAMES]}


def names(spec):
    return [a["name"] for a in spec["assets"]] if spec else None


@pytest.mark.parametrize("plat,backend,gpu,expected", [
    (WIN, "cuda", NV, [f"llama-{TAG}-bin-win-cuda-13.5-x64.zip", "cudart-llama-bin-win-cuda-13.5-x64.zip"]),
    (WIN, "cuda", {**NV, "cudaVersion": "12.6", "computeCap": 8.9}, [f"llama-{TAG}-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip"]),
    (WIN, "cuda", {**NV, "cudaVersion": "12.9", "computeCap": 12.0}, None),  # Blackwell : CUDA ≥ 12.8 exigé, aucun build 12.x récent
    (WIN, "vulkan", AMD, [f"llama-{TAG}-bin-win-vulkan-x64.zip"]),
    (WIN, "cpu", None, [f"llama-{TAG}-bin-win-cpu-x64.zip"]),
    (P.current("win32", "ARM64"), "cpu", None, [f"llama-{TAG}-bin-win-cpu-arm64.zip"]),
    (P.current("win32", "ARM64"), "cuda", NV, [f"llama-{TAG}-bin-win-cuda-13.5-arm64.zip", "cudart-llama-bin-win-cuda-13.5-arm64.zip"]),
    (MAC_ARM, "metal", APPLE, [f"llama-{TAG}-bin-macos-arm64.tar.gz"]),
    (MAC_X64, "cpu", None, None),                                           # plus de build macOS Intel publié
    (LIN, "cuda", NV, [f"llama-{TAG}-bin-ubuntu-cuda-13.5-x64.tar.gz", f"cudart-llama-{TAG}-bin-ubuntu-cuda-13.5-x64.tar.gz"]),
    (LIN, "cuda", {**NV, "cudaVersion": "12.9", "computeCap": 8.6}, [f"llama-{TAG}-bin-ubuntu-cuda-12.8-x64.tar.gz", f"cudart-llama-{TAG}-bin-ubuntu-cuda-12.8-x64.tar.gz"]),
    (LIN, "vulkan", AMD, [f"llama-{TAG}-bin-ubuntu-vulkan-x64.tar.gz"]),
    (LIN, "rocm", AMD, [f"llama-{TAG}-bin-ubuntu-rocm-10.0-x64.tar.gz"]),
    (LIN, "cpu", None, [f"llama-{TAG}-bin-ubuntu-x64.tar.gz"]),
    (LIN_ARM, "cpu", None, [f"llama-{TAG}-bin-ubuntu-arm64.tar.gz"]),
    (LIN_ARM, "vulkan", None, [f"llama-{TAG}-bin-ubuntu-vulkan-arm64.tar.gz"]),
])
def test_nom_de_l_archive(plat, backend, gpu, expected):
    assert names(P.select_release(RELEASE, plat, backend, gpu)) == expected


def test_somme_de_controle_et_version_cuda():
    s = P.select_release(RELEASE, WIN, "cuda", NV)
    assert s["build"] == TAG and s["cuda"] == "13.5" and s["backend"] == "cuda"
    assert all(a["sha256"] == "ab" * 32 for a in s["assets"])
    nodigest = {"tag_name": TAG, "assets": [{"name": f"llama-{TAG}-bin-win-cpu-x64.zip", "browser_download_url": "u", "size": 1}]}
    assert P.select_release(nodigest, WIN, "cpu")["assets"][0]["sha256"] is None
    rocm = P.select_release(RELEASE, LIN, "rocm", AMD)
    assert rocm["rocm"] == "10.0" and rocm["cuda"] is None


def test_publication_sans_archive_passe_a_la_suivante():
    vide = {"tag_name": "b5001", "assets": [{"name": "llama-b5001-ui.tar.gz", "browser_download_url": "u", "size": 1}]}
    assert P.resolve([vide, RELEASE], LIN, "cpu")["build"] == TAG
    assert P.resolve([vide], LIN, "cpu") is None


def test_resolve_engine_utilise_la_plateforme_du_profil():
    from seydam import engine
    spec = engine.resolve_engine(hw(NV, plat=("linux", "x86_64")), "cuda", [RELEASE])
    assert names(spec)[0] == f"llama-{TAG}-bin-ubuntu-cuda-13.5-x64.tar.gz"
    with pytest.raises(RuntimeError, match="macos x64"):
        engine.resolve_engine(hw(plat=("darwin", "x86_64")), "cpu", [RELEASE])


def test_verification_sha256(tmp_path):
    import hashlib
    from seydam.engine import verify_sha256
    f = tmp_path / "a.zip"
    f.write_bytes(b"llama")
    assert verify_sha256(f, hashlib.sha256(b"llama").hexdigest()) is True
    assert verify_sha256(f, None) is False                      # rien de publié : pas de comparaison
    with pytest.raises(RuntimeError, match="Somme de contrôle"):
        verify_sha256(f, "00" * 32)
    assert not f.exists()                                       # archive corrompue retirée


# ── whisper.cpp ──────────────────────────────────────────────────────────────
WHISPER = [{"tag_name": "v1.9.6", "assets": []}, {"tag_name": "b5907", "assets": [
    {"name": n, "browser_download_url": "u/" + n, "size": 1} for n in (
        "whisper-bin-ubuntu-arm64.tar.gz", "whisper-bin-ubuntu-x64.tar.gz", "whisper-bin-win-cpu-arm64.zip", "whisper-bin-Win32.zip",
        "whisper-bin-x64.zip", "whisper-blas-bin-x64.zip", "whisper-bin-win-cuda-12.4.0-x64.zip", "whisper-b5907-xcframework.zip")]}]


@pytest.mark.parametrize("plat,expected", [
    (WIN, "whisper-bin-x64.zip"), (P.current("win32", "ARM64"), "whisper-bin-win-cpu-arm64.zip"),
    (LIN, "whisper-bin-ubuntu-x64.tar.gz"), (LIN_ARM, "whisper-bin-ubuntu-arm64.tar.gz"), (MAC_ARM, None),
])
def test_binaire_whisper(plat, expected):
    a = P.whisper_asset(WHISPER, plat)
    assert (a and a["name"]) == expected
    if a:
        assert a["build"] == "b5907"  # la publication sans binaires est ignorée


# ── Exécutable refusé par Windows ────────────────────────────────────────────
class FakeWinError(OSError):
    def __init__(self, code):
        super().__init__("refusé")
        self.winerror = code


@pytest.mark.parametrize("code,reason", [(4551, "app_control"), (4580, "app_control"), (1260, "policy"), (225, "antivirus")])
def test_refus_au_lancement(code, reason):
    r = P.classify_launch(error=FakeWinError(code))
    assert r["blocked"] and r["reason"] == reason


@pytest.mark.parametrize("rc,blocked,reason", [
    (0, False, None), (-1058471934, True, "app_control"),  # 0xC0E90002 vu comme entier signé
    (0xC0000428, True, "app_control"), (0xC0000135, False, "dll_missing"), (1, False, "error"),
])
def test_code_de_sortie(rc, blocked, reason):
    r = P.classify_launch(rc)
    assert r["blocked"] is blocked and r["reason"] == reason


def test_absent_ou_erreur_ordinaire_n_est_pas_un_blocage():
    assert P.classify_launch(error=FileNotFoundError("x"))["reason"] == "not_found"
    assert not P.classify_launch(error=FakeWinError(5))["blocked"]   # accès refusé ordinaire


def test_probe_exec(monkeypatch, tmp_path):
    import subprocess

    class R:
        returncode, stdout, stderr = 0, b"version: 5000 (abc)\n", b""
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R())
    assert P.probe_exec(str(tmp_path / "llama-server"))["ok"]

    def refuse(*a, **k):
        raise FakeWinError(4551)
    monkeypatch.setattr(subprocess, "run", refuse)
    p = P.probe_exec(str(tmp_path / "llama-server"))
    assert p["blocked"] and "Smart App Control" in P.block_message(p)


# ── Installation : natif d'abord, WSL en secours ─────────────────────────────
@pytest.fixture
def win(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(P, "os_name", lambda sp=None: "windows")
    monkeypatch.setattr(P, "rocm_installed", lambda: False)
    from seydam import engine
    monkeypatch.setattr(engine, "get_json", lambda url: [RELEASE])
    return engine


def test_natif_par_defaut(win, monkeypatch):
    engine, tried = win, []
    monkeypatch.setattr(engine, "install_engine", lambda spec, on_progress=None: tried.append(spec["backend"]) or {"backend": spec["backend"], "build": spec["build"]})
    e = engine.setup_engine(hw(NV), "cuda")
    assert tried == ["cuda"] and e["backend"] == "cuda" and not e.get("wsl")


def test_repli_cuda_vulkan_cpu(win, monkeypatch):
    engine, tried = win, []

    def install(spec, on_progress=None):
        tried.append(spec["backend"])
        if spec["backend"] != "cpu":
            raise RuntimeError("pilote")
        return {"backend": "cpu"}
    monkeypatch.setattr(engine, "install_engine", install)
    assert engine.setup_engine(hw(NV), "cuda")["backend"] == "cpu" and tried == ["cuda", "vulkan", "cpu"]


def test_bloque_bascule_sur_wsl(win, monkeypatch):
    engine, tried = win, []
    from seydam import wsl
    blocked = {"ok": False, "blocked": True, "reason": "app_control", "code": 4551}

    def install(spec, on_progress=None):
        tried.append(spec["backend"])
        raise engine.EngineBlocked("refusé", blocked)
    monkeypatch.setattr(engine, "install_engine", install)
    monkeypatch.setattr(wsl, "available", lambda: True)
    monkeypatch.setattr(wsl, "install_fallback", lambda hw, build=None: {"backend": "cuda", "wsl": {"distro": "D", "bin": "/b"}})
    e = engine.setup_engine(hw(NV), "cuda")
    assert tried == ["cuda"]                          # ni Vulkan ni CPU : ils seraient refusés de la même façon
    assert e["wsl"] and e["fallback"]["reason"] == "app_control"
    assert "signé" in e["fallback"]["message"] and "Smart App Control" in e["fallback"]["message"]
    # sans WSL : message clair, aucune modification de sécurité proposée
    monkeypatch.setattr(wsl, "available", lambda: False)
    with pytest.raises(RuntimeError, match="wsl --install") as ex:
        engine.setup_engine(hw(NV), "cuda")
    assert "désactive" not in str(ex.value)
    # mode « native » : jamais WSL
    monkeypatch.setattr(wsl, "available", lambda: True)
    with pytest.raises(RuntimeError, match="signé"):
        engine.setup_engine(hw(NV), "cuda", mode="native")


def test_wsl_choisi_par_l_utilisateur(win, monkeypatch):
    engine = win
    from seydam import wsl
    monkeypatch.setattr(engine, "install_engine", lambda *a, **k: pytest.fail("pas de moteur natif en mode wsl"))
    monkeypatch.setattr(wsl, "install_fallback", lambda hw, build=None: {"backend": "cpu", "wsl": {"distro": "D", "bin": "/b"}})
    assert engine.setup_engine(hw(AMD), "vulkan", mode="wsl")["choice"] == "wsl"


def test_mac_intel_sans_archive_utilise_le_moteur_du_systeme(monkeypatch):
    from seydam import engine
    monkeypatch.setattr(P, "os_name", lambda sp=None: "macos")
    monkeypatch.setattr(engine, "get_json", lambda url: [RELEASE])
    monkeypatch.setattr(engine, "system_engine", lambda: {"backend": "local", "system": True, "server": "/usr/local/bin/llama-server"})
    assert engine.setup_engine(hw(plat=("darwin", "x86_64")), "cpu")["system"]


def test_ensure_engine_au_lancement(monkeypatch, tmp_path):
    """Moteur natif refusé → WSL ; plus tard, natif de nouveau autorisé → retour au natif (essai limité dans le temps)."""
    from seydam import wsl
    monkeypatch.setattr(sys, "platform", "win32")
    exe = tmp_path / "llama-server.exe"
    exe.write_bytes(b"")
    native = {"server": str(exe), "build": "b5000", "backend": "cuda", "dir": str(tmp_path)}
    st = {"engine": dict(native), "hardware": hw(NV), "engineMode": "auto"}
    state = {"blocked": True}
    monkeypatch.setattr(P, "probe_exec", lambda s, *a, **k: {"ok": not state["blocked"], "blocked": state["blocked"],
                                                            "reason": "app_control" if state["blocked"] else None, "code": 4551})
    monkeypatch.setattr(wsl, "available", lambda: True)
    monkeypatch.setattr(wsl, "install_fallback", lambda hw, build=None: {"backend": "cuda", "build": build, "wsl": {"distro": "D", "bin": "/b"}})
    assert wsl.ensure_engine(st) and st["engine"]["wsl"] and st["engineWindows"]["server"] == str(exe)
    assert st["engine"]["fallback"]["reason"] == "app_control"
    assert not wsl.ensure_engine(st)                    # essai récent : pas de nouvel essai du natif
    state["blocked"] = False
    st["nativeProbe"]["t"] -= 8 * 86400                 # une semaine plus tard
    assert wsl.ensure_engine(st) and not st["engine"].get("wsl") and st["engine"]["server"] == str(exe)
    assert st["engineWsl"]["wsl"]                       # moteur WSL gardé pour un retour arrière
    # mode « native » : refus → erreur claire, pas de bascule
    state["blocked"] = True
    st2 = {"engine": dict(native), "engineMode": "native"}
    with pytest.raises(RuntimeError, match="signé"):
        wsl.ensure_engine(st2)


def test_ensure_engine_ne_fait_rien_hors_windows(monkeypatch):
    from seydam import wsl
    monkeypatch.setattr(sys, "platform", "linux")
    assert not wsl.ensure_engine({"engine": {"server": "/x/llama-server"}})


def test_moteur_wsl_cpu_sans_nvidia(monkeypatch):
    from seydam import util, wsl
    rel = [{"tag_name": "b300", "assets": [{"name": n} for n in ("llama-b300-bin-ubuntu-x64.tar.gz",)]}]
    monkeypatch.setattr(util, "get_json", lambda url: rel)
    assert wsl.resolve_linux_build(hw(AMD)) == ("b300", None)
    assert wsl.linux_files("b300", None) == ["llama-b300-bin-ubuntu-x64.tar.gz"]
    assert wsl.linux_files("b300", "13.5") == ["llama-b300-bin-ubuntu-cuda-13.5-x64.tar.gz", "cudart-llama-b300-bin-ubuntu-cuda-13.5-x64.tar.gz"]


# ── Migration des modèles rangés dans WSL ────────────────────────────────────
@pytest.fixture
def mig(monkeypatch, tmp_path):
    from seydam import config, migrate
    home = tmp_path / "home"
    monkeypatch.setattr(config.P, "home", home)
    monkeypatch.setattr(config.P, "models", home / "models")
    linux = tmp_path / "wsl-disk"
    linux.mkdir()
    # le disque Linux est simulé par un dossier : tout chemin qui s'y trouve est « dans WSL »
    monkeypatch.setattr(migrate, "on_wsl", lambda p: bool(p) and str(p).startswith(str(linux)))
    a, b = linux / "a.gguf", linux / "b-mmproj.gguf"
    a.write_bytes(b"A" * 1000)
    b.write_bytes(b"B" * 10)
    win = home / "models" / "c.gguf"
    win.parent.mkdir(parents=True)
    win.write_bytes(b"C")
    st = {"engine": {"server": "llama-server.exe", "backend": "cuda"},
          "models": [{"id": "a", "name": "A", "path": str(a), "mmproj": str(b)}, {"id": "c", "name": "C", "path": str(win)}]}
    return migrate, st, a, b, home


def test_detection_des_modeles_dans_wsl():
    from seydam import migrate
    assert migrate.on_wsl(r"\\wsl.localhost\Ubuntu\home\u\seydam-models\m.gguf")
    assert migrate.on_wsl(r"\\wsl$\Debian\home\u\m.gguf") and migrate.on_wsl("//wsl.localhost/Ubuntu/m.gguf")
    assert not migrate.on_wsl(r"C:\Users\u\.seydam-ai\models\m.gguf") and not migrate.on_wsl(r"\\serveur\partage\m.gguf")


def test_migration_proposee_seulement_avec_le_moteur_natif(mig):
    migrate, st, *_ = mig
    s = migrate.status(st)
    assert s["propose"] and s["pending"] == ["a"] and s["bytes"] == 1010
    assert not migrate.status({**st, "engine": {"wsl": {"distro": "D"}}})["propose"]   # moteur WSL : déjà au bon endroit


def test_copier_garde_l_original(mig):
    migrate, st, a, b, home = mig
    r = migrate.run(st, "copy")
    m = st["models"][0]
    assert Path(m["path"]).read_bytes() == b"A" * 1000 and Path(m["path"]).parent == home / "models" / "wsl"
    assert Path(m["mmproj"]).name == "b-mmproj.gguf"
    assert a.exists() and b.exists() and r["removed"] == []                          # rien de supprimé
    assert not migrate.status(st)["propose"]
    assert migrate.run(st, "copy")["copied"] == []                                    # déjà fait : rien à refaire


def test_deplacer_retire_l_original_apres_verification(mig):
    migrate, st, a, b, home = mig
    r = migrate.run(st, "move")
    assert not a.exists() and not b.exists() and len(r["removed"]) == 2
    assert Path(st["models"][0]["path"]).stat().st_size == 1000


def test_garder_retient_le_choix(mig):
    migrate, st, a, *_ = mig
    r = migrate.run(st, "keep")
    assert r["models"] == ["a"] and st["migration"]["kept"] == ["a"] and st["models"][0]["path"] == str(a)
    assert not migrate.status(st)["propose"] and a.exists()


def test_migration_espace_insuffisant(mig, monkeypatch):
    import shutil
    migrate, st, a, *_ = mig
    monkeypatch.setattr(shutil, "disk_usage", lambda p: type("U", (), {"free": 10})())
    with pytest.raises(RuntimeError, match="Espace insuffisant"):
        migrate.run(st, "copy")
    assert a.exists() and st["models"][0]["path"] == str(a)


def test_migration_fichier_inaccessible(mig):
    migrate, st, a, *_ = mig
    a.unlink()
    r = migrate.run(st, "copy")
    assert r["errors"] and r["copied"] == []


# ── Dossier des données ──────────────────────────────────────────────────────
def test_dossier_des_donnees():
    h = Path("/home/u")
    no = lambda p: False  # noqa: E731
    assert P.data_home({"SEYDAM_HOME": "/srv/s"}, h, "linux", no) == Path("/srv/s")
    assert P.data_home({}, h, "linux", lambda p: True) == h / ".seydam-ai"             # installation existante gardée
    assert P.data_home({}, h, "darwin", lambda p: True) == h / ".seydam-ai"
    assert P.data_home({}, h, "linux", no) == h / ".local" / "share" / "seydam-ai"
    assert P.data_home({"XDG_DATA_HOME": "/x"}, h, "linux", no) == Path("/x/seydam-ai")
    assert P.data_home({}, h, "darwin", no) == h / "Library" / "Application Support" / "seydam-ai"
    assert P.data_home({}, h, "win32", no) == h / ".seydam-ai"


def test_rien_de_propre_a_une_machine():
    src = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "seydam").rglob("*.py"))
    for bad in ("kaneh", "wsl --install -d Ubuntu"):
        assert bad not in src, bad
    assert "désactive Smart App Control" not in src   # jamais conseillé : la signature est la vraie solution


def test_install_sh():
    sh = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert sh.startswith("#!/usr/bin/env sh") and "\r\n" not in sh
    for need in ("python3.11", "-m venv", "requirements.txt", ".local/bin", "Application Support", "XDG_DATA_HOME", ".seydam-ai"):
        assert need in sh, need


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="PR_SET_PDEATHSIG : Linux seulement")
def test_moteur_lance_depuis_un_fil_survit_a_ce_fil():
    """Sous Linux, PR_SET_PDEATHSIG suit le FIL qui lance le processus : un moteur lancé depuis un fil de travail ne doit
    pas s'arrêter à la fin de ce fil (régression : moteur tué juste après « Prêt »)."""
    import subprocess
    import threading
    import time
    from seydam.util import spawn
    box = {}
    t = threading.Thread(target=lambda: box.update(p=spawn([sys.executable, "-c", "import time; time.sleep(30)"], stdin=subprocess.DEVNULL)))
    t.start()
    t.join()
    time.sleep(1.0)
    p = box["p"]
    try:
        assert p.poll() is None
    finally:
        p.kill()
        p.wait(5)
