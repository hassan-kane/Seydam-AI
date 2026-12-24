"""Tâches programmées : une consigne envoyée au modèle à heure fixe, de façon récurrente ou au démarrage.

- Déclencheurs : une fois (date et heure), toutes les N minutes ou heures, chaque jour à HH:MM, certains jours de la semaine,
  expression cron standard à 5 champs, au démarrage de Seydam.
- Heure locale (ou fuseau IANA choisi) ; changement d'heure géré : une heure qui n'existe pas (passage à l'heure d'été)
  est décalée d'une heure, une heure qui existe deux fois (retour à l'heure d'hiver) ne déclenche qu'une exécution.
- Rattrapage si Seydam était arrêté (ou l'ordinateur en veille) : exécuter une fois, ou ignorer.
- Une seule exécution à la fois, jamais deux fois la même tâche en parallèle, délai maximal par exécution.
- Le moteur est partagé avec l'utilisateur : une tâche attend que l'utilisateur ait fini (pas d'interruption).

Le planificateur ne connaît pas le moteur : le serveur lui fournit `runner(task) -> dict` et `is_busy() -> bool`.
Les tâches ne tournent que lorsque Seydam est lancé (voir README, « Tâches programmées »).
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta

from . import fichiers, fonctions
from .config import P

GRACE_S = 300          # au-delà de 5 min de retard, l'exécution est considérée comme manquée (Seydam arrêté, veille)
HISTORY = 50           # exécutions gardées par tâche
TICK_S = 15            # fréquence de vérification
DEFAULT_TIMEOUT_MIN = 30
POLICIES = ("readonly", "edits", "all")  # outils de l'Atelier : personne n'est là pour approuver, d'où « lecture seule » par défaut
STATUS_OK, STATUS_FAIL, STATUS_SKIP = "réussie", "échouée", "ignorée"

DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]  # 0 = lundi (datetime.weekday)
MONTHS_CRON = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
DOW_CRON = {d: i for i, d in enumerate(["sun", "mon", "tue", "wed", "thu", "fri", "sat"])}  # cron : 0 (ou 7) = dimanche


class ScheduleError(ValueError):
    pass


# ── Cron ──────────────────────────────────────────────────────────────────────
def _field(spec: str, lo: int, hi: int, names: dict | None = None) -> set[int]:
    out: set[int] = set()
    for part in spec.lower().split(","):
        if not part:
            raise ScheduleError("champ cron vide")
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            if not s.isdigit() or int(s) < 1:
                raise ScheduleError(f"pas invalide : /{s}")
            step = int(s)
        if part == "*":
            a, b = lo, hi
        else:
            def num(x: str) -> int:
                if names and x in names:
                    return names[x]
                if not x.isdigit():
                    raise ScheduleError(f"valeur invalide : {x}")
                return int(x)
            if "-" in part:
                x, y = part.split("-", 1)
                a, b = num(x), num(y)
            else:
                a = num(part)
                b = hi if step > 1 else a  # « 5/15 » = de 5 jusqu'au maximum, tous les 15
        if not (lo <= a <= hi and lo <= b <= hi) or a > b:
            raise ScheduleError(f"valeur hors limites ({lo}-{hi}) : {part}")
        out.update(range(a, b + 1, step))
    return out


class Cron:
    """Expression cron standard : minute heure jour-du-mois mois jour-de-la-semaine (0 ou 7 = dimanche).
    Si jour du mois ET jour de la semaine sont restreints, l'un OU l'autre suffit (comportement cron classique)."""

    def __init__(self, expr: str):
        parts = (expr or "").split()
        if len(parts) != 5:
            raise ScheduleError("une expression cron a 5 champs : minute heure jour mois jour-de-la-semaine (ex. « 0 8 * * 1-5 »)")
        self.expr = " ".join(parts)
        self.minutes = _field(parts[0], 0, 59)
        self.hours = _field(parts[1], 0, 23)
        self.dom = _field(parts[2], 1, 31)
        self.months = _field(parts[3], 1, 12, MONTHS_CRON)
        dow = _field(parts[4], 0, 7, DOW_CRON)
        self.dow = {0 if d == 7 else d for d in dow}
        self.dom_any, self.dow_any = parts[2] == "*", parts[4] == "*"
        if not any(self._day_ok(date(2028, 1, 1) + timedelta(days=i)) for i in range(366 * 4 + 1)):
            raise ScheduleError("cette expression ne se déclenche jamais (date impossible, ex. 31 février)")

    def _day_ok(self, d: date) -> bool:
        if d.month not in self.months:
            return False
        dom_ok, dow_ok = d.day in self.dom, (d.weekday() + 1) % 7 in self.dow
        if self.dom_any or self.dow_any:
            return dom_ok and dow_ok
        return dom_ok or dow_ok

    def iter_local(self, start: datetime):
        """Heures locales (naïves) qui correspondent, à partir de `start` (exclu), dans l'ordre."""
        d = start.date()
        for _ in range(366 * 5):
            if self._day_ok(d):
                for h in sorted(self.hours):
                    for m in sorted(self.minutes):
                        t = datetime(d.year, d.month, d.day, h, m)
                        if t > start:
                            yield t
            d += timedelta(days=1)


# ── Heure locale et fuseaux ───────────────────────────────────────────────────
def _zone(tz: str | None):
    if not tz:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(tz)
    except Exception as e:  # noqa: BLE001
        raise ScheduleError(f"fuseau horaire inconnu : {tz}") from e


def to_ts(t: datetime, tz: str | None = None) -> float:
    """Heure locale naïve → horodatage. fold=0 : heure inexistante décalée vers l'avant, heure ambiguë = 1re occurrence."""
    z = _zone(tz)
    return t.replace(tzinfo=z).timestamp() if z else t.timestamp()


def to_local(ts: float, tz: str | None = None) -> datetime:
    z = _zone(tz)
    return datetime.fromtimestamp(ts, z).replace(tzinfo=None) if z else datetime.fromtimestamp(ts)


def _hhmm(s: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d{1,2})[:h](\d{2})\s*", str(s or ""))
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ScheduleError(f"heure invalide : « {s} » (format HH:MM)")
    return int(m[1]), int(m[2])


def _parse_at(s: str) -> datetime:
    try:
        t = datetime.fromisoformat(str(s).strip().replace(" ", "T"))
    except ValueError as e:
        raise ScheduleError(f"date invalide : « {s} » (format AAAA-MM-JJTHH:MM)") from e
    return t.replace(tzinfo=None, second=0, microsecond=0)


# ── Planification ─────────────────────────────────────────────────────────────
def normalize(s: dict | str | None) -> dict:
    """Valide une planification et la met sous forme canonique. Accepte aussi une chaîne cron."""
    if isinstance(s, str):
        s = {"type": "cron", "expr": s}
    if not isinstance(s, dict):
        raise ScheduleError("planification manquante")
    kind = s.get("type")
    tz = s.get("tz") or None
    _zone(tz)
    base = {"type": kind, **({"tz": tz} if tz else {})}
    if kind == "once":
        return {**base, "at": _parse_at(s.get("at")).isoformat(timespec="minutes")}
    if kind == "interval":
        unit = s.get("unit", "minutes")
        if unit not in ("minutes", "hours"):
            raise ScheduleError("unité : minutes ou hours")
        try:
            every = int(s.get("every"))
        except (TypeError, ValueError):
            raise ScheduleError("intervalle invalide") from None
        if every < 1 or (unit == "minutes" and every < 5) or every * (60 if unit == "hours" else 1) > 60 * 24 * 31:
            raise ScheduleError("intervalle : au moins toutes les 5 minutes, au plus tous les 31 jours")
        return {**base, "every": every, "unit": unit}
    if kind == "daily":
        h, m = _hhmm(s.get("time"))
        return {**base, "time": f"{h:02d}:{m:02d}"}
    if kind == "weekly":
        days = sorted({int(d) for d in (s.get("days") or [])})
        if not days or any(d < 0 or d > 6 for d in days):
            raise ScheduleError("jours de la semaine : liste de 0 (lundi) à 6 (dimanche)")
        h, m = _hhmm(s.get("time"))
        return {**base, "days": days, "time": f"{h:02d}:{m:02d}"}
    if kind == "cron":
        return {**base, "expr": Cron(s.get("expr") or "").expr}
    if kind == "startup":
        return base
    raise ScheduleError("type de planification inconnu (once, interval, daily, weekly, cron, startup)")


def _as_cron(s: dict) -> Cron | None:
    if s["type"] == "daily":
        h, m = _hhmm(s["time"])
        return Cron(f"{m} {h} * * *")
    if s["type"] == "weekly":
        h, m = _hhmm(s["time"])
        return Cron(f"{m} {h} * * " + ",".join(str((d + 1) % 7) for d in s["days"]))
    if s["type"] == "cron":
        return Cron(s["expr"])
    return None


def next_run(s: dict, after: float, anchor: float | None = None) -> float | None:
    """Prochaine exécution strictement après `after` (horodatage). `anchor` : point de départ d'un intervalle."""
    tz = s.get("tz")
    if s["type"] == "once":
        t = to_ts(_parse_at(s["at"]), tz)
        return t if t > after else None
    if s["type"] == "startup":
        return None
    if s["type"] == "interval":
        period = s["every"] * (3600 if s["unit"] == "hours" else 60)
        a = anchor if anchor is not None else after
        if a > after:
            return a
        k = int((after - a) // period) + 1
        return a + k * period
    cron = _as_cron(s)
    start = to_local(after, tz).replace(second=0, microsecond=0)
    for t in cron.iter_local(start - timedelta(minutes=1)):
        ts = to_ts(t, tz)
        if ts > after:
            return ts
    return None


def upcoming(s: dict, n: int = 5, after: float | None = None) -> list[float]:
    after = time.time() if after is None else after
    out, a, anchor = [], after, (after + _period(s) if s["type"] == "interval" else None)
    for _ in range(n):
        t = next_run(s, a, anchor)
        if t is None:
            break
        out.append(t); a = t; anchor = None if s["type"] != "interval" else t
    return out


def _period(s: dict) -> float:
    return s["every"] * (3600 if s["unit"] == "hours" else 60) if s["type"] == "interval" else 0


def describe(s: dict) -> str:
    """Texte lisible en français : « Chaque jour à 08:00 », « Chaque lundi et jeudi à 09:30 »…"""
    k = s["type"]
    if k == "once":
        t = _parse_at(s["at"])
        return f"Le {t:%d/%m/%Y} à {t:%H:%M}"
    if k == "startup":
        return "Au démarrage de Seydam"
    if k == "interval":
        u = "heure" if s["unit"] == "hours" else "minute"
        return f"Toutes les {u}s" if s["every"] == 1 and u == "heure" else f"Toutes les {s['every']} {u}s"
    if k == "daily":
        return f"Chaque jour à {s['time']}"
    if k == "weekly":
        d = s["days"]
        if d == [0, 1, 2, 3, 4]:
            return f"Du lundi au vendredi à {s['time']}"
        if d == [5, 6]:
            return f"Le week-end à {s['time']}"
        names = [DAYS[i] for i in d]
        txt = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " et " + names[-1]
        return f"Chaque {txt} à {s['time']}"
    return f"Cron « {s['expr']} »"


# ── Stockage ──────────────────────────────────────────────────────────────────
_LOCK = threading.RLock()


def _file():
    return P.home / "schedule.json"


def load_all() -> list[dict]:
    with _LOCK:
        try:
            return fichiers.lire_json(_file()).get("tasks", [])
        except (OSError, ValueError):
            return []


def save_all(tasks: list[dict]) -> None:
    with _LOCK:
        P.home.mkdir(parents=True, exist_ok=True)
        fichiers.ecrire(_file(), json.dumps({"version": 1, "tasks": tasks}, ensure_ascii=False, indent=1))


def _update(tid: str, fn) -> dict | None:
    with _LOCK:
        tasks = load_all()
        t = next((x for x in tasks if x["id"] == tid), None)
        if t is None:
            return None
        fn(t)
        save_all(tasks)
        return copy.deepcopy(t)


def get(tid: str) -> dict | None:
    return next((t for t in load_all() if t["id"] == tid), None)


def validate(data: dict, partial: dict | None = None) -> dict:
    """Champs d'une tâche (création ou modification). Lève ScheduleError avec un message clair."""
    d = {**(partial or {}), **{k: v for k, v in (data or {}).items() if v is not None}}
    name = str(d.get("name") or "").strip()
    prompt = str(d.get("prompt") or "").strip()
    if not name or len(name) > 80:
        raise ScheduleError("nom requis (80 caractères au plus)")
    if not prompt or len(prompt) > 8000:
        raise ScheduleError("consigne requise (8 000 caractères au plus)")
    mode = d.get("mode") or "chat"
    if mode not in ("chat", "atelier"):
        raise ScheduleError("mode : chat ou atelier")
    ws = (d.get("workspace") or "").strip() or None
    if mode == "atelier":
        if not ws:
            raise ScheduleError("l'Atelier demande un dossier de travail")
        from . import workspace
        try:
            ws = str(workspace.validate_root(ws))
        except workspace.WorkspaceError as e:
            raise ScheduleError(str(e)) from e
    policy = d.get("policy") or "readonly"
    if policy not in POLICIES:
        raise ScheduleError("politique d'outils : readonly, edits ou all")
    try:
        timeout = int(d.get("timeoutMin") or DEFAULT_TIMEOUT_MIN)
    except (TypeError, ValueError):
        raise ScheduleError("délai maximal invalide") from None
    if not 1 <= timeout <= 240:
        raise ScheduleError("délai maximal : de 1 à 240 minutes")
    catchup = d.get("catchup") or "once"
    if catchup not in ("once", "skip"):
        raise ScheduleError("rattrapage : once ou skip")
    label = d.get("label") or None  # gouvernance : étiquette des données de la tâche (sinon défaut de l'équipe du propriétaire)
    if label not in (None, "public", "interne", "confidentiel", "secret"):
        raise ScheduleError("étiquette : public, interne, confidentiel ou secret")
    return {"name": name, "prompt": prompt, "schedule": normalize(d.get("schedule")), "mode": mode,
            "workspace": ws if mode == "atelier" else None, "policy": policy if mode == "atelier" else "readonly",
            "model": d.get("model") or "auto", "web": bool(d.get("web", False)), "enabled": bool(d.get("enabled", True)),
            "catchup": catchup, "timeoutMin": timeout, **({"label": label} if label else {})}


def create(data: dict, owner: str | None = None, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    t = {"id": uuid.uuid4().hex[:12], "owner": owner, **validate(data), "created": now, "updated": now,
         "lastRun": None, "history": [], "running": False}
    t["nextRun"] = _first_run(t, now)
    if t["schedule"]["type"] == "once" and t["nextRun"] is None:
        raise ScheduleError("cette date est déjà passée")
    with _LOCK:
        tasks = load_all(); tasks.append(t); save_all(tasks)
    return t


def _first_run(t: dict, now: float) -> float | None:
    s = t["schedule"]
    if s["type"] == "interval":
        return now + _period(s)
    return next_run(s, now)


def update(tid: str, data: dict, now: float | None = None) -> dict | None:
    now = time.time() if now is None else now
    cur = get(tid)
    if cur is None:
        return None
    fields = validate(data, {k: cur[k] for k in ("name", "prompt", "schedule", "mode", "workspace", "policy", "model", "web",
                                                  "enabled", "catchup", "timeoutMin")})

    def fn(t):
        changed = t["schedule"] != fields["schedule"] or (fields["enabled"] and not t["enabled"])
        t.update(fields, updated=now)
        if changed or t.get("nextRun") is None:
            t["nextRun"] = _first_run(t, now) if t["enabled"] else t.get("nextRun")
    return _update(tid, fn)


def delete(tid: str) -> bool:
    with _LOCK:
        tasks = load_all()
        keep = [t for t in tasks if t["id"] != tid]
        save_all(keep)
        return len(keep) != len(tasks)


def public(t: dict) -> dict:
    out = {k: v for k, v in t.items() if k != "history"}
    out["description"] = describe(t["schedule"])
    out["runs"] = len(t.get("history") or [])
    return out


def _record(t: dict, entry: dict) -> None:
    t["history"] = ([entry] + (t.get("history") or []))[:HISTORY]
    t["lastRun"] = {k: entry.get(k) for k in ("ts", "status", "durationS", "convId", "excerpt", "error")}


# ── Décisions (pures, testées) ────────────────────────────────────────────────
def plan_tick(tasks: list[dict], now: float, busy_ids: set[str]) -> tuple[list[tuple[str, str]], dict[str, dict]]:
    """Que faire maintenant ? Renvoie (à lancer [(id, raison)], changements {id: champs}).
    - en retard de plus de GRACE_S : exécution manquée → rattrapage une fois, ou « ignorée » ;
    - déjà en file ou en cours : « ignorée » (pas de doublon) ;
    - la prochaine exécution est recalculée à partir de maintenant (jamais de rafale de rattrapages)."""
    run, changes = [], {}
    for t in tasks:
        nr = t.get("nextRun")
        if not t.get("enabled") or nr is None or nr > now:
            continue
        s = t["schedule"]
        nxt = next_run(s, now, (nr + _period(s)) if s["type"] == "interval" else None)
        if s["type"] == "interval" and nxt is not None and nxt <= now:
            nxt = next_run(s, now)
        ch = {"nextRun": nxt}
        late = now - nr
        if t["id"] in busy_ids:
            ch["skip"] = "exécution précédente encore en cours"
        elif late > GRACE_S:
            if t.get("catchup", "once") == "once":
                run.append((t["id"], "rattrapage"))
            else:
                ch["skip"] = f"manquée (Seydam était arrêté) — prévue {to_local(nr, s.get('tz')):%d/%m %H:%M}"
        else:
            run.append((t["id"], "planifiée"))
        changes[t["id"]] = ch
    return run, changes


# ── Planificateur ─────────────────────────────────────────────────────────────
class Scheduler:
    def __init__(self):
        self.runner = None          # async (task) -> {"status", "convId", "excerpt", "error"}
        self.is_busy = lambda: False  # l'utilisateur utilise-t-il le moteur ?
        self.queue: asyncio.Queue | None = None
        self.queued: set[str] = set()
        self.running: str | None = None
        self.feed: list[dict] = []  # notifications pour l'interface
        self.seq = 0
        self._tasks: list[asyncio.Task] = []
        self._wake: asyncio.Event | None = None
        # tâches du système (ex. veille des modèles) : pas de modèle, pas de file ; due(now) -> bool, run() -> dict (thread)
        self.system: dict[str, dict] = {}

    def add_system(self, key: str, name: str, due, run) -> None:
        self.system[key] = {"name": name, "due": due, "run": run, "running": False, "last": None}

    async def run_system(self, key: str) -> dict | None:
        """Exécute une tâche du système dans un thread (jamais deux fois en même temps) et publie son résultat."""
        job = self.system.get(key)
        if not job or job["running"]:
            return None
        job["running"] = True
        try:
            res = await asyncio.to_thread(job["run"])
        except Exception as e:  # noqa: BLE001 - une tâche du système ne doit jamais arrêter le planificateur
            res = {"error": f"{type(e).__name__} : {e}"}
        finally:
            job["running"] = False
        job["last"] = res
        if (res or {}).get("notify"):
            self.seq += 1
            self.feed = (self.feed + [{"seq": self.seq, "ts": time.time(), "taskId": "system:" + key, "kind": key, "name": job["name"],
                                       "owner": None, "status": STATUS_OK, "text": res.get("text") or "", "count": res.get("notify"), "convId": None}])[-100:]
        return res

    def _system_tick(self, now: float) -> None:
        for key, job in self.system.items():
            try:
                if not job["running"] and job["due"](now):
                    self._tasks = [t for t in self._tasks if not t.done()] + [asyncio.create_task(self.run_system(key))]
            except Exception:  # noqa: BLE001
                pass

    # -- cycle de vie
    async def start(self, runner, is_busy=None, startup: bool = True) -> None:
        self.runner, self.is_busy = runner, is_busy or (lambda: False)
        self.queue, self._wake = asyncio.Queue(), asyncio.Event()
        with _LOCK:  # une exécution interrompue par un arrêt de Seydam n'est plus « en cours »
            tasks = load_all()
            for t in tasks:
                t["running"] = False
            save_all(tasks)
        if startup and fonctions.active("taches"):
            for t in load_all():
                if t.get("enabled") and t["schedule"]["type"] == "startup":
                    await self.enqueue(t["id"], "au démarrage")
        self._tasks = [asyncio.create_task(self._loop()), asyncio.create_task(self._worker())]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        self._tasks = []

    def poke(self) -> None:
        if self._wake:
            self._wake.set()

    # -- file
    async def enqueue(self, tid: str, reason: str = "manuelle") -> bool:
        if tid in self.queued or tid == self.running:
            return False
        self.queued.add(tid)
        await self.queue.put((tid, reason))
        return True

    def tick(self, now: float | None = None) -> list[tuple[str, str]]:
        now = time.time() if now is None else now
        if not fonctions.active("taches"):
            return []
        with _LOCK:
            tasks = load_all()
            run, changes = plan_tick(tasks, now, self.queued | ({self.running} if self.running else set()))
            for t in tasks:
                ch = changes.get(t["id"])
                if not ch:
                    continue
                t["nextRun"] = ch["nextRun"]
                if ch.get("skip"):
                    _record(t, {"ts": now, "status": STATUS_SKIP, "durationS": 0, "reason": ch["skip"], "convId": None,
                                "excerpt": ch["skip"], "error": None})
                    self._notify(t, STATUS_SKIP, ch["skip"])
            if changes:
                save_all(tasks)
        return run

    async def _loop(self) -> None:
        while True:
            for tid, reason in self.tick():
                await self.enqueue(tid, reason)
            self._system_tick(time.time())
            try:
                await asyncio.wait_for(self._wake.wait(), TICK_S)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()

    async def _worker(self) -> None:
        while True:
            tid, reason = await self.queue.get()
            try:
                while self.is_busy():  # l'utilisateur se sert du moteur : on attend qu'il ait fini
                    await asyncio.sleep(2)
                await self.execute(tid, reason)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - une tâche ne doit jamais arrêter le planificateur
                pass
            finally:
                self.queued.discard(tid)

    async def execute(self, tid: str, reason: str = "manuelle") -> dict | None:
        t = get(tid)
        if t is None:
            return None
        self.running = tid
        self.queued.discard(tid)
        _update(tid, lambda x: x.update(running=True))
        t0 = time.time()
        try:
            res = await asyncio.wait_for(self.runner(t), timeout=t.get("timeoutMin", DEFAULT_TIMEOUT_MIN) * 60)
        except asyncio.TimeoutError:
            res = {"status": STATUS_FAIL, "error": f"délai maximal dépassé ({t.get('timeoutMin', DEFAULT_TIMEOUT_MIN)} min)"}
        except Exception as e:  # noqa: BLE001
            res = {"status": STATUS_FAIL, "error": f"{type(e).__name__} : {e}"}
        finally:
            self.running = None
        entry = {"ts": t0, "status": res.get("status", STATUS_FAIL), "durationS": round(time.time() - t0, 1), "reason": reason,
                 "convId": res.get("convId"), "excerpt": (res.get("excerpt") or res.get("error") or "")[:400], "error": res.get("error"),
                 "model": res.get("model")}

        def fn(x):
            x["running"] = False
            _record(x, entry)
            if x["schedule"]["type"] == "once" and (x.get("nextRun") or 0) <= time.time():
                x["nextRun"] = None
        t2 = _update(tid, fn)
        self._notify(t2 or t, entry["status"], entry["excerpt"], entry["convId"])
        return entry

    def _notify(self, t: dict, status: str, text: str, conv_id: str | None = None) -> None:
        self.seq += 1
        self.feed = (self.feed + [{"seq": self.seq, "ts": time.time(), "taskId": t["id"], "name": t["name"], "owner": t.get("owner"),
                                   "status": status, "text": (text or "")[:200], "convId": conv_id}])[-100:]

    def state(self) -> dict:
        return {"running": self.running, "queued": sorted(self.queued), "seq": self.seq}


SCHED = Scheduler()


# ── Outil pour le modèle : créer une tâche en langage naturel ─────────────────
TOOL = {"type": "function", "function": {
    "name": "programmer_tache",
    "description": "Programme une tâche que Seydam exécutera seul plus tard ou régulièrement (résumé quotidien, veille, rapport…). "
                   "L'utilisateur confirme avant la création. Heures locales au format HH:MM, dates AAAA-MM-JJTHH:MM.",
    "parameters": {"type": "object", "required": ["nom", "consigne", "planification"], "properties": {
        "nom": {"type": "string", "description": "nom court de la tâche"},
        "consigne": {"type": "string", "description": "ce que Seydam devra faire à chaque exécution, rédigé comme un message autonome"},
        "planification": {"type": "object", "description": "quand l'exécuter", "required": ["type"], "properties": {
            "type": {"type": "string", "enum": ["once", "interval", "daily", "weekly", "cron", "startup"]},
            "at": {"type": "string", "description": "once : date et heure locales AAAA-MM-JJTHH:MM"},
            "every": {"type": "integer", "description": "interval : nombre d'unités (5 minutes minimum)"},
            "unit": {"type": "string", "enum": ["minutes", "hours"]},
            "time": {"type": "string", "description": "daily / weekly : HH:MM"},
            "days": {"type": "array", "items": {"type": "integer"}, "description": "weekly : 0 = lundi … 6 = dimanche"},
            "expr": {"type": "string", "description": "cron : 5 champs, ex. « 0 8 * * 1-5 »"}}},
        "recherche_web": {"type": "boolean", "description": "autoriser la recherche web pendant l'exécution"}}}}}


def draft_from_tool(args: dict) -> dict:
    """Arguments de l'outil → champs d'une tâche validés (lève ScheduleError)."""
    return validate({"name": args.get("nom"), "prompt": args.get("consigne"), "schedule": args.get("planification"),
                     "web": bool(args.get("recherche_web", False))})
