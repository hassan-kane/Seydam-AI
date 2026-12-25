"""Laboratoire : exécuter du code et des langages scientifiques dans un bac à sable, sur la machine.

Chaque essai tourne dans un processus neuf, sans aucun droit : Deno (signé, sous Windows, macOS et Linux) refuse le réseau,
l'écriture, les programmes et la lecture hors du dossier des langages. Les langages eux-mêmes sont compilés en WebAssembly : une
faille dans l'un d'eux reste enfermée deux fois. Ils sont téléchargés à la demande, en version fixée, avec empreinte vérifiée.

Un essai a une durée, une mémoire et une sortie limitées. Rien n'est gardé après lui, sauf ce qu'il rend (texte, tableaux,
images, fichiers), que l'appelant affiche.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tarfile
import threading
import time
import zipfile
from pathlib import Path

from . import platforms
from .config import P
from .util import NO_WINDOW, download

DENO = "2.9.10"
_DENO = {   # système, processeur → (nom, SHA-256, octets)
    ("windows", "x64"): ("x86_64-pc-windows-msvc", "a450f28de01bcad49005eb4a1963883e871c19a0a1f642292882e5d079f3482d", 44231544),
    ("windows", "arm64"): ("aarch64-pc-windows-msvc", "e596785f62cff5b634258f31b09bb13dc4ed5d545e8a6daad387d48821ca009f", 41973695),
    ("macos", "x64"): ("x86_64-apple-darwin", "23cf3f22b41bed39eb3b417f75420125241a6813f82d2e13c582b3d7da54f26c", 44117220),
    ("macos", "arm64"): ("aarch64-apple-darwin", "ca251cc3a3e5372d6e3e45fe897f618b85b810996d23397d5c07c2581e7d0b85", 39611127),
    ("linux", "x64"): ("x86_64-unknown-linux-gnu", "8ce63c0f2940d01c56d01c24669876398f2308ace98791f0648e882e09cb2b63", 43006120),
    ("linux", "arm64"): ("aarch64-unknown-linux-gnu", "1bd35139f9c0834e9b79d251584109cbe645954262f6378de313dae527d98e2c", 40843093)}
NPM = "https://registry.npmjs.org/"
NUGET = "https://api.nuget.org/v3-flatcontainer/"
_WASI = ("wasi", "@bjorn3/browser_wasi_shim/-/browser_wasi_shim-0.4.2.tgz", "9c0281520d0e99f027ec7c1c79b4036c0f8168ed9bf98aba19db4737a1333782", 31373)
# paquet installable → archives (dossier, adresse, SHA-256, octets) et langages apportés
PAQUETS: dict[str, dict] = {
    "python": {"nom": "Python scientifique et SQL", "licence": "PSF, MPL-2.0, BSD", "langues": ["python", "sql"], "essentiel": True, "plus": 66_300_000,
               "archives": [("python", "pyodide/-/pyodide-314.0.8.tgz", "9a52704e0ae5b07aaacb8e4fed9f1658e8024694a078695ea45ac79dee4cefcb", 6487361)]},
    "chimie": {"nom": "Chimie (SMILES)", "licence": "BSD-3-Clause", "langues": ["smiles"], "essentiel": True,
               "archives": [("chimie", "@rdkit/rdkit/-/rdkit-2026.9.3.tgz", "9ab999d80d39a0087a76cea0c4db2685a2eda47ba39333369d309a9f699e1ac6", 2468328)]},
    "logique": {"nom": "Prolog", "licence": "BSD-2-Clause", "langues": ["prolog"], "essentiel": True,
                "archives": [("prolog", "swipl-wasm/-/swipl-wasm-8.3.1.tgz", "f1e05211bd12049fcb49d95b233ab6f5060129b15f35218b14226a1eb69d4337", 5175648)]},
    "lua": {"nom": "Lua", "licence": "MIT", "langues": ["lua"], "essentiel": True,
            "archives": [("lua", "wasmoon/-/wasmoon-1.16.0.tgz", "7a07cb6d39af10911fabd50740833477b18b47b6f03148f15218edf474c8af56", 160431)]},
    "c": {"nom": "C et C++", "licence": "Apache-2.0 (LLVM), ISC", "langues": ["c", "cpp"],
          "archives": [("c", "@yowasp/clang/-/clang-22.0.0-git20695-13.tgz", "1fb5582be2ef27b0d2452ea5972b59bbc64b6cbbf99c33c4ac3510c60f3f56d6", 26954747), _WASI]},
    "r": {"nom": "R (statistiques)", "licence": "GPL-2", "langues": ["r"],
          "archives": [("r", "webr/-/webr-0.6.1.tgz", "f9b59c8e179f2348110d74c6422f672912ada2df27ce32a902bfb4f3610de89b", 37801241)]},
    "ruby": {"nom": "Ruby", "licence": "BSD-2-Clause, Ruby", "langues": ["ruby"],
             "archives": [("ruby", "@ruby/3.4-wasm-wasi/-/3.4-wasm-wasi-2.10.1.tgz", "2e709bd9eddefe1c5d63e9fc0391a35cce4754e936d8a2f24b8582f6d5c2ea88", 29979485)]},
    "octave": {"nom": "Octave (calcul numérique, proche de MATLAB)", "licence": "GPL-3", "langues": ["octave"],
               "archives": [("octave", "@liudonghua123/octave-wasm/-/octave-wasm-0.0.1.tgz", "bc5059b8f5aab872060bc165f1f32ca7b38e651967466b25a87111626b6813d7", 4350620)]},
    "java": {"nom": "Java", "licence": "GPL-2 + Classpath, Apache-2.0", "langues": ["java"],
             "archives": [("java", "@live-codes/java-wasm/-/java-wasm-0.1.0.tgz", "885006c6a8f97cb90e93bf37498d4b16ca4f386731f9f8b5f08898e5b6c37de0", 4463264)]},
    "go": {"nom": "Go", "licence": "Apache-2.0, BSD-3-Clause", "langues": ["go"],
           "archives": [("go", "yaegi-wasm/-/yaegi-wasm-1.0.2.tgz", "a603532a2ac86a7adfaf0a3cb593879805db11d11e44fefc4e6c87cf30da442b", 8469860)]},
    "php": {"nom": "PHP", "licence": "PHP-3.01, Apache-2.0", "langues": ["php"],
            "archives": [("php", "php-wasm/-/php-wasm-0.2.0.tgz", "c8f15b8dca23da7de3effd40db713efc4abcf8bac7647f1aeaba6943d512b6e2", 23048354),
                         ("mbstring", "php-wasm-mbstring/-/php-wasm-mbstring-0.2.0.tgz", "79a63ab0c8f1e4a418197df802b667d64a0f5149e8ced37eb6e3f04cb5e04145", 4045220)]},
    "csharp": {"nom": "C#", "licence": "MIT", "langues": ["csharp"],   # .NET 10 et son compilateur, publiés par Microsoft
               "archives": [("dotnet", NUGET + "microsoft.netcore.app.runtime.mono.browser-wasm/10.0.16/microsoft.netcore.app.runtime.mono.browser-wasm.10.0.16.nupkg", "9415136ca53af191126c92b09cff3be8bd4085c83126305fa35bd8b4dd2af852", 24583825),
                            ("csc", NUGET + "microsoft.net.compilers.toolset/5.0.0/microsoft.net.compilers.toolset.5.0.0.nupkg", "e3f0207e7a8caf2cf79ad8f276eb20b2b880b3a7bb0e8ad27b4d3183d0a81627", 22199160)]},
    "perl": {"nom": "Perl", "licence": "Artistic-1.0, Apache-2.0", "langues": ["perl"],
             "archives": [("perl", "@6over3/zeroperl-ts/-/zeroperl-ts-1.0.10.tgz", "c46c5ffff4f2c2216137a6b34b4eb03f5554e17a2b88979463c5f61dffb36fed", 15311357)]},
    "rust": {"nom": "Rust", "licence": "MIT, Apache-2.0", "langues": ["rust"],
             "archives": [("rust", "@live-codes/wasm-rustc/-/wasm-rustc-0.2.0.tgz", "70f0fa6ae107b0b3f5e913b46a52cc36d5105734437b46682b7f2fe9ae9a4a82", 59046954), _WASI]}}
# fichiers d'une archive qui ne servent pas ici : autres versions, autres formats
INUTILES = {"php": r"php8\.[01235]-|-web\.|^Php(Web|Worker)|(?<!6733ae879e026f8b36961884052b87de4def4e15)\.wasm$", "mbstring": r"php8\.[01235]", "perl": r"^dist/cjs/", "rust": r"\.so\.gz$",
            "dotnet": r"^(?!runtimes/browser-wasm/lib/.*\.dll$|runtimes/browser-wasm/native/(dotnet(\.native|\.runtime)?\.js|dotnet\.native\.wasm|icudt\.dat|System\.Private\.CoreLib\.dll)$|[A-Z-]+\.TXT$)",
            "csc": r"^(?!tasks/netcore/bincore/(csc|Microsoft\.CodeAnalysis(\.CSharp)?)\.dll$)"}
LANGUES = {"python": "Python", "sql": "SQL", "r": "R", "c": "C", "cpp": "C++", "js": "JavaScript", "ts": "TypeScript", "ruby": "Ruby", "lua": "Lua", "prolog": "Prolog", "smiles": "SMILES",
           "octave": "Octave", "java": "Java", "go": "Go", "rust": "Rust", "php": "PHP", "perl": "Perl", "csharp": "C#"}
ALIAS = {"py": "python", "python3": "python", "sqlite": "sql", "c++": "cpp", "cc": "cpp", "javascript": "js", "node": "js", "typescript": "ts", "rb": "ruby", "swipl": "prolog", "matlab": "octave", "m": "octave", "golang": "go", "pl": "perl", "rs": "rust", "c#": "csharp", "cs": "csharp", "dotnet": "csharp", "molecule": "smiles", "chimie": "smiles"}
PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/"
SCIENCES = ("numpy", "scipy", "sympy", "matplotlib", "pandas", "networkx", "scikit-learn", "astropy", "biopython", "pycryptodome", "statsmodels", "gmpy2", "uncertainties", "sqlite3")
DUREE, DUREE_MAX, MAX_CODE, MAX_SORTIE, MAX_FICHIERS = 60, 180, 200_000, 24 << 20, 25 << 20
_places = threading.BoundedSemaphore(2)
_cours: dict[str, subprocess.Popen] = {}   # personne → essai en cours, pour pouvoir l'arrêter


class LaboError(ValueError):
    pass


def dossier() -> Path:
    return P.home / "labo"


def moteur() -> Path:
    return dossier() / "moteur" / ("deno.exe" if platforms.os_name() == "windows" else "deno")


def _deno() -> tuple[str, str, int] | None:
    return _DENO.get((platforms.os_name(), "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"))


def impossible() -> str | None:
    return None if _deno() else "Le laboratoire n'existe pas encore pour ce type d'ordinateur."


def _version(k: str) -> str:
    """Change quand une archive change : un paquet d'une ancienne version compte comme absent."""
    return hashlib.sha256(json.dumps([PAQUETS[k]["archives"], SCIENCES if k == "python" else 0]).encode()).hexdigest()[:16]


def installe(k: str) -> bool:
    try:
        return moteur().is_file() and (dossier() / f"{k}.ok").read_text(encoding="utf-8") == _version(k)
    except OSError:
        return False


def paquet(langue: str) -> str | None:
    return next((k for k, p in PAQUETS.items() if langue in p["langues"]), None)


def prete(langue: str) -> bool:
    k = paquet(langue)
    return installe(k) if k else langue in LANGUES and moteur().is_file()


def langues_pretes() -> list[str]:
    return [l for l in LANGUES if prete(l)]


def catalogue() -> list[dict]:
    d = _deno()
    return [{"id": k, "nom": p["nom"], "licence": p["licence"], "langues": p["langues"], "essentiel": bool(p.get("essentiel")), "installe": installe(k),
             "octets": sum(a[3] for a in p["archives"]) + p.get("plus", 0) + (0 if moteur().is_file() or not d else d[2])} for k, p in PAQUETS.items()]


# ── Installation ──────────────────────────────────────────────────────────────
def _extraire(archive: Path, vers: Path, inutile: str | None = None) -> None:
    """Archive npm (tout est sous « package/ ») ou NuGet (un zip). Ni lien, ni chemin qui sort du dossier."""
    neuf = vers.with_name(vers.name + ".neuf")
    shutil.rmtree(neuf, ignore_errors=True)
    paquet_zip = zipfile.is_zipfile(archive)
    with zipfile.ZipFile(archive) if paquet_zip else tarfile.open(archive, "r:gz") as t:
        for m in t.infolist() if paquet_zip else t:
            nom = m.filename if paquet_zip else m.name.split("/", 1)[1] if "/" in m.name else ""
            if (m.is_dir() if paquet_zip else not m.isfile()) or not nom or nom.startswith("/") or ".." in nom.split("/") or ":" in nom or "\\" in nom:
                continue
            if nom.endswith((".map", ".d.ts")) or "/tests/" in nom or "ruby.debug" in nom or inutile and re.search(inutile, nom):   # inutile pour exécuter
                continue
            c = neuf / nom
            c.parent.mkdir(parents=True, exist_ok=True)
            with (t.open(m) if paquet_zip else t.extractfile(m)) as src, open(c, "wb") as dst:
                shutil.copyfileobj(src, dst)
    shutil.rmtree(vers, ignore_errors=True)
    neuf.replace(vers)


def _adapter_r(d: Path) -> None:
    """R charge son moteur par un chemin de fichier, que Deno refuse sous Windows : on lui donne une adresse « file: »."""
    p = d / "dist" / "webr-worker.js"
    s = p.read_text(encoding="utf-8")
    avant = 'await import((await import("path")).default.resolve(e))'
    if s.count(avant) != 1:
        raise LaboError("R n'a pas pu être préparé : réessaie après une mise à jour de Seydam.")
    p.write_text(s.replace(avant, 'const u=(await import("node:url")).pathToFileURL(e).href,q=await import("node:path");globalThis.__filename=e;globalThis.__dirname=q.dirname(e);'
                                  'globalThis.require=(await import("node:module")).createRequire(u);await import(u)'), encoding="utf-8")


def _sciences(progress) -> None:
    """Bibliothèques Python : liste et empreintes viennent du verrou livré dans l'archive déjà vérifiée."""
    from concurrent.futures import ThreadPoolExecutor

    from .engine import verify_sha256
    d = dossier() / "python"
    P_ = json.loads((d / "pyodide-lock.json").read_text(encoding="utf-8"))["packages"]
    voulus: set[str] = set()

    def ajouter(n: str) -> None:
        n = n.lower().replace("_", "-")
        if n in P_ and n not in voulus:
            voulus.add(n)
            for x in P_[n]["depends"]:
                ajouter(x)
    for n in SCIENCES:
        ajouter(n)
    fait, verrou = [0], threading.Lock()

    def un(n: str) -> None:
        f = d / P_[n]["file_name"]
        if not f.exists():
            verify_sha256(download(PYODIDE + f.name, P.downloads / f.name, f.name, lambda _i: None), P_[n]["sha256"])
            shutil.move(P.downloads / f.name, f)
        with verrou:
            fait[0] += 1
            if progress:
                progress({"label": "Bibliothèques scientifiques", "done": fait[0], "total": len(voulus), "speed": 0})
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(un, sorted(voulus)))


def installer(paquets: list[str], progress=None) -> None:
    from .engine import _extract, verify_sha256
    if (why := impossible()):
        raise LaboError(why)
    d = dossier()
    if not moteur().is_file():
        nom, sha, _n = _deno()
        f = download(f"https://github.com/denoland/deno/releases/download/v{DENO}/deno-{nom}.zip", P.downloads / f"deno-{DENO}-{nom}.zip", "Laboratoire", progress)
        verify_sha256(f, sha)
        moteur().parent.mkdir(parents=True, exist_ok=True)
        _extract(f, moteur().parent)
        f.unlink(missing_ok=True)
        if platforms.os_name() != "windows":
            moteur().chmod(0o755)
    for k in paquets:
        if k not in PAQUETS or installe(k):
            continue
        for nom, adresse, sha, _n in PAQUETS[k]["archives"]:
            f = download(adresse if adresse.startswith("https://") else NPM + adresse, P.downloads / adresse.rsplit("/", 1)[1], PAQUETS[k]["nom"], progress)
            verify_sha256(f, sha)
            _extraire(f, d / nom, INUTILES.get(nom))
            f.unlink(missing_ok=True)
        if k == "r":
            _adapter_r(d / "r")
        if k == "python":
            _sciences(progress)
        (d / f"{k}.ok").write_text(_version(k), encoding="utf-8")


def retirer(k: str | None = None) -> None:
    if k is None:
        shutil.rmtree(dossier(), ignore_errors=True)
    elif k in PAQUETS:
        (dossier() / f"{k}.ok").unlink(missing_ok=True)
        partages = {a[0] for x, p in PAQUETS.items() if x != k and installe(x) for a in p["archives"]}   # un outil commun reste tant qu'un autre langage s'en sert
        for nom, *_ in PAQUETS[k]["archives"]:
            if nom not in partages:
                shutil.rmtree(dossier() / nom, ignore_errors=True)


# ── Exécution ─────────────────────────────────────────────────────────────────
MAX_MEMOIRE = 3_500_000_000
MODULES = ("path", "fs", "url", "worker_threads", "module", "crypto", "os", "util", "vm", "zlib", "http", "https", "stream", "buffer", "child_process")
VARIABLES = "JCO_DEBUG,TEXT_ENCODING,TEXT_DECODER,NODE_ENV,PHP_VERSION"   # lues par les bibliothèques ; absentes de toute façon


def commande() -> tuple[list[str], dict]:
    racine, script = dossier().resolve().as_posix(), (Path(__file__).parent / "labo_js").resolve()
    carte = dossier() / "modules.json"
    voulu = json.dumps({"imports": {m: "node:" + m for m in MODULES}})
    if not carte.is_file() or carte.read_text(encoding="utf-8") != voulu:
        carte.write_text(voulu, encoding="utf-8")
    cmd = [str(moteur()), "run", "--quiet", "--no-prompt", "--no-remote", "--no-npm", "--no-config", "--no-lock", f"--import-map={carte}",
           "--v8-flags=--max-old-space-size=1536,--wasm-max-mem-pages=32768", f"--allow-env={VARIABLES}", "--allow-read=" + racine.replace(",", ",,"), str(script / "executer.mjs"), racine]
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMPDIR") if k in os.environ}
    return cmd, {**env, "NO_COLOR": "1", "DENO_NO_UPDATE_CHECK": "1", "DENO_DIR": str(dossier() / "cache")}


def executer(langue: str, code: str, entree: str = "", fichiers: list[dict] | None = None, duree: int = DUREE, qui: str = "local") -> dict:
    """→ {ok, langue, elements: [{t: out|err|table|latex|image|fichier, …}], arret: None|temps|sortie|memoire|panne|demande, ms}.
    fichiers : [{nom, data: bytes}]."""
    langue = ALIAS.get(str(langue).lower(), str(langue).lower())
    if langue not in LANGUES:
        raise LaboError("Ce langage n'est pas dans le laboratoire.")
    if not code.strip():
        raise LaboError("Écris d'abord quelque chose à exécuter.")
    if len(code) > MAX_CODE or sum(len(f["data"]) for f in fichiers or []) > MAX_FICHIERS:
        raise LaboError("Cet essai est trop volumineux pour le laboratoire.")
    if not prete(langue):
        raise LaboError("Ce langage n'est pas encore installé dans le laboratoire.")
    envoi = json.dumps({"langue": langue, "code": code, "entree": entree[:1_000_000],
                        "fichiers": [{"nom": Path(f["nom"]).name, "data": base64.b64encode(f["data"]).decode()} for f in fichiers or []]}).encode()
    if not _places.acquire(timeout=30):
        raise LaboError("Le laboratoire fait déjà deux essais : réessaie dans un instant.")
    try:
        return _lancer(langue, envoi, max(1, min(int(duree), DUREE_MAX)), qui)
    finally:
        _places.release()


def arreter(qui: str) -> bool:
    p = _cours.get(qui)
    if p and p.poll() is None:
        p.seydam_demande = True
        p.kill()
        return True
    return False


def _memoire(p: subprocess.Popen) -> int:
    """Mémoire prise par le processus, en octets (0 si illisible)."""
    try:
        if platforms.os_name() == "windows":
            import ctypes
            from ctypes import wintypes

            class Compteurs(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("defauts", wintypes.DWORD), *((n, ctypes.c_size_t) for n in ("pic", "presente", "a", "b", "c", "d", "engagee", "picEngagee"))]
            c = Compteurs(cb=ctypes.sizeof(Compteurs))
            f = ctypes.windll.kernel32.K32GetProcessMemoryInfo
            f.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
            return max(c.presente, c.engagee) if f(int(p._handle), ctypes.byref(c), c.cb) else 0
        if platforms.os_name() == "linux":
            return int(Path(f"/proc/{p.pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        return int(subprocess.run(["ps", "-o", "rss=", "-p", str(p.pid)], capture_output=True, text=True, timeout=5).stdout.strip() or 0) * 1024
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def _lancer(langue: str, envoi: bytes, duree: int, qui: str) -> dict:
    cmd, env = commande()
    t0 = time.time()
    basse = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=dossier(), creationflags=NO_WINDOW | basse)
    _cours[qui] = p
    arret: list[str] = []

    def couper(pourquoi: str) -> None:
        if p.poll() is None:
            arret.append(pourquoi)
            p.kill()
    minuteur = threading.Timer(duree, couper, ("temps",))
    minuteur.start()

    def surveiller() -> None:   # V8 ne compte ni les tampons ni la mémoire de WebAssembly dans sa propre limite
        while p.poll() is None:
            if _memoire(p) > MAX_MEMOIRE:
                return couper("memoire")
            time.sleep(0.1 if platforms.os_name() != "macos" else 0.5)
    threading.Thread(target=surveiller, daemon=True).start()
    pannes: list[bytes] = []
    lecteur = threading.Thread(target=lambda: pannes.append(p.stderr.read(200_000)), daemon=True)
    lecteur.start()

    def ecrire() -> None:
        try:
            p.stdin.write(envoi)
            p.stdin.close()
        except OSError:
            pass
    threading.Thread(target=ecrire, daemon=True).start()
    elements, fin, taille = [], None, 0
    try:
        while (l := p.stdout.readline(MAX_SORTIE + 1)):
            taille += len(l)
            if taille > MAX_SORTIE or len(elements) > 20_000:
                couper("sortie")
                break
            try:
                e = json.loads(l)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            if e.get("t") == "fin":
                fin = bool(e.get("ok"))
            elif e.get("t") in ("out", "err") and elements and elements[-1]["t"] == e["t"] and len(elements[-1]["x"]) < 200_000:
                elements[-1]["x"] += "\n" + str(e.get("x"))
            elif e.get("t") in ("out", "err", "table", "latex", "image", "fichier"):
                elements.append(e)
        p.wait(10)
    except subprocess.TimeoutExpired:
        p.kill()
    finally:
        minuteur.cancel()
        if p.poll() is None:
            p.kill()
        p.stdout.close()
        if _cours.get(qui) is p:
            del _cours[qui]
    lecteur.join(2)
    if getattr(p, "seydam_demande", False):
        arret[:] = ["demande"]
    if fin is None and not arret:   # le processus est mort en route
        panne = b"".join(pannes).decode("utf-8", "replace")
        arret.append("memoire" if "memory" in panne.lower() or not panne.strip() else "panne")
        if panne.strip() and arret[0] == "panne":
            elements.append({"t": "err", "x": panne.strip()[-1500:]})
    return {"ok": bool(fin) and not arret, "langue": langue, "elements": elements, "arret": arret[0] if arret else None, "ms": round((time.time() - t0) * 1000)}


def texte(r: dict, n: int = 8000) -> str:
    """Le résultat tel que le modèle le lit : sortie, tableaux en texte, et ce que la personne voit à côté."""
    L = []
    for e in r["elements"]:
        if e["t"] == "out":
            L.append(("Suite de la sortie :\n" if L and L[-1].startswith("Erreurs :\n") else "") + e["x"])
        elif e["t"] == "err":
            L.append("Erreurs :\n" + e["x"])
        elif e["t"] == "latex":
            L.append("$$" + e["x"] + "$$")
        elif e["t"] == "table":
            L.append(" | ".join(map(str, e["cols"])) + "\n" + "\n".join(" | ".join(map(str, l)) for l in e["lignes"][:60]) + (f"\n(… {e['total']} lignes au total)" if e.get("total", 0) > 60 else ""))
        elif e["t"] == "image":
            L.append("(image affichée à l'utilisateur)")
        elif e["t"] == "fichier":
            L.append(f"(fichier proposé à l'utilisateur : {e['nom']})")
    s = "\n".join(L) or "(aucune sortie)"
    s = s if len(s) <= n else s[:n * 2 // 3] + "\n[…]\n" + s[-n // 3:]
    return s + {"temps": "\nArrêté : temps dépassé.", "sortie": "\nArrêté : trop de sortie.", "memoire": "\nArrêté : mémoire épuisée.", "panne": "\nArrêté : panne du langage.", "demande": "\nArrêté par la personne."}.get(r["arret"] or "", "")
