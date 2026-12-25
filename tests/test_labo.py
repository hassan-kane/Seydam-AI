"""Laboratoire : installation vérifiée, protocole avec le bac à sable, limites, arrêt, outil des conversations.
Le vrai moteur se teste avec SEYDAM_LABO_ESSAI=<dossier Seydam où le laboratoire est installé>."""
import asyncio
import base64
import io
import os
import sys
import tarfile
import threading
import time
import zipfile
from pathlib import Path

import pytest

from seydam import agent, auth_web, config, errors, fonctions, labo

FAUX = r'''
import base64, json, sys, time
d = json.load(sys.stdin); dire = lambda **k: print(json.dumps(k), flush=True)
c = d["code"]
if c == "dors": time.sleep(30)
if c == "bavard":
    while True: dire(t="out", x="a" * 100000)
if c == "mort": sys.stderr.write("moteur cassé"); sys.exit(3)
if c == "gros":
    x = []
    for _ in range(30): x.append(bytearray(b"1" * 20_000_000))
    time.sleep(20)
dire(t="out", x=d["langue"]); dire(t="out", x=d["entree"]); dire(t="err", x="attention")
dire(t="table", cols=["a"], lignes=[[1], [2]], total=2); dire(t="latex", x="x^2")
dire(t="image", mime="image/svg+xml", data=base64.b64encode(b"<svg/>").decode())
for f in d["fichiers"]: dire(t="fichier", nom=f["nom"], data=f["data"])
print("bruit"); dire(t="inconnu"); dire(t="fin", ok=c != "faux")
'''


@pytest.fixture()
def lieu(monkeypatch, tmp_path):
    monkeypatch.setattr(config.P, "home", tmp_path)
    monkeypatch.setattr(labo, "prete", lambda l: l in ("python", "js"))
    (tmp_path / "labo").mkdir(); (tmp_path / "faux.py").write_text(FAUX, encoding="utf-8")
    monkeypatch.setattr(labo, "commande", lambda: ([getattr(sys, "_base_executable", sys.executable), str(tmp_path / "faux.py")], {**os.environ, "PYTHONIOENCODING": "utf-8"}))
    return tmp_path


def test_resultat_et_texte(lieu):
    r = labo.executer("py", "x", "salut", [{"nom": "../a.csv", "data": b"1"}])
    assert r["ok"] and r["arret"] is None and r["langue"] == "python"
    assert [e["t"] for e in r["elements"]] == ["out", "err", "table", "latex", "image", "fichier"]
    assert r["elements"][0]["x"] == "python\nsalut" and r["elements"][-1]["nom"] == "a.csv"
    t = labo.texte(r); assert "a\n1\n2" in t and "$$x^2$$" in t and "a.csv" in t
    assert not labo.executer("js", "faux")["ok"]


def test_limites(lieu, monkeypatch):
    t = time.time(); r = labo.executer("python", "dors", duree=1); assert r["arret"] == "temps" and time.time() - t < 8
    monkeypatch.setattr(labo, "MAX_SORTIE", 2_000_000); assert labo.executer("python", "bavard")["arret"] == "sortie"
    r = labo.executer("python", "mort"); assert r["arret"] == "panne" and "cassé" in labo.texte(r)
    monkeypatch.setattr(labo, "MAX_MEMOIRE", 300_000_000); assert labo.executer("python", "gros", duree=30)["arret"] == "memoire"
    fil = []; th = threading.Thread(target=lambda: fil.append(labo.executer("python", "dors", qui="awa"))); th.start()
    fin = time.time() + 5
    while "awa" not in labo._cours and time.time() < fin: time.sleep(.05)
    assert not labo.arreter("autre") and labo.arreter("awa"); th.join(8); assert fil[0]["arret"] == "demande" and not labo._cours


@pytest.mark.parametrize("langue,code,cle", [("cobol", "x", "labo.langue"), ("python", " ", "labo.vide"), ("r", "x", "labo.absent"), ("python", "x" * (labo.MAX_CODE + 1), "labo.volume")])
def test_refus(lieu, langue, code, cle):
    with pytest.raises(labo.LaboError) as e: labo.executer(langue, code)
    assert errors.classify(str(e.value))[0] == cle


def test_isolement_demande(monkeypatch, tmp_path):
    monkeypatch.setattr(config.P, "home", tmp_path); (tmp_path / "labo").mkdir()
    monkeypatch.setenv("SECRET_SEYDAM", "x")
    cmd, env = labo.commande()
    droits = [c for c in cmd if c.startswith("--allow")]
    assert len(droits) == 2 and droits[1] == "--allow-read=" + (tmp_path / "labo").resolve().as_posix().replace(",", ",,")   # ni réseau, ni écriture, ni programme
    assert droits[0].startswith("--allow-env=") and "--no-prompt" in cmd and "--no-remote" in cmd and "--no-npm" in cmd
    assert "SECRET_SEYDAM" not in env and "PATH" not in env


def test_archive_sans_sortie(tmp_path):
    a = tmp_path / "a.tgz"
    with tarfile.open(a, "w:gz") as t:
        for n in ("package/bon.js", "package/../../mauvais.js", "package/C:/mauvais.js"):
            i = tarfile.TarInfo(n); i.size = 1; t.addfile(i, io.BytesIO(b"1"))
        l = tarfile.TarInfo("package/lien"); l.type = tarfile.SYMTYPE; l.linkname = "/etc/passwd"; t.addfile(l)
    try: labo._extraire(a, tmp_path / "x" / "y")
    except labo.LaboError: pass
    assert not list(tmp_path.rglob("mauvais.js")) and not list(tmp_path.rglob("lien"))


def test_archive_nuget_sans_sortie(tmp_path):
    a = tmp_path / "a.nupkg"
    with zipfile.ZipFile(a, "w") as z:
        for n in ("lib/bon.dll", "lib/inutile.xml", "../mauvais.dll", "/mauvais.dll", "C:/mauvais.dll"): z.writestr(n, b"1")
    labo._extraire(a, tmp_path / "x" / "y", r"\.xml$")
    assert [p.name for p in (tmp_path / "x").rglob("*") if p.is_file()] == ["bon.dll"] and not list(tmp_path.rglob("mauvais.dll"))


@pytest.mark.skipif(not os.environ.get("SEYDAM_LABO_ESSAI"), reason="laboratoire non installé")
def test_csharp_erreurs_saisie_et_fichiers(monkeypatch):
    monkeypatch.setattr(config.P, "home", Path(os.environ["SEYDAM_LABO_ESSAI"]))
    r = labo.executer("c#", "var x = Console.ReadLine(); File.WriteAllText(\"r.txt\", x + File.ReadAllText(\"d.txt\"));", entree="Awa", fichiers=[{"nom": "d.txt", "data": b" 7"}])
    assert r["ok"] and [(e["nom"], base64.b64decode(e["data"])) for e in r["elements"] if e["t"] == "fichier"] == [("r.txt", b"Awa 7")]
    ligne = next(l for l in (Path(labo.__file__).parent / "ui" / "labo.js").read_text(encoding="utf-8").splitlines() if "'csharp', '" in l)   # l'exemple proposé à l'écran
    r = labo.executer("csharp", ligne.split("'csharp', '")[1].rsplit("']", 1)[0].replace("\\n", "\n")); assert r["ok"] and labo.texte(r).startswith("Bamako   39"), labo.texte(r)
    r = labo.executer("csharp", "int x = 1;\nint y = \"a\";"); assert not r["ok"] and "essai.cs(2,9): error CS0029" in labo.texte(r)
    r = labo.executer("csharp", "Console.WriteLine(1); throw new InvalidOperationException(\"boum\");"); assert not r["ok"] and "System.InvalidOperationException: boum" in labo.texte(r) and "http" not in labo.texte(r)
    r = labo.executer("csharp", 'try { int.Parse("a"); } catch { }\nfor (var i = 0; i < 700; i++) try { throw new Exception("n" + i); } catch { }\ntry { throw new ArgumentException("deux\\nlignes"); } finally { try { File.ReadAllText("rien"); } catch { } }')
    assert not r["ok"] and "System.ArgumentException: deux\nlignes" in labo.texte(r), labo.texte(r)


def test_droits_et_reglage():
    regle = lambda chemin: next(r for r in auth_web.RULES if chemin.startswith(r[0]))
    assert regle("/api/labo/installer")[3] == ("reglages.admin",) and regle("/api/labo/executer")[3] == ("chat.use",)
    assert fonctions.CHEMINS["labo"] == ("/api/labo",)


def test_outil_des_conversations(lieu):
    ctx = {"kits": set(), "sources": [], "files": {"d.csv": b"7"}, "owner": None}
    out, ev = asyncio.run(agent._run_tool("run_code", {"language": "python", "code": "x"}, ctx, {}))
    assert ev["summary"] == "Python · exécuté" and ev["language"] == "python" and "attention" in ev["stderr"]
    assert [o["kind"] for o in ev["outputs"]] == ["image", "file"] and "à recopier" in out
    out, ev = asyncio.run(agent._run_tool("run_code", {"language": "r", "code": "x"}, ctx, {})); assert out.startswith("Non exécuté")


VRAI = os.environ.get("SEYDAM_LABO_ESSAI")


@pytest.mark.skipif(not VRAI, reason="laboratoire non installé")
@pytest.mark.parametrize("langue,code,attendu", [
    ("python", "from sympy import *\nx=symbols('x')\nintegrate(x**2,x)", "frac{x^{3}}{3}"), ("sql", "select 6*7 as n;", "n\n42"), ("r", "print(sum(1:10))", "55"),
    ("c", "#include <stdio.h>\nint main(){puts(\"é\");}", "é"), ("cpp", "#include <iostream>\nint main(){std::cout<<6*7;}", "42"), ("js", "console.log(6*7)", "42"),
    ("ts", "const n:number=42; console.log(n)", "42"), ("ruby", "puts 6*7", "42"), ("lua", "print(6*7)", "42"), ("prolog", "a(42).\n?- a(X).", "X = 42"), ("smiles", "O eau", "H2O"),
    ("octave", "x=fzero(@(x) x^2-2,[0 2]); printf('%.4f',x)", "1.4142"), ("java", "public class A{public static void main(String[] a){System.out.println(6*7);}}", "42"),
    ("go", "package main\nimport \"fmt\"\nfunc main(){fmt.Println(6*7)}", "42"), ("rust", "fn main(){println!(\"{}\",6*7)}", "42"), ("php", "<?php echo mb_strtoupper('é'), 6*7;", "É42"), ("perl", "print 6*7;", "42"),
    ("csharp", "var n = int.Parse(\"42\"); Console.WriteLine(Enumerable.Range(1, n).Sum()); Console.Write($\"é{Math.Sqrt(2):F3}\");", "903\né1.414"),
    ("js", "try{Deno.readTextFileSync('/etc/hosts')}catch(e){console.log(e.name)}\ntry{await fetch('http://127.0.0.1:8099')}catch(e){console.log(e.name)}", "NotCapable\nNotCapable"),
    ("python", "import js\ntry:\n    js.Deno.readTextFileSync('/etc/hosts'); print('FUITE')\nexcept Exception as e: print('refus')", "refus")])
def test_vrai_moteur(monkeypatch, langue, code, attendu):
    monkeypatch.setattr(config.P, "home", Path(VRAI))
    r = labo.executer(langue, code); assert r["ok"] and attendu in labo.texte(r), labo.texte(r)


def test_retirer_garde_les_outils_partages(monkeypatch, tmp_path):
    monkeypatch.setattr(config.P, "home", tmp_path)
    labo.moteur().parent.mkdir(parents=True); labo.moteur().write_bytes(b"x")
    for k in ("c", "rust"):
        for nom, *_ in labo.PAQUETS[k]["archives"]:
            (labo.dossier() / nom).mkdir(exist_ok=True)
        (labo.dossier() / f"{k}.ok").write_text(labo._version(k), encoding="utf-8")
    labo.retirer("c")
    assert not (labo.dossier() / "c").exists() and (labo.dossier() / "wasi").exists() and labo.langues_pretes() == ["js", "ts", "rust"]
    labo.retirer("rust")
    assert not (labo.dossier() / "wasi").exists() and labo.langues_pretes() == ["js", "ts"]


def test_catalogue_complet():
    for k, p in labo.PAQUETS.items():
        assert p["licence"] and all(l in labo.LANGUES for l in p["langues"]) and all(len(a[2]) == 64 and a[3] > 1000 for a in p["archives"]), k
    assert all(labo.paquet(l) or l in ("js", "ts") for l in labo.LANGUES) and set(labo.ALIAS.values()) <= set(labo.LANGUES)
