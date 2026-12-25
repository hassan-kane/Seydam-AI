"""Outils communs des vérifications réelles (tests/reel) : lancées à la main ou par .github/workflows/reel.yml, jamais par pytest."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

ICI = Path(__file__).resolve().parent
RACINE = ICI.parents[1]
sys.path[:0] = [str(RACINE), str(RACINE / "tests")]
MDP = "Une longue phrase d'essai 42"       # compte jetable, dans un dossier jetable


def dire(quoi: str, detail="") -> None:
    print(f"✓ {quoi}" + (f" : {detail}" if detail != "" else ""), flush=True)


def verifier(ok, quoi: str, detail="") -> None:
    if not ok:
        raise AssertionError(f"{quoi} : {detail}")
    dire(quoi, detail)


def port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ouvert(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def attendre(geste, quoi: str, secondes: float = 120, pas: float = 0.4):
    """Répète `geste` jusqu'à une réponse vraie ; une connexion refusée compte comme « pas encore »."""
    fin, dernier = time.time() + secondes, None
    while time.time() < fin:
        try:
            if r := geste():
                return r
        except (httpx.HTTPError, OSError, ValueError, KeyError) as e:
            dernier = e
        time.sleep(pas)
    raise AssertionError(f"Délai dépassé : {quoi} ({dernier})")


def preparer(home: Path, port: int, moteur: int, python: str = sys.executable, dossier: Path = RACINE, env: dict | None = None) -> None:
    """Dossier de données prêt à servir, avec le faux moteur des tests."""
    from test_server import MOCK, SETUP
    home.mkdir(parents=True, exist_ok=True)
    (home / "m.gguf").write_bytes(b"GGUF")
    (home / "notes").mkdir(exist_ok=True)
    subprocess.run([python, "-c", SETUP, str(MOCK), str(home / "m.gguf"), str(port), str(moteur), str(home / "notes")], cwd=dossier,
                   env=env or {**os.environ, "SEYDAM_HOME": str(home), "PYTHONPATH": str(dossier), "PYTHONUTF8": "1"}, check=True)


class Seydam:
    """Un vrai serveur Seydam sur cette machine, dans un dossier jetable."""

    def __init__(self, home: Path, **env):
        self.home, self.port, self.moteur = home, port_libre(), port_libre()
        self.base = f"http://localhost:{self.port}"
        preparer(home, self.port, self.moteur)
        self.log = home / "serveur.log"
        self.p = subprocess.Popen([sys.executable, "-m", "seydam", "serve", "--no-browser"], cwd=RACINE, stdout=open(self.log, "wb"), stderr=subprocess.STDOUT,
                                  env={**os.environ, "SEYDAM_HOME": str(home), "PYTHONPATH": str(RACINE), "PYTHONUTF8": "1", **env})
        self.c = self.client()
        attendre(lambda: self.c.get("/api/status").status_code in (200, 401), "démarrage de Seydam")

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=self.base, headers={"Origin": self.base}, timeout=30)

    def administrateur(self) -> httpx.Client:
        r = self.c.post("/api/auth/setup", json={"name": "chef", "password": MDP})
        verifier(r.status_code == 200, "compte administrateur créé", r.text[:200] if r.status_code != 200 else "")
        # sinon, tant qu'il n'y a qu'un compte, tout visiteur de cet ordinateur est connecté d'office
        assert self.c.put("/api/auth/admin/policy", json={"autoLogin": False}).status_code == 200
        verifier(self.client().get("/api/conversations").status_code == 401, "sans connexion : refusé")
        return self.c

    def journal(self, n: int = 3000) -> str:
        return self.log.read_text("utf-8", "replace")[-n:]

    def __enter__(self):
        return self

    def __exit__(self, typ, *_):
        if typ:
            print("── journal de Seydam ──\n" + self.journal(), flush=True)
        self.p.terminate()
        self.p.wait(30)
