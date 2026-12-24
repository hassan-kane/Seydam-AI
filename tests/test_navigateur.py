"""Navigateur intégré : adresses permises, accords, vraie page pilotée, jamais Seydam dans son propre navigateur."""
import http.server
import threading
import time

import pytest

from seydam import navigateur as v

PAGE = """<!doctype html><meta charset=utf-8><title>Boutique</title><h1>Boutique</h1><label>Nom <input id=n></label>
<select id=s aria-label=Taille><option>Petit<option>Grand</select><button onclick="r.textContent='Bonjour '+n.value+' '+s.value">Valider</button>
<button onclick="throw new Error('panne prévue')">Casser</button><button onclick="window.open('/deux')">Fenêtre</button>
<a href="{interdit}">interne</a><a href="{cadre}">cadre</a><p id=r></p>"""


def test_adresses():
    v.PORTS_SEYDAM.add(8090)
    try:
        assert v.adresse("localhost:5173") == "http://localhost:5173"
        assert v.adresse("exemple.fr/page") == "https://exemple.fr/page"
        assert v.adresse("192.168.1.20:3000") == "http://192.168.1.20:3000"
        for x in ("", "deux mots", "file:///etc/passwd", "javascript:alert(1)", "data:text/html,x", "chrome://settings", "localhost:8090", "http://127.0.0.1:8090/x",
                  "https://[::1]:8090/", "http://0.0.0.0:8090", "192.168.1.146:8090", "http://localhost:99999"):
            with pytest.raises(v.NavError):
                v.adresse(x)
        assert v.adresse("https://exemple.fr:8090/")          # un autre site, sur le même port, reste permis
    finally:
        v.PORTS_SEYDAM.discard(8090)


def test_accords(monkeypatch):
    class Faux:
        url = "http://localhost:5173/"
    f = Faux()
    monkeypatch.setattr(v, "ouvert", lambda uid: f)
    d = lambda pol, permis=False, **a: v.accord(a, pol, "u", permis)  # noqa: E731
    assert not d("ask", action="ouvrir", url="localhost:5173") and not d("ask", action="ouvrir") and not d("ask", action="lire")
    assert d("ask", action="ouvrir", url="exemple.fr") and d("edits", action="ouvrir", url="https://exemple.fr")
    assert d("ask", action="cliquer", element=1) and not d("edits", action="cliquer", element=1) and not d("ask", True, action="cliquer", element=1)
    assert d("ask", action="lancer", commande="npm run dev") and d("ask", True, action="lancer", commande="npm run dev") and not d("all", action="lancer", commande="npm run dev")
    f.url = "https://banque.exemple/compte"                    # ouverte par l'utilisateur : même la lire se demande
    assert d("edits", action="lire") and d("edits", action="capture") and d("edits", action="cliquer", element=1) and not d("all", action="lire")


@pytest.fixture
def site():
    vus = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            vus.append((self.server.server_address[1], self.path, self.headers.get("User-Agent", "")))
            corps = {"/": PAGE.replace("{interdit}", f"http://localhost:{b}/secret").replace("{cadre}", f"http://127.0.0.1:{a}/cadre"),
                     "/cadre": f"<iframe src='http://localhost:{b}/secret'></iframe><iframe src='http://localhost:{a}/deux'></iframe>"}.get(self.path, "<title>Deux</title>page deux")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(corps.encode())

        def log_message(self, *a):
            pass
    s1, s2 = (http.server.ThreadingHTTPServer(("127.0.0.1", 0), H) for _ in range(2))
    a, b = s1.server_address[1], s2.server_address[1]
    for s in (s1, s2):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    yield a, b, vus
    s1.shutdown(); s2.shutdown()


@pytest.mark.skipif(not v.disponible(), reason="aucun navigateur compatible sur cette machine")
def test_vraie_page(site, tmp_path, monkeypatch):
    a, b, vus = site
    monkeypatch.setattr(v.P, "home", tmp_path)
    monkeypatch.setattr(v, "PORTS_SEYDAM", {b})
    monkeypatch.setattr(v, "_NAVS", {})
    f = lambda **k: v.executer("u", k)  # noqa: E731
    recu = []
    try:
        t = f(action="ouvrir", url=f"localhost:{a}")[0]
        assert "Boutique" in t and "Erreurs de la page : aucune" in t and "[3] bouton « Valider »" in t
        n = v.ouvert("u")
        n.regarder("x", recu.append)
        f(action="saisir", element=1, texte="Awa")
        f(action="saisir", element=2, texte="Grand")
        assert "Bonjour Awa Grand" in f(action="cliquer", element=3)[0]
        with pytest.raises(v.NavError, match="Petit, Grand"):
            f(action="saisir", element=2, texte="Moyen")
        assert "panne prévue" in f(action="cliquer", element=4)[0]
        assert f(action="capture")[1]["_image"][:2] == b"\xff\xd8"
        assert any(isinstance(x, bytes) for x in recu) and any(isinstance(x, dict) and x["t"] == "journal" for x in recu)
        f(action="cliquer", element=6)                         # lien vers « Seydam » : bloqué avant de partir
        f(action="ouvrir", url=f"localhost:{a}")
        f(action="cliquer", element=5)                         # fenêtre surgissante : reprise dans la page principale
        fin = time.time() + 5
        while not n.url.endswith("/deux") and time.time() < fin:
            time.sleep(0.1)
        assert n.url.endswith("/deux")
        f(action="ouvrir", url=f"127.0.0.1:{a}/cadre")         # même par un cadre d'une autre origine
        time.sleep(0.5)
        assert any(p == a and c == "/deux" for p, c, _ in vus) and not [x for x in vus if x[0] == b]
        sans = [(c, ua) for _, c, ua in vus if v.MARQUE not in ua]
        assert not sans, sans
    finally:
        v.fermer_tout()
    fin = time.time() + 5
    while n.proc.poll() is None and time.time() < fin:
        time.sleep(0.1)
    assert n.proc.poll() is not None


def test_lancer_ouvre_l_adresse_affichee(tmp_path, monkeypatch):
    from seydam import studio
    ouverts = []
    vrai = v.executer
    monkeypatch.setattr(v, "executer", lambda uid, args, *a, **k: (ouverts.append(args["url"]), ("page", {"url": args["url"], "summary": ""}))[1])
    (tmp_path / "s.py").write_text("import time\nprint('\\x1b[32mprêt\\x1b[0m http://127.0.0.1:5999/app', flush=True)\ntime.sleep(20)\n", encoding="utf-8")
    try:
        t, ev = vrai("u", {"action": "lancer", "commande": "python s.py"}, None, tmp_path, "essai-nav")
        assert ouverts == ["http://localhost:5999/app"] and "prêt" in t and "\x1b" not in t and ev["url"].endswith("/app")
        assert "arrêté" in vrai("u", {"action": "arreter"}, None, tmp_path, "essai-nav")[0]
        t, ev = vrai("u", {"action": "lancer", "commande": "python absent.py"}, None, tmp_path, "essai-nav")
        assert "s'est arrêté" in t
    finally:
        studio.stop("essai-nav")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Dossier Seydam jetable : jamais celui de la personne qui lance les tests."""
    from seydam import config
    for k, v_ in (("home", tmp_path / "h"), ("state", tmp_path / "h" / "state.json"), ("logs", tmp_path / "h" / "logs"), ("library", tmp_path / "h" / "library")):
        monkeypatch.setattr(config.P, k, v_)
    (tmp_path / "h").mkdir()


def test_garde(home):
    from fastapi.testclient import TestClient

    from seydam import auth_web, server
    with TestClient(server.app, base_url="http://localhost") as c:
        assert c.get("/login", headers={"User-Agent": f"X {v.MARQUE}"}).status_code == 403
        assert c.get("/login").status_code == 200
    assert auth_web.rule_for("/api/navigateur/ws", "GET") == ("atelier.use", "studio.use")


def test_page_de_connexion_complete_sans_etre_connecte():
    """Tout ce que la page de connexion charge doit être servi avant la connexion."""
    import re
    from pathlib import Path

    from seydam import auth_web
    html = (Path(auth_web.__file__).parent / "ui" / "login.html").read_text(encoding="utf-8")
    fichiers = re.findall(r'(?:src|href)="(/ui/[^"?]+)', html)
    assert "/ui/reseau.js" in fichiers and not [f for f in fichiers if f not in auth_web.PUBLIC_UI and not f.startswith(auth_web.PUBLIC_PREFIX)]
