"""Seydam Code — interface plein écran (prompt_toolkit) : zone de conversation défilante, barre d'état, saisie multiligne
avec historique et complétion (commandes « / » et chemins après « @ »).

Touches : Entrée envoie · Alt+Entrée ou Ctrl+J : nouvelle ligne · Échap interrompt la réponse · PgPréc/PgSuiv défilent ·
o / n / t répondent à une demande d'accord · Ctrl+C interrompt, ou quitte quand rien n'est en cours · Ctrl+D quitte.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

from prompt_toolkit.application import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.data_structures import Point
from prompt_toolkit.filters import Condition
from prompt_toolkit.history import FileHistory, InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import HSplit, Layout, Window
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.processors import BeforeInput
from prompt_toolkit.styles import Style

from .codeterm import COMMANDS, MODES, SERVER_COMMANDS, Session, banner, tr

STYLE = Style.from_dict({
    "user": "bold ansicyan", "assistant": "", "reasoning": "#888888 italic", "tool": "bold ansimagenta", "tool.arg": "ansimagenta",
    "result": "#999999", "ok": "ansigreen", "warn": "ansiyellow", "error": "bold ansired", "dim": "#888888",
    "add": "ansigreen", "del": "ansired", "hunk": "ansicyan", "meta": "bold", "title": "bold #ff7a1a", "ask": "bold ansiyellow",
    "status": "reverse", "status.busy": "reverse ansiyellow", "status.ask": "reverse bold ansiyellow", "prompt": "bold #ff7a1a",
})


class _Completer(Completer):
    def __init__(self, root: Path):
        self.root = root
        self.cmds = [c.split(" ")[0] for c, _ in COMMANDS] + sorted(SERVER_COMMANDS)

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if text.startswith("/") and " " not in text:
            for c in self.cmds:
                if c.startswith(text):
                    yield Completion(c, start_position=-len(text))
            return
        word = text.split()[-1] if text.split() and not text.endswith(" ") else ""
        if word.startswith("@"):
            part = word[1:]
            base = self.root / os.path.dirname(part)
            prefix = os.path.basename(part)
            try:
                entries = sorted(base.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
            except OSError:
                return
            for e in entries[:200]:
                if e.name.startswith(prefix) and e.name not in (".git", "node_modules", "__pycache__"):
                    rel = os.path.join(os.path.dirname(part), e.name).replace("\\", "/") + ("/" if e.is_dir() else "")
                    yield Completion("@" + rel, start_position=-len(word), display=e.name + ("/" if e.is_dir() else ""))


class TUI:
    def __init__(self, s: Session):
        self.s = s
        self.frags: list[tuple[str, str]] = []
        self.lines = 0
        self.scroll = 0
        self.lock = threading.Lock()
        self.pending: dict | None = None   # demande d'accord en cours : {"event", "answer"}
        self.asst_start: int | None = None  # début du texte de la réponse en cours (pour « replace »)
        try:
            from .config import P
            P.home.mkdir(parents=True, exist_ok=True)
            hist = FileHistory(str(P.home / "code_history.txt"))
        except OSError:
            hist = InMemoryHistory()
        self.input = Buffer(multiline=True, history=hist, completer=_Completer(s.root), complete_while_typing=True)
        kb = self._keys()
        out = Window(FormattedTextControl(self._text, get_cursor_position=self._cursor, focusable=False, show_cursor=False),
                     wrap_lines=True)
        status = Window(FormattedTextControl(self._status), height=1, style="class:status")
        prompt = Window(BufferControl(self.input, input_processors=[BeforeInput("› ", style="class:prompt")]),
                        height=Dimension(min=1, max=10), wrap_lines=True, dont_extend_height=True)
        self.app = Application(layout=Layout(HSplit([out, status, prompt]), focused_element=prompt), key_bindings=kb,
                               style=STYLE, full_screen=True, mouse_support=False)
        self.app.ttimeoutlen = 0.05   # Échap seul réagit tout de suite
        self.app.timeoutlen = 0.3

    # ── interface attendue par Session ──
    def emit(self, frags):
        with self.lock:
            for st, t in frags:
                self.frags.append(("class:" + st if st else "", t))
                self.lines += t.count("\n")
            self.asst_start = None
        self.app.invalidate()

    def delta(self, text, style="assistant"):
        with self.lock:
            if style == "assistant" and self.asst_start is None:
                self.asst_start = len(self.frags)
            self.frags.append(("class:" + style, text))
            self.lines += text.count("\n")
        self.app.invalidate()

    def replace(self, text):
        with self.lock:
            if self.asst_start is None:
                return
            old = self.frags[self.asst_start:]
            self.lines -= sum(t.count("\n") for _, t in old)
            del self.frags[self.asst_start:]
            self.frags.append(("class:assistant", text))
            self.lines += text.count("\n")
        self.app.invalidate()

    def refresh(self):
        self.app.invalidate()

    def clear(self):
        with self.lock:
            self.frags, self.lines, self.scroll, self.asst_start = [], 0, 0, None
        self.app.invalidate()

    def ask(self, ev) -> tuple[bool, bool]:
        p = {"event": threading.Event(), "answer": (False, False)}
        self.pending = p
        self.app.invalidate()
        p["event"].wait()
        self.pending = None
        self.app.invalidate()
        return p["answer"]

    # ── rendu ──
    def _text(self):
        with self.lock:
            return list(self.frags)

    def _cursor(self):
        return Point(x=0, y=max(0, self.lines - self.scroll))

    def _status(self):
        s = self.s
        model = s.model_name or s.model or "auto"
        left = f" Seydam Code · {s.root.name} · {tr(MODES[s.policy])} · modèle : {model}" + (f" · {s.title}" if s.title else "")
        if self.pending:
            return [("class:status.ask", " Autoriser ?  o : oui · n : non · t : toujours pour cette réponse · Échap : refuser et interrompre ")]
        if s.busy:
            return [("class:status.busy", left + " · réponse en cours… Échap pour interrompre ")]
        hint = " · ↑ défilé (PgSuiv)" if self.scroll else ""
        return [("class:status", left + hint + " · /aide ")]

    # ── touches ──
    def _answer(self, ok: bool, always: bool = False):
        p = self.pending
        if p:
            p["answer"] = (ok, always)
            p["event"].set()

    def _keys(self) -> KeyBindings:
        kb = KeyBindings()
        asking = Condition(lambda: self.pending is not None)

        @kb.add("o", filter=asking, eager=True)
        @kb.add("y", filter=asking, eager=True)
        def _(e):
            self._answer(True)

        @kb.add("t", filter=asking, eager=True)
        @kb.add("a", filter=asking, eager=True)
        def _(e):
            self._answer(True, True)

        @kb.add("n", filter=asking, eager=True)
        def _(e):
            self._answer(False)

        @kb.add("escape")  # pas « eager » : Alt+Entrée arrive comme Échap puis Entrée
        def _(e):
            if self.pending:
                self._answer(False)
                self.s.cancel()
            elif self.s.busy:
                self.s.cancel()
            elif self.input.complete_state:
                self.input.cancel_completion()

        @kb.add("c-c")
        def _(e):
            if self.pending:
                self._answer(False); self.s.cancel()
            elif self.s.busy:
                self.s.cancel()
            elif self.input.text:
                self.input.reset()
            else:
                e.app.exit(result=0)

        @kb.add("c-d")
        def _(e):
            if not self.input.text and not self.s.busy:
                e.app.exit(result=0)

        @kb.add("enter", filter=~asking)
        def _(e):
            b = self.input
            if b.complete_state and b.complete_state.current_completion:
                b.apply_completion(b.complete_state.current_completion)
                return
            text = b.text
            if not text.strip():
                return
            if self.s.busy:
                self.emit([("warn", tr("Réponse en cours : attends la fin ou appuie sur Échap.") + "\n")])
                return
            b.append_to_history()
            b.reset()
            self.scroll = 0
            name = text.strip().split(" ")[0].lower()
            if name in ("/quitter", "/quit", "/exit", "/q"):
                e.app.exit(result=0)
                return
            if not text.startswith(("/", "!")):
                self.emit([("user", "› " + text.strip() + "\n")])
            elif text.startswith("!"):
                pass  # le serveur l'exécute et l'affiche (outil run_command)
            else:
                self.emit([("dim", text.strip() + "\n")])
            threading.Thread(target=self._run, args=(text,), daemon=True).start()

        @kb.add("escape", "enter", filter=~asking)
        @kb.add("c-j", filter=~asking)
        def _(e):
            self.input.insert_text("\n")

        @kb.add("pageup")
        def _(e):
            self.scroll = min(self.lines, self.scroll + 15)

        @kb.add("pagedown")
        def _(e):
            self.scroll = max(0, self.scroll - 15)

        @kb.add("<any>", filter=asking)
        def _(e):
            pass  # pendant une demande d'accord, les autres touches ne vont pas dans la saisie

        return kb

    def _run(self, text: str):
        try:
            if self.s.handle(text) == "quit" and self.app.loop:
                self.app.loop.call_soon_threadsafe(lambda: self.app.exit(result=0))
        except Exception as ex:  # noqa: BLE001 - une erreur ne doit pas fermer l'interface
            self.s.busy = False
            self.emit([("error", f"✖ {ex}\n")])

    def run(self) -> int:
        def start():
            try:
                st = self.s.client.ensure(self.s.say)
                self.emit(banner(self.s, st))
                if self.s.pending_resume:
                    self.s.resume(self.s.pending_resume)
            except Exception as ex:  # noqa: BLE001
                self.emit([("error", f"✖ {ex}\n"), ("dim", "Ctrl+D pour quitter.\n")])
        threading.Thread(target=start, daemon=True).start()
        try:
            return self.app.run() or 0
        finally:
            self.s.cancel()


def run_tui(s: Session) -> int:
    t = TUI(s)
    s.ui = t
    return t.run()
