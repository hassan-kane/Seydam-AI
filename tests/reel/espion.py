"""Quelqu'un entre deux machines : il présente son propre certificat et fait suivre tout le reste (voir machines_reel.py)."""
import socket
import ssl
import sys
import threading

from seydam import auth_web

cert, cle = auth_web.ensure_cert()
ici = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ici.load_cert_chain(cert, cle)
la = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
la.check_hostname, la.verify_mode = False, ssl.CERT_NONE


def passer(a, b) -> None:
    try:
        while m := a.recv(65536):
            if b"/pret/lier" in m:
                print("INTERCEPTE", flush=True)
            b.sendall(m)
    except OSError:
        pass
    finally:
        a.close()
        b.close()


ecoute = socket.create_server(("0.0.0.0", 8090))
print("PRET", flush=True)
while True:
    s, _ = ecoute.accept()
    try:
        a, b = ici.wrap_socket(s, server_side=True), la.wrap_socket(socket.create_connection((sys.argv[1], 8090)))
    except OSError:
        continue
    for x, y in ((a, b), (b, a)):
        threading.Thread(target=passer, args=(x, y), daemon=True).start()
