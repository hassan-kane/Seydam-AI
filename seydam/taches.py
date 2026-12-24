"""Tâches de génération en arrière-plan : une réponse tourne dans le serveur, détachée du navigateur.

- Chaque réponse (discussion, Atelier, Studio, recherche approfondie) est une tâche : ses événements sont gardés dans un
  tampon et la conversation est enregistrée au fil de l'eau. Fermer l'onglet ou changer de conversation ne l'arrête pas.
- Le navigateur s'abonne en flux (SSE) et peut se rattacher à tout moment, depuis le début du tampon ou depuis un index.
- Seul un arrêt explicite (bouton Stop → POST /api/tasks/{id}/stop) annule la tâche.
- Le moteur local a N emplacements (--parallel N, décidé par l'optimiseur) : au-delà, les tâches attendent leur tour
  dans une file (état « en attente » visible). Les modèles distants n'y passent pas.
- Le mode vocal n'est pas une tâche : il reste lié à sa connexion, pour rester le plus réactif possible.
"""
from __future__ import annotations

import asyncio
import contextlib
import threading
import time
import uuid
from typing import AsyncIterator, Callable

MAX_PAR_COMPTE = 3      # tâches simultanées (en cours + en attente) par compte
GARDE_S = 600           # une tâche finie reste consultable 10 min (rattachement, notification)
ACTIVES = ("waiting", "running")
ECOUTEURS: list = []    # prévenus quand une tâche démarre, attend, demande un accord ou finit : f(tache), voir direct.py


class Refus(Exception):
    """Tâche refusée : `code` est le statut HTTP à renvoyer (409 conversation occupée, 429 trop de tâches)."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


class Tache:
    def __init__(self, cid: str, uid: str, kind: str = "chat", title: str = ""):
        self.id = uuid.uuid4().hex[:12]
        self.cid, self.uid, self.kind, self.title = cid, uid, kind, title
        self.status = "running"          # running → waiting (file d'attente) → running → done | error | stopped | interrupted
        self.position = 0                # rang dans la file d'attente du moteur local (0 : pas en attente)
        self.events: list[dict] = []     # tampon complet : un client qui revient rejoue tout depuis le début
        self.created, self.finished = time.time(), None
        self.task: asyncio.Task | None = None
        self.depart: int | None = None   # nombre de messages de la conversation au départ : le rejeu recommence là
        self.stopping = False            # arrêt demandé par l'utilisateur
        self.shutdown = False            # arrêt du serveur : la réponse partielle est marquée interrompue
        self.approvals: set[str] = set()  # demandes d'accord sans réponse (Atelier guidé, outils connectés)
        self._signal = asyncio.Event()

    @property
    def active(self) -> bool:
        return self.status in ACTIVES

    def push(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "approval":
            self.approvals.add(ev.get("id"))
        elif t == "approval_done":
            self.approvals.discard(ev.get("id"))
        self.events.append(ev)
        self._wake()
        if t in ("queued", "started", "approval", "approval_done", "end"):
            self.annoncer()

    def annoncer(self) -> None:
        for f in ECOUTEURS:
            f(self)

    def _wake(self) -> None:
        s, self._signal = self._signal, asyncio.Event()
        s.set()

    async def follow(self, start: int = 0) -> AsyncIterator[tuple[int, dict]]:
        """Événements depuis l'index `start`, puis au fil de l'eau jusqu'à la fin de la tâche. Quitter ce flux
        (déconnexion du navigateur) ne touche pas à la tâche."""
        i = max(0, int(start))
        while True:
            sig = self._signal  # pris avant de vider le tampon : aucun événement ne peut être manqué
            while i < len(self.events):
                yield i, self.events[i]
                i += 1
            if not self.active:
                return
            await sig.wait()

    def public(self) -> dict:
        return {"id": self.id, "conversationId": self.cid, "status": self.status, "position": self.position, "kind": self.kind,
                "title": self.title, "created": self.created, "finished": self.finished, "events": len(self.events),
                "approval": bool(self.approvals), "depart": self.depart}


class Moteur:
    """File d'attente du moteur local : `capacite()` emplacements en parallèle. Un changement de modèle demande le moteur
    entier (exclusif) : il attend que plus personne ne l'utilise. Ordre d'arrivée respecté."""

    def __init__(self, capacite: Callable[[], int] = lambda: 1):
        self.capacite = capacite
        self.used = 0
        self.excl = False
        self.file: list[Tache] = []
        self.verrou = threading.Lock()  # vérifier puis prendre, d'un seul geste

    def occupe(self) -> bool:
        return self.used > 0 or self.excl or bool(self.file)

    def _cap(self) -> int:
        try:
            return max(1, int(self.capacite() or 1))
        except Exception:  # noqa: BLE001 - capacité illisible : un seul emplacement
            return 1

    def _peut(self, t: Tache, exclusive: bool) -> bool:
        if not self.file or self.file[0] is not t or self.excl:
            return False
        return self.used == 0 if exclusive else self.used < self._cap()

    def _wake(self) -> None:
        pass  # les attentes revérifient seules (voir prendre) : aucun objet lié à une boucle d'événements

    def _positions(self) -> None:
        for i, t in enumerate(self.file):
            if t.position != i + 1:
                t.position = i + 1
                t.push({"type": "queued", "position": i + 1})

    async def prendre(self, t: Tache, exclusive: bool = False) -> None:
        self.file.append(t)
        try:
            if not self._peut(t, exclusive):
                t.status = "waiting"
                self._positions()
            while not self._saisir(t, exclusive):  # revérifié souvent : la capacité peut aussi changer (modèle rechargé)
                await asyncio.sleep(0.1)
        except BaseException:  # arrêt pendant l'attente : on libère sa place dans la file
            if t in self.file:
                self.file.remove(t)
            t.position = 0
            self._positions(); self._wake()
            raise
        if t.status == "waiting":
            t.status, t.position = "running", 0
            t.push({"type": "started"})
        self._positions(); self._wake()

    def _saisir(self, t: Tache, exclusive: bool) -> bool:
        with self.verrou:
            if not self._peut(t, exclusive):
                return False
            self.file.remove(t)
            if exclusive:
                self.excl = True
            else:
                self.used += 1
            return True

    def reserver(self) -> bool:
        """Moteur entier, tout de suite, s'il ne sert à personne (préchargement, réglages). Sinon False : on ne coupe
        jamais une réponse. À rendre avec rendre(True)."""
        with self.verrou:
            if self.occupe():
                return False
            self.excl = True
            return True

    def reserver_ou_attendre(self, timeout: float = 900) -> bool:
        """Comme reserver(), en attendant la fin des réponses en cours. Pour un fil de travail, jamais la boucle du serveur."""
        fin = time.time() + timeout
        while not self.reserver():
            if time.time() > fin:
                return False
            time.sleep(0.2)
        return True

    def preter(self, places: int) -> bool:
        """Une place pour une machine reliée, tout de suite et seulement si personne n'attend ici. À rendre avec rendre()."""
        with self.verrou:
            if self.excl or self.file or self.used >= places:
                return False
            self.used += 1
            return True

    @contextlib.contextmanager
    def compter(self):
        """Une réponse sans tâche (planifiée, ou repli en cours de route) : le moteur n'est pas rechargé pendant ce temps."""
        with self.verrou:
            self.used += 1
        try:
            yield
        finally:
            self.rendre()

    def degrader(self) -> None:
        """Fin du changement de modèle : l'emplacement exclusif devient un emplacement ordinaire."""
        with self.verrou:
            self.excl = False
            self.used += 1
        self._wake()

    def rendre(self, exclusive: bool = False) -> None:
        if exclusive:
            self.excl = False
        else:
            with self.verrou:
                self.used = max(0, self.used - 1)
        self._wake()


class Taches:
    def __init__(self):
        self.all: dict[str, Tache] = {}
        self.moteur = Moteur()

    def _purge(self) -> None:
        now = time.time()
        for k in [k for k, t in self.all.items() if not t.active and t.finished and now - t.finished > GARDE_S]:
            self.all.pop(k, None)

    def get(self, tid: str) -> Tache | None:
        return self.all.get(tid)

    def of_conv(self, cid: str, active_only: bool = True) -> Tache | None:
        """Tâche en cours de la conversation (sinon, si demandé, la plus récente encore gardée)."""
        ts = sorted((t for t in self.all.values() if t.cid == cid), key=lambda t: -t.created)
        return next((t for t in ts if t.active), None if active_only else (ts[0] if ts else None))

    def actives(self, uid: str | None = None) -> list[Tache]:
        return [t for t in self.all.values() if t.active and (uid is None or t.uid == uid)]

    def listing(self) -> list[Tache]:
        self._purge()
        return sorted(self.all.values(), key=lambda t: -t.created)

    def check(self, cid: str | None, uid: str) -> None:
        """Lève Refus si la conversation a déjà une réponse en cours, ou si le compte a atteint sa limite."""
        if cid and self.of_conv(cid):
            raise Refus(409, "Une réponse est déjà en cours dans cette conversation.")
        if len(self.actives(uid)) >= MAX_PAR_COMPTE:
            raise Refus(429, f"Trop de réponses en cours ({MAX_PAR_COMPTE} au plus) : attends qu'une se termine ou arrête-en une.")

    def lancer(self, cid: str, uid: str, kind: str, title: str, factory: Callable[[Tache], AsyncIterator[dict]]) -> Tache:
        """Démarre la tâche : `factory(t)` produit les événements, gardés dans le tampon de la tâche."""
        self._purge()
        self.check(cid, uid)
        t = Tache(cid, uid, kind, title)
        self.all[t.id] = t
        t.task = asyncio.create_task(self._run(t, factory))
        t.annoncer()
        return t

    async def _run(self, t: Tache, factory) -> None:
        gen = factory(t)
        try:
            async for ev in gen:
                t.push(ev)
            t.status = "error" if any(e.get("type") == "error" for e in t.events[-3:]) else "done"
        except asyncio.CancelledError:
            t.status = "interrupted" if t.shutdown else "stopped"
        except Exception as e:  # noqa: BLE001 - une tâche ne doit jamais tomber sans le dire
            t.push({"type": "error", "error": str(e)})
            t.status = "error"
        finally:
            try:
                await gen.aclose()
            except BaseException:  # noqa: BLE001 - générateur déjà fermé par l'annulation
                pass
            if t in self.moteur.file:
                self.moteur.file.remove(t)
            t.position, t.finished = 0, time.time()
            t.approvals.clear()
            t.push({"type": "end", "status": t.status})

    def arreter(self, t: Tache) -> bool:
        if not t.active or not t.task:
            return False
        t.stopping = True
        t.task.cancel()
        return True

    async def fermer(self, timeout: float = 5.0) -> None:
        """Arrêt du serveur : chaque tâche enregistre sa réponse partielle, marquée interrompue."""
        tasks = []
        for t in self.actives():
            t.shutdown = True
            if t.task and not t.task.done():
                t.task.cancel(); tasks.append(t.task)
        if tasks:
            await asyncio.wait(tasks, timeout=timeout)


TACHES = Taches()
