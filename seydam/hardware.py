"""Détection du matériel (Windows, Linux, macOS)."""
from __future__ import annotations

import base64
import json
import os
import platform
import re
import shutil
import sys
from pathlib import Path

from .util import GiB, run


def detect() -> dict:
    hw = {
        "os": {"platform": sys.platform, "arch": platform.machine().lower(), "release": platform.release(), "name": platform.platform()},
        "cpu": {"name": platform.processor() or "CPU", "logicalCores": os.cpu_count() or 4, "physicalCores": os.cpu_count() or 4, "features": {}},
        "ram": {"total": 0, "free": 0, "speedMTs": 0, "channels": 2},
        "gpus": [],
        "disk": {"free": shutil.disk_usage(Path.home()).free},
    }
    if sys.platform == "win32":
        _windows(hw)
    elif sys.platform.startswith("linux"):
        _linux(hw)
    elif sys.platform == "darwin":
        _mac(hw)
    nv = _nvidia()
    if nv:
        hw["gpus"] = nv + [g for g in hw["gpus"] if g["vendor"] != "nvidia"]
    name = hw["cpu"]["name"]
    hw["cpu"]["vendor"] = "intel" if re.search("intel", name, re.I) else "amd" if re.search("amd|ryzen|epyc", name, re.I) else "apple" if "Apple" in name else "other"
    hw["cpu"]["hybrid"] = bool(re.search(r"core\(tm\) ultra|core ultra|i[3579]-1[2-4]\d{3}", name, re.I))
    hw["ram"]["bandwidthGBs"] = _ram_bw(hw)
    for g in hw["gpus"]:
        g.setdefault("bandwidthGBs", _gpu_bw(g, hw))
    hw["gpus"].sort(key=lambda g: (g["integrated"], -g["vram"]))
    return hw


# ── Windows : CIM (PowerShell) + API Win32 via ctypes ─────────────────────────
_WIN = r"""
$ErrorActionPreference='SilentlyContinue'
$p = Get-CimInstance Win32_Processor | Select-Object -First 1 Name,NumberOfCores,NumberOfLogicalProcessors
$m = @(Get-CimInstance Win32_PhysicalMemory | ForEach-Object { @{cap=[double]$_.Capacity; speed=[int]$_.Speed; conf=[int]$_.ConfiguredClockSpeed} })
$os = Get-CimInstance Win32_OperatingSystem | Select-Object Caption
$v = @(Get-CimInstance Win32_VideoController | ForEach-Object { @{name=$_.Name; ram=[double]$_.AdapterRAM; drv=$_.DriverVersion} })
$reg = @(Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}' | ForEach-Object {
  $k = Get-ItemProperty $_.PSPath
  if ($k.DriverDesc) { $q = $k.'HardwareInformation.qwMemorySize'; if ($q -is [byte[]]) { $q = [BitConverter]::ToUInt64($q,0) }
    @{name=$k.DriverDesc; mem=[double]$q} } })
@{cpu=$p; mem=$m; os=$os; video=$v; reg=$reg} | ConvertTo-Json -Depth 4 -Compress
"""


def _arr(x):
    return [] if x is None else x if isinstance(x, list) else [x]


def _windows(hw: dict) -> None:
    import ctypes

    k32 = ctypes.windll.kernel32
    hw["cpu"]["features"] = {"avx": bool(k32.IsProcessorFeaturePresent(39)), "avx2": bool(k32.IsProcessorFeaturePresent(40)),
                             "avx512": bool(k32.IsProcessorFeaturePresent(41))}

    class MEM(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                    ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ext", ctypes.c_ulonglong)]
    m = MEM(); m.len = ctypes.sizeof(MEM)
    if k32.GlobalMemoryStatusEx(ctypes.byref(m)):
        hw["ram"]["total"], hw["ram"]["free"] = m.total, m.avail

    enc = base64.b64encode(_WIN.encode("utf-16-le")).decode()
    ok, out, _ = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc], timeout=60)
    try:
        d = json.loads(out.strip())
    except ValueError:
        return
    if d.get("cpu"):
        hw["cpu"]["name"] = (d["cpu"].get("Name") or hw["cpu"]["name"]).strip()
        hw["cpu"]["physicalCores"] = d["cpu"].get("NumberOfCores") or hw["cpu"]["physicalCores"]
        hw["cpu"]["logicalCores"] = d["cpu"].get("NumberOfLogicalProcessors") or hw["cpu"]["logicalCores"]
    hw["os"]["name"] = (d.get("os") or {}).get("Caption") or "Windows"
    mods = [x for x in _arr(d.get("mem")) if x.get("cap")]
    if mods:
        hw["ram"]["speedMTs"] = max(x.get("conf") or x.get("speed") or 0 for x in mods)
    reg = {x["name"]: x["mem"] for x in _arr(d.get("reg")) if x.get("mem")}
    for v in _arr(d.get("video")):
        name = v.get("name") or ""
        if not name or re.search("microsoft basic|remote|virtual|parsec|meta", name, re.I):
            continue
        vendor = "nvidia" if re.search("nvidia", name, re.I) else "amd" if re.search("amd|radeon", name, re.I) else "intel" if re.search("intel|arc", name, re.I) else "other"
        vram = reg.get(name) or v.get("ram") or 0
        hw["gpus"].append({"vendor": vendor, "name": name, "vram": vram, "freeVram": vram, "driver": v.get("drv"), "integrated": _integrated(vendor, name, vram)})


# ── Linux ─────────────────────────────────────────────────────────────────────
def _linux(hw: dict) -> None:
    try:
        ci = Path("/proc/cpuinfo").read_text()
        flags = (re.search(r"^flags\s*:\s*(.*)$", ci, re.M) or [None, ""])[1].split()
        hw["cpu"]["features"] = {"avx": "avx" in flags, "avx2": "avx2" in flags, "avx512": "avx512f" in flags}
        name = re.search(r"^model name\s*:\s*(.*)$", ci, re.M)
        if name:
            hw["cpu"]["name"] = name[1].strip()
        cores = set(re.findall(r"^physical id\s*:\s*(\d+)[\s\S]*?^core id\s*:\s*(\d+)", ci, re.M))
        if cores:
            hw["cpu"]["physicalCores"] = len(cores)
    except OSError:
        pass
    try:
        mi = Path("/proc/meminfo").read_text()
        hw["ram"]["total"] = int(re.search(r"MemTotal:\s*(\d+)", mi)[1]) * 1024
        hw["ram"]["free"] = int(re.search(r"MemAvailable:\s*(\d+)", mi)[1]) * 1024
    except (OSError, TypeError):
        pass
    try:
        hw["os"]["name"] = re.search(r'PRETTY_NAME="([^"]+)"', Path("/etc/os-release").read_text())[1]
    except (OSError, TypeError):
        pass
    ok, out, _ = run(["rocm-smi", "--showproductname", "--showmeminfo", "vram", "--json"])
    if ok:
        try:
            for c in json.loads(out).values():
                total, used = int(c.get("VRAM Total Memory (B)", 0)), int(c.get("VRAM Total Used Memory (B)", 0))
                hw["gpus"].append({"vendor": "amd", "name": c.get("Card series") or "AMD GPU", "vram": total, "freeVram": total - used, "integrated": total < 2 * GiB})
        except (ValueError, AttributeError):
            pass


# ── macOS (Apple Silicon : mémoire unifiée + Metal) ───────────────────────────
def _mac(hw: dict) -> None:
    get = lambda k: run(["sysctl", "-n", k])[1].strip()
    hw["cpu"]["name"] = get("machdep.cpu.brand_string") or hw["cpu"]["name"]
    hw["cpu"]["physicalCores"] = int(get("hw.perflevel0.physicalcpu") or get("hw.physicalcpu") or hw["cpu"]["physicalCores"])
    hw["ram"]["total"] = int(get("hw.memsize") or 0)
    hw["ram"]["free"] = hw["ram"]["total"] // 2
    hw["os"]["name"] = "macOS " + run(["sw_vers", "-productVersion"])[1].strip()
    if platform.machine() == "arm64":
        usable = hw["ram"]["total"] * (0.66 if hw["ram"]["total"] <= 36 * GiB else 0.75)
        hw["gpus"].append({"vendor": "apple", "name": hw["cpu"]["name"] + " GPU", "vram": usable, "freeVram": usable, "unified": True, "integrated": False})


def _nvidia() -> list[dict]:
    ok, out, _ = run(["nvidia-smi", "--query-gpu=index,name,memory.total,memory.free,driver_version,compute_cap", "--format=csv,noheader,nounits"])
    if not ok or not out.strip():
        return []
    head = run(["nvidia-smi"])[1]
    m = re.search(r"CUDA (?:UMD )?Version:\s*([\d.]+)", head)
    gpus = []
    for line in out.strip().splitlines():
        idx, name, total, free, drv, cc = [s.strip() for s in line.split(",")]
        gpus.append({"vendor": "nvidia", "index": int(idx), "name": name, "vram": int(total) * 1024 * 1024, "freeVram": int(free) * 1024 * 1024,
                     "driver": drv, "computeCap": float(cc) if cc.replace(".", "").isdigit() else None, "cudaVersion": m[1] if m else None, "integrated": False})
    return gpus


def free_vram_mib() -> int | None:
    ok, out, _ = run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"])
    return int(out.strip().splitlines()[0]) if ok and out.strip() else None


def _integrated(vendor: str, name: str, vram: float) -> bool:
    if vendor == "intel":
        return not re.search(r"arc\s*(\(tm\)\s*)?[ab]\d{3}", name, re.I)
    if vendor == "amd":
        return bool(re.search(r"radeon\(tm\) graphics|radeon graphics|vega \d+ graphics", name, re.I)) or vram < 1.5 * GiB
    return False


_GPU_BW = [
    (r"5090 laptop", 896), (r"5080 laptop", 896), (r"5070 ti laptop", 672), (r"5070 laptop", 384), (r"5060 laptop", 384),
    (r"4090 laptop", 576), (r"4080 laptop", 432), (r"4070 laptop", 256), (r"4060 laptop", 256), (r"4050 laptop", 192),
    (r"3080 ti laptop", 512), (r"3080 laptop", 448), (r"3070 laptop", 448), (r"3060 laptop", 336),
    (r"rtx pro 6000", 1792), (r"h100", 3350), (r"a100", 1935), (r"l40", 864), (r"a6000", 768),
    (r"5090", 1792), (r"5080", 960), (r"5070 ti", 896), (r"5070", 672), (r"5060 ti", 448), (r"5060", 448),
    (r"4090", 1008), (r"4080", 717), (r"4070 ti super", 672), (r"4070 ti", 504), (r"4070", 504), (r"4060 ti", 288), (r"4060", 272),
    (r"3090", 936), (r"3080 ti", 912), (r"3080", 760), (r"3070", 448), (r"3060 ti", 448), (r"3060", 360), (r"2080 ti", 616), (r"20[67]0", 448),
    (r"7900 xtx", 960), (r"7900 xt", 800), (r"7800 xt", 624), (r"7700 xt", 432), (r"7600", 288), (r"9070", 640), (r"69[05]0|6800", 512), (r"6700", 384),
    (r"arc.*b580", 456), (r"arc.*a770", 560), (r"arc.*a750", 512),
]


def _apple_bw(name: str) -> int:
    for pat, bw in [(r"m\d ultra", 800), (r"m4 max", 546), (r"m\d max", 400), (r"m4 pro", 273), (r"m3 pro", 150), (r"m\d pro", 200), (r"m4", 120), (r"m[23]", 100), (r"m1", 68)]:
        if re.search(pat, name, re.I):
            return bw
    return 100


def _ram_bw(hw: dict) -> int:
    if any(g["vendor"] == "apple" for g in hw["gpus"]):
        return _apple_bw(hw["cpu"]["name"])
    return round((hw["ram"]["speedMTs"] or 4800) * 8 * hw["ram"]["channels"] / 1000)


def _gpu_bw(g: dict, hw: dict) -> int:
    if g["vendor"] == "apple":
        return _apple_bw(hw["cpu"]["name"])
    for pat, bw in _GPU_BW:
        if re.search(pat, g["name"], re.I):
            return bw
    if g["integrated"]:
        return hw["ram"]["bandwidthGBs"] or 60
    return round(max(150, g["vram"] / GiB * 30))
