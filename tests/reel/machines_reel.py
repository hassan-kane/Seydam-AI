"""Partage de puissance entre deux Seydam, sur un vrai réseau : deux conteneurs, chacun son adresse, son nom et son certificat.

    python tests/reel/machines_reel.py DOSSIER_JETABLE

Demande Docker sous Linux (les conteneurs sont joints par leur adresse). Le moteur est celui des tests."""
import json
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from commun import MDP, RACINE, attendre, dire, verifier  # noqa: E402

T = Path(sys.argv[1]).resolve()
T.mkdir(parents=True)
IMAGE, RESEAU = "seydam-reel", "seydam-reel"
IP = {"preteur": "10.77.0.10", "emprunteur": "10.77.0.20"}
PASSERELLE = "10.77.0.1"


def docker(*a, tolerer: bool = False) -> str:
    r = subprocess.run(["docker", *a], capture_output=True, text=True, encoding="utf-8")
    if r.returncode and not tolerer:
        raise RuntimeError(f"docker {a[:3]} : {(r.stdout + r.stderr)[-2500:]}")
    return r.stdout + r.stderr


def nettoyer() -> None:
    docker("rm", "-f", *IP, tolerer=True)
    docker("network", "rm", RESEAU, tolerer=True)


def demarrer(nom: str) -> httpx.Client:
    docker("run", "-d", "--name", nom, "--hostname", nom, "--network", RESEAU, "--ip", IP[nom], "-e", f"SEYDAM_ADMIN_PASSWORD={MDP}", IMAGE, "sh", "-ec",
           "mkdir -p /donnees/notes; printf GGUF > /donnees/m.gguf\n"
           "python -c \"import sys; sys.path.insert(0, 'tests'); from test_server import MOCK, SETUP; sys.argv = ['x', str(MOCK), '/donnees/m.gguf', '8090', '8091', '/donnees/notes']; exec(SETUP)\"\n"
           "python -m seydam compte --admin chef\nexec python -m seydam serve --lan --no-browser")
    return connecter(IP[nom])


def connecter(ip: str) -> httpx.Client:
    c = httpx.Client(base_url=f"https://{ip}:8090", headers={"Origin": f"https://{ip}:8090"}, verify=False, timeout=60, trust_env=False)
    attendre(lambda: c.get("/api/auth/state").status_code == 200, f"démarrage de {ip}")
    r = c.post("/api/auth/login", json={"name": "chef", "password": MDP})
    assert r.status_code == 200, r.text
    attendre(lambda: c.get("/api/status").json()["status"] == "ready", f"moteur de {ip}")
    return c


def parler(c: httpx.Client, texte: str, pendant=None) -> list[dict]:
    """Une question dans Discussion ; `pendant` est appelé une fois la réponse commencée."""
    ev = []
    with c.stream("POST", "/api/chat", json={"content": texte, "attachments": [], "settings": {"temperature": 0, "autoModel": False}}, timeout=150) as r:
        assert r.status_code == 200, r.read()
        for ligne in r.iter_lines():
            if ligne.startswith("data: "):
                ev.append(json.loads(ligne[6:]))
                if pendant and sum(e["type"] == "delta" for e in ev) == 5:
                    pendant()
                    pendant = None
    return ev


def types(ev: list[dict]) -> set:
    return {e["type"] for e in ev}


def espion(vers: str) -> int:
    """Quelqu'un entre les deux machines : il présente son propre certificat et fait suivre tout le reste."""
    import os
    os.environ["SEYDAM_HOME"] = str(T / "espion")
    from seydam import auth_web
    cert, cle = auth_web.ensure_cert()
    ici = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ici.load_cert_chain(cert, cle)
    la = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    la.check_hostname, la.verify_mode = False, ssl.CERT_NONE
    ecoute = socket.create_server((PASSERELLE, 0))

    def passer(a, b):
        try:
            while m := a.recv(65536):
                b.sendall(m)
        except OSError:
            pass
        finally:
            for x in (a, b):
                x.close()

    def servir():
        while True:
            s, _ = ecoute.accept()
            try:
                a, b = ici.wrap_socket(s, server_side=True), la.wrap_socket(socket.create_connection((vers, 8090)))
            except OSError:
                continue
            for x, y in ((a, b), (b, a)):
                threading.Thread(target=passer, args=(x, y), daemon=True).start()
    threading.Thread(target=servir, daemon=True).start()
    return ecoute.getsockname()[1]


t = time.time()
subprocess.run(["docker", "build", "-q", "-t", IMAGE, "-f", "tests/reel/Dockerfile", "."], cwd=RACINE, check=True)
dire("image construite", f"{time.time() - t:.0f} s")
nettoyer()
docker("network", "create", "--subnet", "10.77.0.0/24", "--gateway", PASSERELLE, RESEAU)
try:
    B, A = demarrer("preteur"), demarrer("emprunteur")
    dire("deux Seydam ouverts au réseau, en HTTPS, avec leurs comptes")

    def lier(adresse: str, code: str) -> httpx.Response:
        return A.post("/api/machines/lier", json={"adresse": adresse, "code": code})

    def lien() -> dict:
        return A.post("/api/machines/verifier").json()["liens"][0]
    r = B.post("/api/machines/code")
    verifier(r.status_code == 400, "pas de code tant que le prêt n'est pas activé", r.json()["detail"])
    B.put("/api/machines", json={"preter": True, "nom": "PC du bureau"})
    code = B.post("/api/machines/code").json()
    verifier(f"{IP['preteur']}:8090" in code["adresses"], "adresse à recopier affichée", code["adresses"])
    r = lier(code["adresses"][0], "AAAA-AAAA")
    verifier(r.status_code == 400 and "Code refusé" in r.text, "mauvais code refusé")
    r = lier(f"{PASSERELLE}:{espion(IP['preteur'])}", code["code"])
    verifier(r.status_code == 400 and not B.get("/api/machines").json()["clients"], "quelqu'un entre les deux machines : liaison refusée", r.json()["detail"])
    r = lier(code["adresses"][0], code["code"])
    verifier(r.status_code == 200, "machines reliées", r.text[:300])
    pid = r.json()["ajoute"]
    li = attendre(lambda: (x := lien())["libre"] and x, "place libre chez le prêteur")
    verifier(li["nom"] == "PC du bureau" and li["modele"], "modèle prêté vu par l'autre machine", (li["modele"], li["libre"]))
    verifier(lier(code["adresses"][0], code["code"]).status_code == 400, "code déjà servi : refusé")

    # ── Répondre avec l'autre machine ──
    mid = next(m["id"] for m in A.get("/api/status").json()["models"] if m["id"].startswith(f"@{pid}/"))
    verifier(A.post("/api/model", json={"id": mid}).json()["ok"], "modèle prêté choisi", mid)
    avant = B.get("/api/machines").json()["clients"][0]["demandes"]
    ev = parler(A, "bonjour")
    verifier("done" in types(ev) and "error" not in types(ev) and B.get("/api/machines").json()["clients"][0]["demandes"] > avant, "réponse calculée par le prêteur")
    verifier(len(B.get("/api/conversations").json()) == 0, "rien de la conversation n'est gardé chez le prêteur")
    for chemin in ("/api/conversations", "/api/machines", "/v1/models"):
        etat = docker("exec", "emprunteur", "python", "-c",
                      "import re,ssl,urllib.request as u,urllib.error as e,pathlib as p\n"
                      "tok=next(m[0] for f in p.Path('/donnees').rglob('*.json') if (m:=re.search(r'\\bsm-[\\w-]{20,}', f.read_text('utf-8','replace'))))\n"
                      f"q=u.Request('https://{IP['preteur']}:8090{chemin}', headers={{'Authorization':'Bearer '+tok}})\n"
                      "try: print(u.urlopen(q, context=ssl._create_unverified_context()).status)\n"
                      "except e.HTTPError as x: print(x.code)").strip()
        verifier(etat in ("401", "403"), f"le jeton prêté n'ouvre pas {chemin}", etat)

    # ── Câble débranché en pleine réponse, puis nouvelle adresse ──
    t = time.time()
    ev = parler(A, "Donne une réponse longue", lambda: docker("network", "disconnect", RESEAU, "preteur"))
    verifier("done" in types(ev) and "error" not in types(ev) and "replace" in types(ev), "prêteur débranché en pleine réponse : reprise ici", f"{time.time() - t:.0f} s")
    verifier(lien()["joignable"] is False, "prêteur signalé absent")
    docker("network", "connect", "--ip", "10.77.0.55", RESEAU, "preteur")
    li = attendre(lambda: (x := lien())["joignable"] and x, "prêteur retrouvé", 60)
    verifier(li["adresse"] == "10.77.0.55:8090", "prêteur retrouvé à sa nouvelle adresse", li["adresse"])
    attendre(lambda: lien()["libre"], "place libre")
    ev = parler(A, "bonjour")
    verifier("done" in types(ev) and "error" not in types(ev), "réponse après le changement d'adresse")

    # ── Fin du prêt ──
    B = connecter("10.77.0.55")
    cid = B.get("/api/machines").json()["clients"][0]["id"]
    verifier(B.delete(f"/api/machines/clients/{cid}").status_code == 200 and lien()["refus"] is True, "prêt retiré par le prêteur : jeton refusé tout de suite")
    ev = parler(A, "bonjour")
    verifier("done" in types(ev) and "error" not in types(ev), "l'emprunteur continue seul")
except BaseException:
    for n in IP:
        print(f"── {n} ──\n" + docker("logs", "--tail", "60", n, tolerer=True), flush=True)
    raise
finally:
    nettoyer()
print("Machines reliées : tout est vérifié.")
