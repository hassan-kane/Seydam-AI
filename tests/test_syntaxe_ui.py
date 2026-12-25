"""Chaque script de l'interface se lit sans erreur : une parenthèse oubliée fait disparaître tout un écran, sans bruit."""
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

UI = Path(__file__).parent.parent / "seydam" / "ui"


@pytest.mark.skipif(not shutil.which("node"), reason="Node absent")
def test_scripts_sans_erreur_de_syntaxe():
    def lire(p):
        r = subprocess.run([shutil.which("node"), "--check", str(p)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        return f"{p.name} : {r.stderr[:400]}" if r.returncode else ""
    fs = sorted(UI.glob("*.js"))
    assert len(fs) > 40
    with ThreadPoolExecutor(6) as ex:
        assert not [x for x in ex.map(lire, fs) if x]
