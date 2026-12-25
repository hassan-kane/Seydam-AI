"""Téléphone Android en option : accord sur la licence, isolement, gestes, applications. Rien n'est téléchargé ni lancé."""
import hashlib
import io
import re
import socket
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from test_cours import lieu  # noqa: E402,F401  (dossier de Seydam jetable)

from seydam import android, errors, fonctions, navigateur  # noqa: E402

ORIGINE = {"Origin": "http://localhost"}


@pytest.fixture
def page(lieu):  # noqa: F811
    from seydam import server
    yield TestClient(server.app, client=("127.0.0.1", 5555), base_url="http://localhost", headers=ORIGINE)
    android._TEL = None
    android._vus.clear()


class Faux(android.Telephone):
    """Téléphone prêt dont on note les commandes."""

    def __init__(self, uid, sorties=None):
        super().__init__(uid)
        self.etat, self.faits, self.sorties = "pret", [], sorties or {}

    def vivant(self):
        return True

    def _rpc(self, nom, message):
        self.pret()
        self.faits.append((nom, message))
        return b""

    def _adb(self, *a, delai=30):
        self.faits.append(a)
        for debut, r in self.sorties.items():
            if " ".join(a).startswith(debut):
                if isinstance(r, Exception):
                    raise r
                return r
        return ""

    def fermer(self, etat="arret"):
        self.etat = etat


def moi(c):
    from seydam import auth_web
    return auth_web.current()["id"] if auth_web.current() else c.get("/api/status").json()["user"]["id"]


def test_desactive_tant_quon_ne_la_pas_choisi(page):
    assert page.get("/api/status").json()["fonctions"]["android"] is False and page.get("/api/android").status_code == 403
    assert fonctions.modifier({"cours": False})["android"] is False          # changer une autre fonction ne l'allume pas
    assert page.put("/api/fonctions", json={"android": True}).json()["fonctions"]["android"] is True
    e = page.get("/api/android").json()
    assert e["installe"] is False and e["licence"]["url"].startswith("https://developer.android.com/")


def test_licence_acceptee_par_la_personne(page, monkeypatch):
    fonctions.modifier({"android": True})
    monkeypatch.setattr(android, "impossible", lambda: None)
    faits = []
    monkeypatch.setattr(android, "installer", lambda qui, progress=None: faits.append(qui))
    for b in ({}, {"licence": True}, {"licence": "2001-01-01"}):
        r = page.post("/api/android/installer", json=b)
        assert r.status_code == 400 and r.json()["code"] == "android.licence"
    assert not faits and page.post("/api/android/installer", json={"licence": android.LICENCE["date"]}).status_code == 200
    time.sleep(0.2)
    assert len(faits) == 1


def _zip(noms):
    o = io.BytesIO()
    with zipfile.ZipFile(o, "w") as z:
        for n, c in noms.items():
            z.writestr(n, c)
    return o.getvalue()


def test_installation_verifiee_puis_retiree(lieu, monkeypatch):  # noqa: F811
    bon = _zip({"emulator/lisez-moi": "x", "../dehors.txt": "non"})
    monkeypatch.setattr(android, "impossible", lambda: None)
    monkeypatch.setattr(android, "PLACE", 0)
    monkeypatch.setattr(android.P, "downloads", android.P.home / "downloads", raising=False)

    def recu(url, dest, label=None, on_progress=None):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(bon)
        return dest
    monkeypatch.setattr(android, "download", recu)
    empreinte = hashlib.sha1(bon).hexdigest()
    monkeypatch.setitem(android.COMPOSANTS, android._cle(), (("", "https://exemple.fr/a.zip", "0" * 40, 1),))
    with pytest.raises(android.AndroidError, match="abîmé"):
        android.installer("moi")
    assert not android.installe() and not (android.P.downloads / "a.zip").exists()
    monkeypatch.setitem(android.COMPOSANTS, android._cle(), (("", "https://exemple.fr/a.zip", empreinte, 1),))
    android.installer("moi")
    assert android.installe() and (android.dossier() / "emulator" / "lisez-moi").exists()
    assert not (android.dossier().parent / "dehors.txt").exists()
    monkeypatch.setitem(android.COMPOSANTS, android._cle(), (("", "https://exemple.fr/b.zip", empreinte, 1),))
    assert not android.installe()                                            # version suivante : à réinstaller
    android.retirer()
    assert not android.dossier().exists()


def test_composants_fixes_et_verifies():
    for liste in android.COMPOSANTS.values():
        assert len(liste) == 3
        for _, url, empreinte, octets in liste:
            assert url.startswith("https://dl.google.com/android/repository/") and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", empreinte) and octets > 1e6


# ── isolement ─────────────────────────────────────────────────────────────────
def test_programme_dune_connexion_retrouve():
    with socket.create_server(("127.0.0.1", 0)) as s:
        with socket.create_connection(s.getsockname()) as c:
            autre, _ = s.accept()
            with autre:
                chemin = android._programme(*c.getsockname())
                assert chemin and "python" in Path(chemin).name.lower()
        libre = c
    with socket.socket() as x:
        x.bind(("127.0.0.1", 0))
        port = x.getsockname()[1]
    assert android._programme("127.0.0.1", port) is None and libre


def test_applications_du_telephone_refusees(page, monkeypatch):
    fonctions.modifier({"android": True})
    vu = []
    monkeypatch.setattr(android, "_programme", lambda ip, port: vu.append(port) or str(android.dossier().resolve() / "emulator" / "qemu"))
    assert page.get("/api/status").status_code == 200 and not vu            # téléphone éteint : rien n'est cherché
    android._TEL = Faux("x")
    r = page.get("/api/status")
    assert r.status_code == 403 and r.json()["code"] == "android.acces"
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect), page.websocket_connect("ws://localhost/api/android/ws"):
        pass
    for chemin, attendu in ((r"C:\Program Files\Navigateur\navigateur.exe", 200), ("", 200), (None, 403)):   # inconnu : dans le doute, non
        android._vus.clear()
        monkeypatch.setattr(android, "_programme", lambda ip, port, c=chemin: c)
        assert page.get("/api/status").status_code == attendu, chemin


def test_sans_isolement_pas_de_telephone():
    with pytest.raises(android.AndroidError, match="isolé"):
        Faux("x")._isoler()
    t = Faux("x", {"shell su 0 iptables -S": "-A OUTPUT -d 10.0.2.2/32 -j REJECT"})
    t._isoler()
    assert sum("REJECT" in " ".join(f) for f in t.faits) == 2


def test_environnement_a_part(lieu, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ANDROID_SDK_HOME", "ailleurs")
    e = android.Telephone("x")._env()
    assert "ANDROID_SDK_HOME" not in e
    for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "TEMP", "ANDROID_USER_HOME", "ANDROID_AVD_HOME", "ANDROID_SDK_ROOT"):
        assert Path(e[k]).is_relative_to(android.dossier()), k


def test_remis_a_zero_quand_il_change_de_mains(lieu):  # noqa: F811
    assert [android.Telephone(u)._appareil() for u in ("a", "a", "b")] == [True, False, True]


def test_un_seul_a_la_fois(page, monkeypatch):
    fonctions.modifier({"android": True})
    monkeypatch.setattr(android, "impossible", lambda: None)
    monkeypatch.setattr(android, "installe", lambda: True)
    monkeypatch.setattr(android, "appel_du_telephone", lambda *a: False)
    android._TEL = Faux("quelqu'un d'autre")
    assert page.get("/api/android").json()["occupe"] is True
    assert page.post("/api/android/demarrer").json()["code"] == "android.occupe"
    assert page.post("/api/android/application", json={"geste": "ouvrir", "paquet": "a.b"}).json()["code"] == "android.eteint"
    page.post("/api/android/arreter")
    assert android._TEL.etat == "pret"                                      # celui de l'autre n'est pas touché


def test_demarrage_rate_dit_pourquoi(lieu, monkeypatch):  # noqa: F811
    monkeypatch.setattr(android, "impossible", lambda: None)
    monkeypatch.setattr(android, "installe", lambda: True)
    monkeypatch.setattr(android, "spawn", lambda args, **k: subprocess.Popen([sys.executable, "-c", "pass"]))
    monkeypatch.setattr(android.Telephone, "_adb", lambda *a, **k: "")
    recu = []
    t = android.demarrer("x")
    t.vues["v"] = (recu.append, 900)
    for _ in range(100):
        if t.etat != "demarrage":
            break
        time.sleep(0.05)
    assert t.etat == "erreur" and "pendant son démarrage" in t.erreur
    android.arreter()


# ── gestes, texte, applications ───────────────────────────────────────────────
def test_messages_relus():
    b = android._ch(1, 300) + android._ch(2, "été") + android._ch(3, android._ch(1, 0)) + b"\x25\0\0\0\0"
    assert android._lire(b) == {1: 300, 2: "été".encode(), 3: b"\x08\0"}


def test_gestes_debout_et_couche():
    def point(t):
        return android._lire(android._lire(t.faits[-1][1])[1])
    t = Faux("x")
    t.toucher(0, 1, True)
    assert (point(t)[1], point(t)[2], point(t)[4]) == (0, android.HAUTEUR - 1, 60)
    t.toucher(9, -3, False)
    assert (point(t)[1], point(t)[2], point(t)[4]) == (android.LARGEUR - 1, 0, 0)
    t.paysage = True
    t.toucher(0, 0, True)                                                    # coin en haut à gauche de l'écran couché
    assert (point(t)[1], point(t)[2]) == (android.LARGEUR - 1, 0)
    with pytest.raises(android.AndroidError):
        t.touche("Power")


def test_texte_accentue_par_le_presse_papiers():
    t = Faux("x")
    t.ecrire("abc")
    t.ecrire("été ɲɛ")
    assert [f[0] for f in t.faits] == ["sendKey", "setClipboard", "shell"] and "ɲɛ".encode() in t.faits[1][1]


def test_page_du_projet_mais_pas_seydam(monkeypatch):
    monkeypatch.setattr(navigateur, "PORTS_SEYDAM", {8090})
    t = Faux("x")
    t.page("localhost:5173/a'b;reboot")
    assert ("reverse", "tcp:5173", "tcp:5173") in t.faits and "a%27b" in t.faits[-1][1] and t.faits[-1][1].count("'") == 2
    t.faits.clear()
    for u in ("http://localhost:8090", "https://127.0.0.1:8090/x", "file:///etc/hosts", "intent://x"):
        with pytest.raises(android.AndroidError):
            t.page(u)
    t.page("https://exemple.fr")
    assert not any(f[0] == "reverse" for f in t.faits)


def test_poser_une_application(tmp_path):
    apk = tmp_path / "a.apk"
    apk.write_bytes(b"MZ..")
    t = Faux("x", {"shell pm list": "package:fr.exemple.jeu\npackage:fr.exemple.vieux",
                   "shell dumpsys": "Package [fr.exemple.vieux] (1):\n lastUpdateTime=2026-01-01 10:00:00\nPackage [fr.exemple.jeu] (2):\n lastUpdateTime=2026-02-01 10:00:00"
                                    "\nPackage [com.android.x] (3):\n lastUpdateTime=2027-02-01 10:00:00"})
    with pytest.raises(android.AndroidError, match="pas une application"):
        t.poser(apk)
    apk.write_bytes(_zip({"AndroidManifest.xml": "x"}))
    assert t.poser(apk) == "fr.exemple.jeu" and "monkey -p fr.exemple.jeu" in t.faits[-1][1]
    for code, dit in (("INSTALL_FAILED_NO_MATCHING_ABIS", "processeur"), ("INSTALL_FAILED_BIZARRE", "INSTALL_FAILED_BIZARRE")):
        t.sorties["install"] = android.AndroidError(f"adb: failed to install a.apk: Failure [{code}: détails]")
        with pytest.raises(android.AndroidError, match=dit):
            t.poser(apk)
    with pytest.raises(android.AndroidError):
        t.ouvrir("a.b; reboot")
    with pytest.raises(android.AndroidError):
        t.enlever("com.android.settings")


def test_applications_construites_par_le_projet(tmp_path):
    for i, d in enumerate(("app/build/outputs/apk/debug", "app/build/intermediates/apk", "node_modules/x")):
        (tmp_path / d).mkdir(parents=True)
        (tmp_path / d / f"a{i}.apk").write_bytes(b"x")
    assert [a["fichier"] for a in android.apks(tmp_path)] == ["app/build/outputs/apk/debug/a0.apk"]


def test_liaison_en_direct(page, monkeypatch):
    fonctions.modifier({"android": True})
    monkeypatch.setattr(android, "appel_du_telephone", lambda *a: False)
    t = android._TEL = Faux(moi(page))
    t.image = b"\xff\xd8image"
    with page.websocket_connect("ws://localhost/api/android/ws", headers=ORIGINE) as ws:
        ws.send_json({"h": 700})
        assert ws.receive_json()["etat"] == "pret" and ws.receive_bytes() == t.image
        assert t._hauteur() == 700
        ws.send_json({"t": "touche", "k": "Power"})
        assert ws.receive_json()["t"] == "erreur"
        ws.send_json({"t": "n'importe quoi"})
        ws.send_json({"t": "doigt", "x": 0.5, "y": 0.5, "bas": True})
        t._sh = lambda *a, **k: ""
        ws.send_json({"t": "tourner", "v": True})
        while not (m := ws.receive_json()).get("paysage"):
            pass
        assert "sendTouch" in [f[0] for f in t.faits] and m["etat"] == "pret"
    for _ in range(40):
        if not t.vues:
            break
        time.sleep(0.05)
    assert not t.vues                                                        # plus personne ne regarde : l'image s'arrête


def test_sendort_quand_personne_ne_regarde(monkeypatch):
    t = Faux("x")
    monkeypatch.setattr(android, "REPOS_S", 0)
    t._fin.wait = lambda s: False
    t.vu = 0
    f = threading.Thread(target=t._surveiller, daemon=True)
    f.start()
    f.join(3)
    assert t.etat == "arret"


def test_chaque_message_est_traduisible():
    src = Path(android.__file__).read_text(encoding="utf-8")
    dits = re.findall(r'AndroidError\("([^"]+)"\)', src) + re.findall(r'return "((?:Le|Windows|Ce) [^"]+)"', src) + list(android.REFUS.values())
    assert len(dits) > 20
    assert not [d for d in dits if not errors.classify(d)[0] and d != "Touche inconnue."]
