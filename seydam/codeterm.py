"""Seydam Code : l'assistant de code dans le terminal (`seydam code [dossier]`).

Client du serveur Seydam : la conversation passe par /api/chat en mode « libre » de l'Atelier (seydam/modes.py), avec le dossier
comme dossier de travail. Outils, accords, « !commande », « @fichier », /plan et /tests sont traités par le serveur ; /diff et
/annuler utilisent les routes /api/atelier/* ; les conversations apparaissent donc aussi dans l'Atelier de l'application.

  - interface plein écran (prompt_toolkit) si le terminal le permet, sinon une interface ligne à ligne ;
  - `seydam code -p "consigne"` : mode non interactif pour les scripts (réponse sur la sortie standard, outils sur stderr).
Ce module ne contient que la logique (client HTTP, session, commandes « / ») ; l'écran plein est dans codeterm_tui.py.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

WIN = sys.platform == "win32"
MODES = {"ask": "Demander", "edits": "Modifications libres", "all": "Tout autoriser", "readonly": "Lecture seule"}
MODE_ALIASES = {"demander": "ask", "ask": "ask", "accord": "ask", "modifs": "edits", "modifications": "edits", "edits": "edits",
                "libre": "edits", "tout": "all", "all": "all", "lecture": "readonly", "readonly": "readonly", "lecture-seule": "readonly"}
COMMANDS = [  # commandes propres au terminal ; /plan, /tests… viennent du serveur (GET /api/atelier/commands)
    ("/aide", "cette aide"),
    ("/modèle [id|auto]", "liste les modèles, en impose un, ou revient au choix automatique"),
    ("/mode [demander|modifs|tout|lecture]", "niveau d'accord pour les écritures et les commandes"),
    ("/annuler", "annule la dernière modification de fichier"),
    ("/diff", "modifications de cette conversation (sinon « git diff »)"),
    ("/effacer", "nouvelle conversation"),
    ("/compacter", "résume la conversation et repart de ce résumé (libère le contexte)"),
    ("/reprendre [n]", "conversations précédentes de ce dossier"),
    ("/quitter", "quitte Seydam Code"),
]
ALIASES = {"/help": "/aide", "/?": "/aide", "/modele": "/modèle", "/model": "/modèle", "/models": "/modèle", "/undo": "/annuler",
           "/clear": "/effacer", "/new": "/effacer", "/compact": "/compacter", "/resume": "/reprendre", "/continue": "/reprendre",
           "/quit": "/quitter", "/exit": "/quitter", "/q": "/quitter"}
SERVER_COMMANDS = {"/plan", "/tests"}  # développées par le serveur (modes.expand) : envoyées telles quelles
UPLOAD_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".odt", ".ods", ".rtf", ".csv", ".tsv"}

# styles (noms communs aux deux interfaces) → codes ANSI pour l'interface ligne à ligne
ANSI = {"": "", "user": "1;36", "assistant": "", "reasoning": "2", "tool": "1;35", "tool.arg": "35", "result": "2", "ok": "32",
        "warn": "33", "error": "1;31", "dim": "2", "add": "32", "del": "31", "hunk": "36", "meta": "1", "title": "1;33", "ask": "1;33"}


class ApiError(Exception):
    pass


def ui_lang() -> str:
    """Langue du terminal : SEYDAM_LANG, sinon LC_ALL / LC_MESSAGES / LANG ; français par défaut."""
    for v in ("SEYDAM_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        x = (os.environ.get(v) or "").split(".")[0].split("_")[0].split("-")[0].lower()
        if x and x not in ("c", "posix"):
            return x if x in ("fr", "en", "de") else "en"
    return "fr"


LANG = ui_lang()
# Traductions anglaises des textes les plus visibles (le reste reste en français)
EN = {
    "Autoriser ?": "Allow?", "[o] oui · [n] non · [t] toujours pour cette réponse › ": "[y] yes · [n] no · [a] always for this answer › ",
    "    ✔ autorisé": "    ✔ allowed", "    ✖ refusé\n": "    ✖ refused\n", " (et la suite de cette réponse)": " (and the rest of this answer)",
    "cette aide": "this help", "liste les modèles, en impose un, ou revient au choix automatique": "list models, force one, or back to automatic choice",
    "niveau d'accord pour les écritures et les commandes": "approval level for writes and commands",
    "annule la dernière modification de fichier": "undo the last file change", "modifications de cette conversation (sinon « git diff »)": "changes in this conversation (else git diff)",
    "nouvelle conversation": "new conversation", "résume la conversation et repart de ce résumé (libère le contexte)": "summarize and restart from the summary (frees context)",
    "conversations précédentes de ce dossier": "previous conversations in this folder", "quitte Seydam Code": "quit Seydam Code",
    "joint un fichier (ou un dossier) au message": "attach a file (or folder) to the message",
    "lance une commande dans le dossier (sans le modèle)": "run a command in the folder (without the model)",
    "Commande inconnue": "Unknown command", "Aucune modification à annuler.": "Nothing to undo.", "Nouvelle conversation.": "New conversation.",
    "Réponse en cours : attends la fin ou appuie sur Échap.": "Answer in progress: wait or press Esc.",
    "\n⏹ Réponse interrompue (la partie déjà écrite est gardée).": "\n⏹ Answer interrupted (the part already written is kept).",
    "Mode": "Mode", "Demander": "Ask", "Modifications libres": "Free edits", "Tout autoriser": "Allow all", "Lecture seule": "Read only",
}


def tr(fr: str) -> str:
    return EN.get(fr, fr) if LANG != "fr" else fr


# ── Rendu commun ──────────────────────────────────────────────────────────────
def diff_frags(diff: str, limit: int = 80) -> list[tuple[str, str]]:
    out = []
    lines = (diff or "").splitlines()
    for ln in lines[:limit]:
        st = "meta" if ln.startswith(("+++", "---")) else "add" if ln.startswith("+") else "del" if ln.startswith("-") else \
             "hunk" if ln.startswith("@@") else "dim"
        out.append((st, "    " + ln + "\n"))
    if len(lines) > limit:
        out.append(("dim", f"    … {len(lines) - limit} lignes de plus (/diff pour tout voir)\n"))
    return out


def tool_label(name: str, args: dict) -> tuple[str, str]:
    a = args or {}
    labels = {"read_file": ("Lecture", a.get("path", "")), "list_files": ("Liste", a.get("path") or "."),
              "search_files": ("Recherche", f"« {a.get('query', '')} »" + (f" dans {a['glob']}" if a.get("glob") else "")),
              "write_file": ("Écriture", f"{a.get('path', '')} ({len(str(a.get('content', '')).splitlines())} lignes)"),
              "edit_file": ("Modification", a.get("path", "")), "move_path": ("Déplacement", f"{a.get('source')} → {a.get('destination')}"),
              "delete_path": ("Corbeille", a.get("path", "")), "run_command": ("Commande", "$ " + str(a.get("command", ""))),
              "switch_model": ("Modèle", a.get("id", "")), "web_search": ("Web", a.get("query", "")), "run_python": ("Python", "")}
    if name in labels:
        return labels[name]
    s = json.dumps(a, ensure_ascii=False)
    return name, s if len(s) < 120 else s[:117] + "…"


def ansi(frags: list[tuple[str, str]], color: bool = True) -> str:
    if not color:
        return "".join(t for _, t in frags)
    out = []
    for st, t in frags:
        code = ANSI.get(st.replace("class:", ""), "")
        out.append(f"\033[{code}m{t}\033[0m" if code and t else t)
    return "".join(out)


def same_path(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


# ── Client HTTP du serveur Seydam ─────────────────────────────────────────────
class Client:
    def __init__(self, base: str | None = None, key: str | None = None):
        from . import config
        self.local_port = config.load()["server"]["port"]
        self.base = (base or os.environ.get("SEYDAM_URL") or f"http://127.0.0.1:{self.local_port}").rstrip("/")
        self.key = key or os.environ.get("SEYDAM_API_KEY") or None
        self.headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        self.http = httpx.Client(base_url=self.base, headers=self.headers, timeout=httpx.Timeout(30, connect=5), verify=self._verify())
        self.resp = None  # réponse en flux en cours (pour l'interrompre)
        self.started_pid = None
        self.autostart = True

    def _verify(self):
        # serveur local en HTTPS (--lan) : certificat auto-signé de Seydam ; un serveur distant doit avoir un certificat valide
        # ou être désigné par SEYDAM_CA (fichier du certificat)
        return os.environ.get("SEYDAM_CA") or not self.is_local()

    def is_local(self) -> bool:
        host = httpx.URL(self.base).host
        return host in ("127.0.0.1", "localhost", "::1", "[::1]")

    def _check(self, r: httpx.Response) -> httpx.Response:
        if r.status_code < 400:
            return r
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = r.text[:300]
        if r.status_code == 401:
            raise ApiError("Connexion requise : crée une clé d'API dans l'application (Réglages → Compte → Clés d'API), "
                           "puis passe-la avec --cle ou la variable SEYDAM_API_KEY.")
        raise ApiError(f"{detail or 'erreur'} (HTTP {r.status_code})")

    def get(self, path: str, **kw):
        return self._check(self.http.get(path, **kw)).json()

    def post(self, path: str, body: dict | None = None, **kw):
        return self._check(self.http.post(path, json=body or {}, **kw)).json()

    def status(self) -> dict:
        return self.get("/api/status")

    # démarrage du serveur en arrière-plan si besoin
    def ensure(self, say=lambda s: None, autostart: bool | None = None, wait: float = 900) -> dict:
        autostart = self.autostart if autostart is None else autostart
        try:
            st = self.status()
        except httpx.ConnectError:
            if not self.is_local():
                raise ApiError(f"Serveur Seydam injoignable : {self.base}")
            if not autostart:
                raise ApiError(f"Seydam n'est pas lancé sur {self.base}. Lance-le dans un autre terminal : seydam serve --no-browser")
            self._start(say)
            st = None
        t0, last = time.time(), ""
        while True:
            if st is None:
                try:
                    st = self.status()
                except httpx.HTTPError:
                    st = None
            if st and st["status"] == "ready":
                return st
            if st and st["status"] == "error" and (time.time() - t0 > 3 or not self.started_pid):
                raise ApiError(f"Le modèle n'a pas pu démarrer : {st.get('error') or 'erreur inconnue'}")
            if self.started_pid and self._dead():
                raise ApiError(f"Le serveur Seydam s'est arrêté au démarrage (journal : {self._log()}).")
            msg = "Chargement du modèle…" if st and st["status"] == "loading" else "Démarrage de Seydam…"
            if msg != last:
                say(msg); last = msg
            if time.time() - t0 > wait:
                raise ApiError("Seydam n'est pas prêt après plusieurs minutes.")
            time.sleep(0.4)
            st = None

    def _log(self) -> Path:
        from .config import P
        return P.logs / "seydam-code-serve.log"

    def _start(self, say) -> None:
        from . import config
        st = config.load()
        from .providers import entries
        if not (st.get("engine") and st.get("models")) and not entries(st):
            raise ApiError("Rien d'installé : lance d'abord « seydam setup ».")
        log = self._log()
        log.parent.mkdir(parents=True, exist_ok=True)
        pkg_parent = str(Path(__file__).resolve().parents[1])
        env = {**os.environ, "PYTHONPATH": pkg_parent + os.pathsep + os.environ.get("PYTHONPATH", ""), "PYTHONIOENCODING": "utf-8"}
        flags = 0
        if WIN:
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "DETACHED_PROCESS", 0x8) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with open(log, "ab") as f:
            self._proc = subprocess.Popen([sys.executable, "-m", "seydam", "serve", "--no-browser"], cwd=pkg_parent, env=env,
                                          stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags,
                                          start_new_session=not WIN)
        self.started_pid = self._proc.pid
        (log.parent / "seydam-code-serve.pid").write_text(str(self._proc.pid), encoding="utf-8")
        say(f"Seydam n'était pas lancé : démarrage en arrière-plan sur le port {self.local_port} (il reste actif pour l'application ; "
            f"journal : {log}).")

    def _dead(self) -> bool:
        p = getattr(self, "_proc", None)
        return bool(p and p.poll() is not None)

    # conversation en flux
    def chat(self, body: dict, cancelled=lambda: False):
        """Événements SSE de /api/chat. Interrompu par close() (depuis un autre fil) ou cancelled()."""
        with httpx.Client(base_url=self.base, headers=self.headers, timeout=httpx.Timeout(None, connect=10), verify=self._verify()) as h:
            with h.stream("POST", "/api/chat", json=body) as r:
                self.resp = r
                try:
                    if r.status_code >= 400:
                        r.read()
                        self._check(r)
                    for line in r.iter_lines():
                        if cancelled():
                            break
                        if line.startswith("data: "):
                            try:
                                yield json.loads(line[6:])
                            except ValueError:
                                continue
                finally:
                    self.resp = None

    def close_stream(self) -> None:
        r = self.resp
        if r is not None:
            try:
                r.close()
            except Exception:  # noqa: BLE001 - fermeture depuis un autre fil : on ignore les erreurs de course
                pass

    def stop_task(self, tid: str) -> None:
        """Arrêt explicite d'une réponse : elle tourne dans le serveur, fermer le flux ne l'arrête plus."""
        try:
            self.post(f"/api/tasks/{tid}/stop")
        except (ApiError, httpx.HTTPError):
            pass  # déjà finie

    def approve(self, aid: str, ok: bool, always: bool = False) -> None:
        try:
            self.post("/api/approve", {"id": aid, "ok": ok, "always": always})
        except ApiError:
            pass  # demande expirée (réponse interrompue)

    def undo_last(self, conv_id: str) -> dict:
        return self.post("/api/atelier/undo-last", {"conversationId": conv_id})

    def diff(self, conv_id: str) -> dict:
        return self.post("/api/atelier/diff", {"conversationId": conv_id})

    def commands(self) -> list[dict]:
        return self.get("/api/atelier/commands").get("commands") or []

    def conversations(self) -> list[dict]:
        return self.get("/api/conversations")

    def conversation(self, cid: str) -> dict:
        return self.get(f"/api/conversations/{cid}")

    def switch_model(self, mid: str) -> dict:
        return self._check(self.http.post("/api/model", json={"id": mid}, timeout=900)).json()

    def complete(self, messages: list[dict], max_tokens: int = 900) -> str:
        r = self._check(self.http.post("/v1/chat/completions", timeout=600, json={
            "messages": messages, "max_tokens": max_tokens, "temperature": 0.2, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False}}))
        txt = r.json()["choices"][0]["message"]["content"] or ""
        return re.sub(r"<(think|thought)>.*?</\1>", "", txt, flags=re.S).strip()

    def upload(self, path: Path) -> dict:
        with open(path, "rb") as f:
            return self._check(self.http.post("/api/upload", files={"file": (path.name, f)}, timeout=300)).json()


# ── Session : état, commandes « / », envoi d'un message ───────────────────────
class Session:
    def __init__(self, client: Client, root: Path, policy: str = "ask", ui=None, model: str | None = None):
        self.client, self.root, self.policy, self.ui = client, root, policy, ui
        self.conv_id: str | None = None
        self.title = ""
        self.changes: list[dict] = []   # {id, path, kind, diff, conv, undone}
        self.prefix: list[str] = []     # contexte à joindre au prochain message (sorties de « ! », résumé compacté)
        self.model = model              # modèle imposé (sinon choix automatique du serveur)
        self.model_name = None
        self.cancelled = False
        self.task_id: str | None = None  # réponse en cours dans le serveur (arrêt explicite)
        self.busy = False
        self.failed = False
        self.refused = 0
        self.answer = ""
        self.tools: list[dict] = []
        self.pending_resume: str | None = None  # conversation à afficher au démarrage de l'interface

    # sortie
    def out(self, *frags: tuple[str, str]) -> None:
        self.ui.emit(list(frags))

    def say(self, text: str, style: str = "dim") -> None:
        self.out((style, text + "\n"))

    def settings(self) -> dict:
        s = {"workspace": {"path": str(self.root), "policy": self.policy, "mode": "libre"}}  # Atelier « libre » (modes.py)
        if LANG != "fr":
            s["uiLang"] = LANG
        if self.model:
            s["autoModel"] = False
        return s

    def cancel(self) -> None:
        self.cancelled = True
        tid, self.task_id = self.task_id, None
        if tid:  # la réponse est une tâche du serveur : on l'arrête explicitement
            threading.Thread(target=self.client.stop_task, args=(tid,), daemon=True).start()
        self.client.close_stream()

    # entrée de l'utilisateur
    def handle(self, line: str) -> str | None:
        """Traite une ligne ; renvoie "quit" pour quitter."""
        text = line.strip()
        if not text:
            return None
        name = text.split(" ")[0].lower()
        if text.startswith("/") and not text.startswith("//") and name not in self.server_commands():
            return self.command(text)
        self.send(line)  # message, « !commande », /plan, /tests : traités par le serveur
        return None

    def server_commands(self) -> set[str]:
        if getattr(self, "_srv_cmds", None) is None:
            try:
                self._srv_cmds = [c for c in self.client.commands() if c.get("where") == "serveur"]
            except (ApiError, httpx.HTTPError, AttributeError):
                self._srv_cmds = [{"cmd": c, "args": "", "desc": ""} for c in sorted(SERVER_COMMANDS)]
        return {c["cmd"] for c in self._srv_cmds} | SERVER_COMMANDS

    def command(self, text: str) -> str | None:
        name, _, arg = text.partition(" ")
        name = ALIASES.get(name.lower(), name.lower())
        arg = arg.strip()
        if name == "/quitter":
            return "quit"
        fn = {"/aide": self.c_help, "/modèle": self.c_model, "/mode": self.c_mode, "/annuler": self.c_undo, "/diff": self.c_diff,
              "/effacer": self.c_clear, "/compacter": self.c_compact, "/reprendre": self.c_resume}.get(name)
        if not fn:
            self.say(f"Commande inconnue : {name}. Tape /aide.", "warn")
            return None
        try:
            fn(arg)
        except (ApiError, httpx.HTTPError) as e:
            self.say(f"✖ {e}", "error")
        return None

    def c_help(self, _arg: str = "") -> None:
        self.out(("title", "Seydam Code\n"))
        self.server_commands()
        for c, d in COMMANDS:
            self.out(("tool", f"  {c:<38}"), ("", tr(d) + "\n"))
        for c in self._srv_cmds:
            self.out(("tool", f"  {(c['cmd'] + ' ' + (c.get('args') or '')).strip():<38}"), ("", (c.get("desc") or "") + "\n"))
        self.out(("tool", f"  {'@fichier':<38}"), ("", tr("joint un fichier (ou un dossier) au message") + "\n"),
                 ("tool", f"  {'!commande':<38}"), ("", tr("lance une commande dans le dossier (sans le modèle)") + "\n"),
                 ("dim", "  Échap (ou Ctrl+C) interrompt la réponse · Alt+Entrée : nouvelle ligne · PgPréc/PgSuiv : défiler\n"))

    def c_mode(self, arg: str) -> None:
        if arg:
            p = MODE_ALIASES.get(arg.lower())
            if not p:
                self.say("Modes : demander, modifs, tout, lecture.", "warn"); return
            self.policy = p
        self.say(f"Mode : {MODES[self.policy]}", "ok")
        self.ui.refresh()

    def c_model(self, arg: str) -> None:
        st = self.client.status()
        models = st.get("models") or []
        if not arg:
            cur = (st.get("model") or {}).get("id")
            for m in models:
                mark = "●" if m["id"] == cur else " "
                self.out(("ok" if m["id"] == cur else "", f"  {mark} {m['id']:<24}"),
                         ("dim", f"{m['name']} · {m['quant']}" + (f" · ~{m['tps']} tok/s" if m.get("tps") else "") +
                          (f" · {', '.join(m.get('roles') or [])}" if m.get("roles") else "") + "\n"))
            self.say("Choix : " + (f"imposé ({self.model})" if self.model else "automatique") + " · /modèle <id> ou /modèle auto")
            return
        if arg.lower() in ("auto", "automatique"):
            self.model = None
            self.say("Choix automatique du modèle.", "ok"); self.ui.refresh(); return
        m = next((x for x in models if x["id"] == arg or x["name"].lower() == arg.lower()), None)
        if not m:
            self.say(f"Modèle inconnu : {arg} (voir /modèle)", "warn"); return
        self.say(f"Chargement de {m['name']}…")
        r = self.client.switch_model(m["id"])
        if not r.get("ok"):
            self.say(f"✖ {r.get('error') or 'échec du chargement'}", "error"); return
        self.model, self.model_name = m["id"], m["name"]
        self.say(f"Modèle : {m['name']}", "ok"); self.ui.refresh()

    def c_undo(self, _arg: str = "") -> None:
        if not self.conv_id:
            self.say(tr("Aucune modification à annuler."), "warn"); return
        try:
            r = self.client.undo_last(self.conv_id)
        except ApiError as e:
            self.say(str(e).split(" (HTTP")[0], "warn"); return
        cid = (r.get("change") or {}).get("id")
        for ch in self.changes:
            if ch.get("id") == cid:
                ch["undone"] = True
        self.say(f"↶ {r.get('message')}", "ok")

    def c_diff(self, _arg: str = "") -> None:
        changes = self.client.diff(self.conv_id)["changes"] if self.conv_id else []
        if changes:
            for ch in changes:
                self.out(("meta", f"{ch.get('path')} · {ch.get('kind')}" + (" (annulée)" if ch.get("undone") else "") + "\n"))
                self.out(*diff_frags(ch.get("diff") or "", 400))
            return
        if (self.root / ".git").exists():
            try:
                r = subprocess.run(["git", "diff"], cwd=self.root, capture_output=True, timeout=30)
                d = r.stdout.decode("utf-8", "replace")
            except (OSError, subprocess.SubprocessError):
                d = ""
            if d.strip():
                self.say("Aucune modification dans cette session ; « git diff » du dossier :")
                self.out(*diff_frags(d, 400)); return
        self.say("Aucune modification.", "dim")

    def c_clear(self, _arg: str = "") -> None:
        self.conv_id, self.title, self.prefix = None, "", []
        self.ui.clear()
        self.say("Nouvelle conversation.", "ok")
        self.ui.refresh()

    def c_compact(self, _arg: str = "") -> None:
        if not self.conv_id:
            self.say("Rien à compacter.", "warn"); return
        c = self.client.conversation(self.conv_id)
        parts = []
        for m in c.get("messages") or []:
            txt = (m.get("content") or "").strip()
            tools = "; ".join(t.get("summary") or t.get("name") or "" for t in m.get("tools") or [])
            if txt or tools:
                parts.append(f"{'Utilisateur' if m['role'] == 'user' else 'Assistant'} : {txt[:3000]}" + (f"\n(outils : {tools[:800]})" if tools else ""))
        transcript = "\n\n".join(parts)[-40000:]
        self.say("Résumé de la conversation…")
        summary = self.client.complete([
            {"role": "system", "content": "Tu résumes une session de travail sur du code pour qu'elle puisse continuer. Donne : l'objectif, "
                                          "les décisions, les fichiers créés ou modifiés, ce qui a été vérifié, ce qui reste à faire. Sois concis et factuel."},
            {"role": "user", "content": transcript}])
        old = self.conv_id
        self.conv_id, self.title = None, ""
        self.prefix = [f"Contexte : résumé de la conversation précédente (compactée, id {old}) :\n{summary}"]
        self.out(("meta", "Résumé (joint au prochain message, dans une nouvelle conversation) :\n"), ("dim", summary + "\n"))
        self.ui.refresh()

    def c_resume(self, arg: str) -> None:
        convs = [c for c in self.client.conversations() if same_path(c.get("workspace"), str(self.root))][:20]
        if not convs:
            self.say("Aucune conversation précédente pour ce dossier.", "warn"); return
        if not arg:
            self.out(("meta", "Conversations de ce dossier :\n"))
            for i, c in enumerate(convs, 1):
                self.out(("tool", f"  {i:>2}. "), ("", c["title"]), ("dim", f"  · {time.strftime('%d/%m %H:%M', time.localtime(c['updated']))} · {c['count']} messages\n"))
            self.say("Reprends avec /reprendre <n>.")
            return
        try:
            c = convs[int(arg) - 1]
        except (ValueError, IndexError):
            self.say("Numéro invalide.", "warn"); return
        self.resume(c["id"])

    def resume(self, cid: str) -> None:
        c = self.client.conversation(cid)
        self.conv_id, self.title, self.prefix = c["id"], c.get("title", ""), []
        self.changes = [{**ch, "conv": c["id"]} for m in c.get("messages") or [] for ch in m.get("changes") or []]
        self.ui.clear()
        self.out(("title", f"Reprise : {self.title}\n"))
        msgs = c.get("messages") or []
        if len(msgs) > 6:
            self.say(f"… {len(msgs) - 6} messages plus anciens")
        for m in msgs[-6:]:
            if m["role"] == "user":
                self.out(("user", "› " + (m.get("content") or "")[:2000] + "\n"))
            else:
                for t in m.get("tools") or []:
                    self.out(("tool", f"  ● {t.get('name')}"), ("result", f"  {t.get('summary') or ''}\n"))
                self.out(("assistant", (m.get("content") or "").strip() + "\n\n"))
        self.ui.refresh()

    # « @fichier » : le serveur joint le texte des fichiers du dossier (modes.expand) ; ici, seulement les images, PDF, documents
    def expand(self, text: str) -> tuple[str, list[dict]]:
        atts = []
        if not self.client.is_local():
            return text, atts
        for m in re.finditer(r'(?<![\w.@])@(?:"([^"]+)"|(\S+))', text):
            raw = (m.group(1) or m.group(2)).rstrip(",;:!?)")
            p = Path(raw).expanduser()
            p = p if p.is_absolute() else self.root / p
            if p.is_file() and p.suffix.lower() in UPLOAD_EXT:
                try:
                    atts.append(self.client.upload(p))
                    self.say(f"@ {p.name} (pièce jointe)")
                except ApiError as e:
                    self.say(f"@ {p.name} : {e}", "warn")
        return text, atts

    # envoi d'un message et affichage du flux
    def send(self, text: str) -> bool:
        self.cancelled, self.failed, self.answer, self.tools = False, False, "", []
        content, atts = self.expand(text)
        if self.prefix and not text.lstrip().startswith(("!", "/")):  # « !commande », /plan, /tests : gardés en tête du message
            content = "\n\n".join(self.prefix + [content]); self.prefix = []
        body = {"conversationId": self.conv_id, "content": content, "attachments": atts, "settings": self.settings()}
        self.busy = True
        self.ui.refresh()
        in_reason = False
        try:
            self.client.ensure(self.say)
            for ev in self.client.chat(body, lambda: self.cancelled):
                t = ev.get("type")
                if t != "reasoning" and in_reason:
                    self.ui.delta("\n", "reasoning"); in_reason = False
                if t == "conversation":
                    self.conv_id = ev["id"]; self.title = ev.get("title") or self.title
                elif t == "task":
                    self.task_id = ev.get("id")
                elif t == "title":
                    self.title = ev.get("title") or self.title; self.ui.refresh()
                elif t == "delta":
                    self.answer += ev["text"]
                    self.ui.delta(ev["text"], "assistant")
                elif t == "reasoning":
                    if not in_reason:
                        self.ui.delta("⋯ ", "reasoning"); in_reason = True
                    self.ui.delta(ev["text"], "reasoning")
                elif t == "replace":
                    self.answer = ev["text"]
                    self.ui.replace(ev["text"])
                elif t == "round":
                    if self.answer and not self.answer.endswith("\n"):
                        self.answer += "\n"; self.ui.delta("\n", "assistant")
                elif t == "tool_start":
                    label, detail = tool_label(ev.get("name", ""), ev.get("args") or {})
                    self.out(("", "\n" if self.answer and not self.answer.endswith("\n") else ""), ("tool", f"● {label} "), ("tool.arg", detail + "\n"))
                elif t == "tool_end":
                    self._tool_end(ev)
                elif t == "approval":
                    self._approval(ev)
                elif t == "model":
                    if ev.get("id"):
                        self.model_name = ev["id"]; self.ui.refresh()
                elif t == "error":
                    self.failed = True
                    self.say(f"✖ {ev.get('error')}", "error")
                elif t == "done":
                    tm = ev.get("timings") or {}
                    if not self.answer.endswith("\n"):
                        self.ui.delta("\n", "assistant")
                    if tm.get("predicted_per_second"):
                        self.say(f"  {tm.get('predicted_n') or '?'} tokens · {tm['predicted_per_second']:.1f} tok/s")
        except ApiError as e:
            self.failed = True
            self.say(f"✖ {e}", "error")
        except (httpx.HTTPError, RuntimeError, ValueError) as e:
            if not self.cancelled:
                self.failed = True
                self.say(f"✖ Connexion au serveur interrompue : {e}", "error")
        finally:
            self.busy = False
            self.task_id = None
            if self.cancelled:
                self.say("\n⏹ Réponse interrompue (la partie déjà écrite est gardée).", "warn")
            self.ui.refresh()
        return not self.failed

    def _tool_end(self, ev: dict) -> None:
        self.tools.append({k: ev.get(k) for k in ("name", "summary", "exitCode", "refused")})
        style = "warn" if ev.get("refused") else "result"
        self.out((style, f"  ⎿ {ev.get('summary') or 'fait'}\n"))
        if ev.get("refused"):
            self.refused += 1
        ch = ev.get("change")
        if ch:
            self.changes.append({**ch, "conv": self.conv_id, "undone": False})
            if ch.get("diff"):
                self.out(*diff_frags(ch["diff"], 40))
        if ev.get("name") == "run_command" and ev.get("stdout"):
            lines = ev["stdout"].rstrip().splitlines()
            for ln in lines[-12:]:
                self.out(("dim", "    " + ln + "\n"))

    def _approval(self, ev: dict) -> None:
        pv = ev.get("preview") or {}
        name = ev.get("name", "")
        self.out(("ask", "  ? " + (tr("Autoriser ?") + " " if LANG != "fr" else "Autoriser ") + {"write_file": "l'écriture de", "edit_file": "la modification de", "run_command": "la commande",
                                             "delete_path": "la mise à la corbeille de", "move_path": "le déplacement"}.get(name, name) + " "),
                 ("tool.arg", str(pv.get("target") or "") + "\n"))
        if pv.get("error"):
            self.out(("warn", f"    {pv['error']}\n"))
        if pv.get("diff"):
            self.out(*diff_frags(pv["diff"], 60))
        if pv.get("prompt"):
            self.out(("dim", f"    {pv['prompt']}\n"))
        ok, always = self.ui.ask(ev)
        self.client.approve(ev["id"], ok, always)
        self.out(("ok" if ok else "warn", tr("    ✔ autorisé") + (tr(" (et la suite de cette réponse)") if always else "") + "\n" if ok else tr("    ✖ refusé\n")))


# ── Interface ligne à ligne (repli, et terminaux sans plein écran) ───────────
class LineUI:
    def __init__(self, color: bool = True, stream=None, approve: str | None = None):
        self.color = color
        self.stream = stream or sys.stdout
        self.approve_mode = approve   # None : demander ; "no" : refuser (mode non interactif) ; "yes" : accepter
        self.session: Session | None = None

    def emit(self, frags):
        self.stream.write(ansi(frags, self.color)); self.stream.flush()

    def delta(self, text, style="assistant"):
        self.emit([(style, text)])

    def replace(self, text):
        pass  # texte déjà affiché : rien à refaire en ligne à ligne

    def refresh(self):
        pass

    def clear(self):
        if self.color and self.stream.isatty():
            self.stream.write("\033[2J\033[H"); self.stream.flush()

    def ask(self, ev) -> tuple[bool, bool]:
        if self.approve_mode == "no":
            self.emit([("warn", "    (mode non interactif : refusé ; utilise --mode modifs ou --mode tout pour autoriser)\n")])
            return False, False
        if self.approve_mode == "yes":
            return True, False
        while True:
            self.emit([("ask", "    " + tr("[o] oui · [n] non · [t] toujours pour cette réponse › "))])
            try:
                a = input().strip().lower()
            except EOFError:
                return False, False
            if a in ("o", "oui", "y", "yes"):
                return True, False
            if a in ("t", "toujours", "a", "always"):
                return True, True
            if a in ("n", "non", "no", ""):
                return False, False


def enable_vt() -> None:
    """Couleurs ANSI dans l'ancienne console Windows (conhost) : active le traitement des séquences VT."""
    if not WIN:
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        for std in (-11, -12):  # sortie et erreur standard
            h = k.GetStdHandle(std)
            mode = ctypes.c_uint32()
            if k.GetConsoleMode(h, ctypes.byref(mode)):
                k.SetConsoleMode(h, mode.value | 0x0004)
    except (AttributeError, OSError):
        pass


def banner(s: Session, st: dict | None) -> list[tuple[str, str]]:
    m = ((st or {}).get("model") or {}).get("name")
    return [("title", "Seydam Code"), ("dim", f" · {s.root}\n"),
            ("dim", f"Mode : {MODES[s.policy]} · modèle : {m or '?'} · /aide pour les commandes\n\n")]


def run_lines(s: Session) -> int:
    ui = s.ui
    try:
        st = s.client.ensure(s.say)
    except ApiError as e:
        s.say(f"✖ {e}", "error"); return 1
    ui.emit(banner(s, st))
    if s.pending_resume:
        s.resume(s.pending_resume)
    while True:
        try:
            ui.emit([("user", "› ")])
            line = input()
        except EOFError:
            print(); return 0
        except KeyboardInterrupt:
            print(); return 0
        try:
            if s.handle(line) == "quit":
                return 0
        except KeyboardInterrupt:
            s.cancel()
            s.say("\n⏹ Réponse interrompue.", "warn")


def run_print(s: Session, prompt: str, as_json: bool) -> int:
    """`seydam code -p` : réponse sur stdout, outils et messages sur stderr ; code 1 en cas d'erreur, 2 si une action a été refusée."""
    if prompt == "-":
        prompt = sys.stdin.read()
    if not prompt.strip():
        print("Consigne vide.", file=sys.stderr); return 1
    try:
        s.client.ensure(lambda t: print(t, file=sys.stderr))
    except ApiError as e:
        print(f"✖ {e}", file=sys.stderr); return 1

    class PrintUI(LineUI):
        def emit(self, frags):
            sys.stderr.write(ansi(frags, self.color)); sys.stderr.flush()

        def delta(self, text, style="assistant"):
            if style == "reasoning":
                return
            if not as_json:
                sys.stdout.write(text); sys.stdout.flush()

    s.ui = PrintUI(color=sys.stderr.isatty(), approve="no")
    ok = s.send(prompt)
    if as_json:
        print(json.dumps({"ok": ok and not s.cancelled, "conversation": s.conv_id, "answer": s.answer.strip(),
                          "tools": s.tools, "changes": [{k: c.get(k) for k in ("id", "kind", "path")} for c in s.changes],
                          "refused": s.refused}, ensure_ascii=False))
    elif s.answer and not s.answer.endswith("\n"):
        print()
    if not ok:
        return 1
    return 2 if s.refused else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="seydam code", description="Seydam Code : assistant de code dans le terminal.")
    ap.add_argument("dossier", nargs="?", default=".", help="dossier du projet (par défaut : le dossier courant)")
    ap.add_argument("-p", "--print", dest="prompt", metavar="CONSIGNE", help="mode non interactif : affiche la réponse et sort (« - » : lit stdin)")
    ap.add_argument("--mode", default="demander", help="demander (défaut), modifs, tout, lecture")
    ap.add_argument("--modele", "--model", dest="model", help="impose un modèle installé (sinon choix automatique)")
    ap.add_argument("-c", "--continuer", action="store_true", help="reprend la dernière conversation de ce dossier")
    ap.add_argument("--reprendre", metavar="ID", help="reprend la conversation indiquée")
    ap.add_argument("--serveur", "--server", dest="serveur", help="adresse d'un serveur Seydam (défaut : celui de cet ordinateur, ou SEYDAM_URL)")
    ap.add_argument("--cle", help="clé d'API pour un serveur avec comptes (ou variable SEYDAM_API_KEY)")
    ap.add_argument("--sans-demarrage", action="store_true", help="ne démarre pas Seydam s'il n'est pas lancé")
    ap.add_argument("--simple", action="store_true", help="interface ligne à ligne (sans plein écran)")
    ap.add_argument("--json", action="store_true", help="avec -p : résultat en JSON")
    ap.add_argument("--sans-couleur", action="store_true")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    policy = MODE_ALIASES.get(a.mode.lower())
    if not policy:
        print("Modes : demander, modifs, tout, lecture.", file=sys.stderr); return 1
    client = Client(a.serveur, a.cle)
    client.autostart = not a.sans_demarrage
    if client.is_local():
        from . import workspace
        try:
            root = workspace.validate_root(a.dossier)
        except workspace.WorkspaceError as e:
            print(f"✖ {e}", file=sys.stderr); return 1
    else:
        root = Path(a.dossier)  # serveur distant : chemin du dossier SUR le serveur
    color = not a.sans_couleur and not os.environ.get("NO_COLOR")
    if color:
        enable_vt()
    s = Session(client, root, policy, LineUI(color=color and sys.stdout.isatty()), model=a.model)
    try:
        if a.model:
            s.ui = LineUI(color=False, stream=sys.stderr)
            client.ensure(lambda t: print(t, file=sys.stderr))
            s.c_model(a.model)
            if s.model != a.model:
                return 1
        if a.continuer or a.reprendre:
            client.ensure(lambda t: print(t, file=sys.stderr))
            cid = a.reprendre
            if not cid:
                convs = [c for c in client.conversations() if same_path(c.get("workspace"), str(root))]
                cid = convs[0]["id"] if convs else None
            if cid:
                s.pending_resume = cid
                c = client.conversation(cid)  # vérifie l'accès dès maintenant
                s.conv_id, s.title = cid, c.get("title", "")
                s.changes = [{**ch, "conv": cid} for m in c.get("messages") or [] for ch in m.get("changes") or []]
    except (ApiError, httpx.HTTPError) as e:
        print(f"✖ {e}", file=sys.stderr); return 1
    if a.prompt is not None:
        return run_print(s, a.prompt, a.json)
    s.ui = LineUI(color=color and sys.stdout.isatty())
    if not a.simple and sys.stdin.isatty() and sys.stdout.isatty():
        try:
            from .codeterm_tui import run_tui
        except ImportError:
            s.say("(plein écran indisponible : installe prompt_toolkit — pip install -r requirements.txt ; interface simple)", "warn")
        else:
            return run_tui(s)
    return run_lines(s)


if __name__ == "__main__":
    sys.exit(main())
