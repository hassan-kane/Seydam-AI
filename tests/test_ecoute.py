"""Lancement : adresse tapée sans https, port déjà pris, Seydam déjà ouvert, double-clic."""
import socket
import ssl
import threading
import time

import httpx
import pytest
import uvicorn

from seydam import ecoute


async def appli(scope, receive, send):
    if scope["type"] != "http":
        return
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/html")]})
    await send({"type": "http.response.body", "body": f"Seydam {scope['scheme']} {scope['client'][0]} {scope['path']}".encode()})


@pytest.fixture
def https(tmp_path, monkeypatch):
    from seydam import auth_web, server
    monkeypatch.setattr(auth_web.P, "home", tmp_path)
    cert, cle = auth_web.ensure_cert()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    srv = server._Serveur(uvicorn.Config(appli, host="127.0.0.1", port=port, ssl_certfile=str(cert), ssl_keyfile=str(cle), log_level="critical", lifespan="off"))
    monkeypatch.setattr(srv, "install_signal_handlers", lambda: None, raising=False)
    t = threading.Thread(target=srv.run, daemon=True); t.start()
    fin = time.time() + 15
    while not srv.started and time.time() < fin:
        time.sleep(0.05)
    yield port
    srv.should_exit = True
    t.join(10)
    assert not t.is_alive()


def test_http_renvoye_vers_https(https):
    r = httpx.get(f"https://127.0.0.1:{https}/login", verify=False)
    assert r.status_code == 200 and r.text == "Seydam https 127.0.0.1 /login"
    r = httpx.get(f"http://127.0.0.1:{https}/api/status?a=1", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == f"https://127.0.0.1:{https}/api/status?a=1" and not r.content
    assert httpx.get(f"http://localhost:{https}/x", follow_redirects=True, verify=False).text == "Seydam https 127.0.0.1 /x"


def test_demandes_bizarres_sans_effet_sur_les_autres(https):
    muet = socket.create_connection(("127.0.0.1", https))                       # ne dit rien : ne bloque personne
    for brut in (b"GET /x HTTP/1.1\r\n\r\n", b"GET /x HTTP/1.1\r\nHost: a b\r\n\r\n", b"GET http://ailleurs/ HTTP/1.1\r\nHost: a\r\n\r\n"):
        with socket.create_connection(("127.0.0.1", https)) as s:
            s.sendall(brut); s.settimeout(5)
            assert s.recv(200).startswith(b"HTTP/1.1 400")
    ctx = ssl.create_default_context()                                          # certificat refusé par le client
    with pytest.raises(ssl.SSLError), socket.create_connection(("127.0.0.1", https)) as s:
        ctx.wrap_socket(s, server_hostname="localhost")
    with httpx.Client(verify=False) as c:
        assert all(c.get(f"https://127.0.0.1:{https}/{i}").status_code == 200 for i in range(20))
    muet.close()


def test_qui_tient_le_port(https):
    assert ecoute.occupant(https) == "seydam https"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); libre = s.getsockname()[1]
        s.listen(1)
        threading.Thread(target=lambda: [s.accept()[0].close() for _ in range(3)], daemon=True).start()
        assert ecoute.occupant(libre) == "autre"
    assert ecoute.occupant(libre) is None


def test_second_lancement_ouvre_la_page_existante(monkeypatch, capsys):
    import webbrowser

    from seydam import server
    vus = []
    monkeypatch.setattr(webbrowser, "open", vus.append)
    monkeypatch.setattr(server.config, "load", lambda: {"engine": {"x": 1}, "models": [{"id": "m"}], "server": {"port": 8099}, "providers": {}})
    monkeypatch.setattr(server, "listen_plan", lambda *a: {"host": "127.0.0.1", "tls": False, "proxy": False})
    monkeypatch.setattr(server.ecoute, "occupant", lambda p: "seydam https")
    server.serve()
    assert vus == ["https://localhost:8099"] and "tourne déjà" in capsys.readouterr().out
    monkeypatch.setattr(server.ecoute, "occupant", lambda p: "autre")
    with pytest.raises(RuntimeError, match="8100"):
        server.serve()


def test_double_clic_lance_seydam(monkeypatch):
    from seydam import __main__ as m
    from seydam import server
    vus = []
    monkeypatch.setattr(server, "serve", lambda **k: vus.append(k))
    monkeypatch.setattr(m.config, "load", lambda: {"models": [{"id": "m"}]})
    m.main([])
    assert vus and vus[0]["open_browser"] is True


@pytest.mark.parametrize("nom", ["sat12-bq147-0f2b1c9e-5a7d-4f7e-9c11-2f0a8b6d3e55.local.reseau-interne.example", "PC-de-Zoé-à-la-maison"])
def test_certificat_quel_que_soit_le_nom_de_la_machine(tmp_path, monkeypatch, nom):
    """Nom très long (Mac) ou accentué : le certificat se crée, sinon Seydam ne démarre pas en https."""
    from cryptography import x509

    from seydam import auth_web, config
    monkeypatch.setattr(config.P, "home", tmp_path)
    monkeypatch.setattr(auth_web.socket, "gethostname", lambda: nom)
    cert, _cle = auth_web.ensure_cert()
    assert str(tmp_path) in cert
    c = x509.load_pem_x509_certificate(open(cert, "rb").read())
    noms = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    assert "localhost" in noms and (nom in noms) == nom.isascii()
