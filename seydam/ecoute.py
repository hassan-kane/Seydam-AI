"""Port d'écoute de Seydam.

- `occupant` : avant de démarrer, qui répond déjà sur ce port ? (Windows laisse deux programmes ouvrir le même port : le second
  Seydam démarrait quand même et l'un des deux devenait injoignable.)
- `serveur_mixte` : en HTTPS, une adresse tapée sans « https:// » arrive en HTTP simple sur le même port. Au lieu d'une page vide,
  elle est renvoyée vers l'adresse HTTPS. Rien d'autre n'est jamais servi en clair."""
from __future__ import annotations

import asyncio
import re
import socket
import threading

ATTENTE_S = 10          # premier octet, puis lecture de la demande en clair
MAX_ATTENTE = 200       # connexions encore muettes en même temps (au-delà : refusées)


def occupant(port: int) -> str | None:
    """« seydam http » / « seydam https » s'il tourne déjà sur cette machine, « autre » si un autre programme tient le port, sinon None."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.3).close()  # port libre : Windows insiste jusqu'au bout du délai
    except OSError:
        return None
    import httpx
    for schema in ("https", "http"):
        try:
            # certificat auto-signé de cette machine : on demande seulement « qui es-tu ? », rien n'est envoyé
            r = httpx.get(f"{schema}://127.0.0.1:{port}/login", timeout=4, verify=False, follow_redirects=False, trust_env=False)
        except httpx.HTTPError:
            continue
        if r.status_code == 200 and "Seydam" in r.text:
            return f"seydam {schema}"
    return "autre"


def _rediriger(c: socket.socket, port: int) -> None:
    brut = b""
    while b"\r\n\r\n" not in brut and len(brut) < 16384:
        x = c.recv(4096)
        if not x:
            break
        brut += x
    tete = brut.decode("latin-1")
    ligne = re.match(r"^[A-Z]+ (/[^\s]*) HTTP/1", tete)
    hote = re.search(r"^host:[ \t]*(\[[0-9a-f:.]+\]|[a-z0-9.-]+)(?::\d+)?[ \t]*\r?$", tete, re.I | re.M)
    if not ligne or not hote:
        c.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    else:
        vers = f"https://{hote[1]}:{port}{ligne[1]}"
        c.sendall(f"HTTP/1.1 307 Temporary Redirect\r\nLocation: {vers}\r\nContent-Length: 0\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n".encode("latin-1"))
    c.shutdown(socket.SHUT_WR)


class serveur_mixte:
    """Même usage qu'un asyncio.Server (sockets, close, wait_closed)."""

    def __init__(self, fabrique, ssl, prise: socket.socket):
        self.fabrique, self.ssl, self.prise, self.sockets = fabrique, ssl, prise, [prise]
        self.port = prise.getsockname()[1]
        self.boucle = asyncio.get_running_loop()
        self.taches: set = set()
        self.places = threading.BoundedSemaphore(MAX_ATTENTE)
        self.ouvert = True
        threading.Thread(target=self._accepter, daemon=True, name="ecoute").start()

    def _accepter(self) -> None:
        while self.ouvert:
            try:
                c, _ = self.prise.accept()
            except OSError:
                if self.ouvert:
                    continue
                return
            if not self.places.acquire(blocking=False):
                c.close()
                continue
            threading.Thread(target=self._trier, args=(c,), daemon=True).start()

    def _trier(self, c: socket.socket) -> None:
        try:
            c.settimeout(ATTENTE_S)
            octet = c.recv(1, socket.MSG_PEEK)
            if octet == b"\x16":            # début d'une connexion chiffrée
                c.setblocking(False)
                self.boucle.call_soon_threadsafe(self._confier, c)
                return
            if octet:
                _rediriger(c, self.port)
        except (OSError, RuntimeError):     # client parti, ou Seydam s'arrête
            pass
        finally:
            self.places.release()
            if c.gettimeout() != 0.0:
                c.close()

    def _confier(self, c: socket.socket) -> None:
        async def brancher():
            try:
                await self.boucle.connect_accepted_socket(self.fabrique, c, ssl=self.ssl)
            except (OSError, asyncio.TimeoutError):     # certificat refusé par le navigateur, connexion abandonnée…
                c.close()
        t = self.boucle.create_task(brancher())
        self.taches.add(t)
        t.add_done_callback(self.taches.discard)

    def close(self) -> None:
        self.ouvert = False
        try:
            self.prise.close()
        except OSError:
            pass

    async def wait_closed(self) -> None:
        return None


def prise_exclusive(hote: str, port: int, file: int) -> socket.socket:
    famille = socket.AF_INET6 if ":" in hote else socket.AF_INET
    s = socket.socket(famille, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((hote, port))
        s.listen(file)
    except OSError:
        s.close()
        raise
    return s
