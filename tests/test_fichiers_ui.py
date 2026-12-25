"""Fichiers de l'interface : compression, copie du navigateur, mise à jour vue tout de suite."""
import os

from fastapi.testclient import TestClient

from seydam import fichiers_ui, server


def client():
    return TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 5555))


def test_compresse_puis_inchange():
    c = client()
    r = c.get("/ui/app.js")
    assert r.headers["content-encoding"] == "gzip" and r.headers["cache-control"] == "no-cache"
    assert r.content == (server.UI / "app.js").read_bytes() and "javascript" in r.headers["content-type"]
    assert int(r.headers["content-length"]) < len(r.content) / 2
    r2 = c.get("/ui/app.js", headers={"If-None-Match": r.headers["etag"]})
    assert r2.status_code == 304 and not r2.content
    assert "content-encoding" not in c.get("/ui/app.js", headers={"Accept-Encoding": "identity"}).headers


def test_types_et_page():
    c = client()
    assert c.get("/ui/style.css").headers["content-type"].startswith("text/css")
    assert c.get("/ui/locales/fr.json").json()
    r = c.get("/")
    assert r.headers["cache-control"] == "no-store" and "content-security-policy" in r.headers
    assert c.get("/ui/..%2Fserver.py").status_code == 404 and c.get("/ui/rien.js").status_code == 404


def test_mise_a_jour_vue(tmp_path):
    f = tmp_path / "a.js"
    f.write_text("a" * 2000)
    a = fichiers_ui._charger(f)[2]
    f.write_text("b" * 2000)
    os.utime(f, ns=(1, 1))
    assert fichiers_ui._charger(f)[2] != a
