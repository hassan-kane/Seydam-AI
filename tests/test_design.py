"""Espace Design : schéma strict, conversions toile ↔ SVG/HTML, lecture de la sortie du modèle, API avec le faux moteur."""
import base64
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from seydam import design as D  # noqa: E402
from test_server import MOCK, ROOT, SETUP, free_port  # noqa: E402


def sample():
    return {"name": "Boulangerie", "mode": "projet", "styles": {"colors": [{"id": "brand", "name": "Primaire", "value": "#F5A623"}],
                                                              "texts": [{"id": "h1", "name": "Titre", "fontFamily": "Poppins", "fontSize": 64, "fontWeight": 800}]},
            "frames": [{"id": "accueil", "name": "Accueil", "preset": "web", "children": [
                {"id": "bandeau", "type": "rect", "name": "Bandeau", "x": 0, "y": 0, "w": 1440, "h": 520, "fillStyle": "brand", "fill": "#000000"},
                {"id": "titre", "type": "text", "name": "Titre", "x": 120, "y": 140, "w": 640, "text": "Le bon pain du quartier", "textStyle": "h1"},
                {"id": "sous", "type": "text", "x": 120, "y": 330, "w": 560, "text": "Levain naturel & farines locales", "fontSize": 20},
                {"id": "btn", "type": "rect", "name": "Bouton", "x": 120, "y": 410, "w": 220, "h": 56, "fill": "#1b1a2e", "radius": 28},
                {"id": "btnt", "type": "text", "x": 120, "y": 426, "w": 220, "text": "Commander", "fontSize": 18, "fill": "#ffffff", "align": "center"},
                {"id": "photo", "type": "image", "x": 860, "y": 80, "w": 460, "h": 360, "radius": 24, "alt": "Pains"},
                {"id": "ic", "type": "icon", "icon": "wheat", "x": 120, "y": 620, "w": 40, "h": 40, "color": "#9a5a00"},
                {"id": "grp", "type": "group", "name": "Horaires", "children": [
                    {"id": "g1", "type": "ellipse", "x": 600, "y": 600, "w": 80, "h": 80, "fill": "#fdf1da"},
                    {"id": "g2", "type": "text", "x": 700, "y": 620, "w": 300, "text": "Ouvert dès 6 h", "fontSize": 22, "fontWeight": "bold"}]},
                {"id": "logo", "type": "path", "d": "M0 0 L100 0 L50 80 Z", "vw": 100, "vh": 80, "x": 1200, "y": 600, "w": 100, "h": 80, "fill": "#1b1a2e"},
            ]}]}


# ── Schéma ────────────────────────────────────────────────────────────────────
def test_valid_document_passes_strict_check():
    doc = D.check(sample())
    f = doc["frames"][0]
    assert (f["w"], f["h"]) == (1440, 1024) and f["preset"] == "web"
    grp = next(n for n in f["children"] if n["id"] == "grp")
    assert (grp["x"], grp["y"], grp["w"], grp["h"]) == (600, 600, 400, 80)  # boîte du groupe recalculée
    assert next(n for n in D.walk(f["children"]) if n["id"] == "g2")["fontWeight"] == 700
    assert D.check(doc) == doc  # idempotent


def test_invalid_values_are_reported_and_repaired():
    bad = {"frames": [{"w": 800, "h": 600, "children": [
        {"type": "rectangle", "w": 10, "h": 10}, {"type": "blob"}, {"type": "rect", "w": "abc", "h": 5, "fill": "javascript:alert(1)"},
        {"type": "text", "text": "x", "fontFamily": "Comic Sans", "fontSize": 99999}, {"type": "image", "w": 5, "h": 5, "src": "https://exemple.com/a.png"},
        {"type": "path", "d": "M0 0 <script>", "w": 1, "h": 1}, "pas un objet"]}], "frames_extra": 1}
    with pytest.raises(D.DesignError):
        D.check(bad)
    doc, issues = D.validate(bad)
    kids = doc["frames"][0]["children"]
    assert [k["type"] for k in kids] == ["rect", "rect", "text", "image"]
    assert kids[1]["w"] == 100 and "fill" not in kids[1]
    assert kids[2]["fontFamily"] == "Inter" and kids[2]["fontSize"] == 2000
    assert "src" not in kids[3]
    joined = " | ".join(issues)
    for frag in ("corrigé en « rect »", "inconnu « blob »", "n'est pas un nombre", "couleur", "Comic Sans", "source d'image refusée", "tracé"):
        assert frag in joined
    with pytest.raises(D.DesignError):
        D.validate(["pas", "un", "document"])


def test_ids_are_unique_and_instances_need_a_component():
    doc, _ = D.validate({"components": [{"id": "carte", "name": "Carte", "children": [{"type": "rect", "w": 200, "h": 100}]}],
                         "frames": [{"w": 500, "h": 500, "children": [{"id": "a", "type": "rect", "w": 1, "h": 1}, {"id": "a", "type": "rect", "w": 1, "h": 1},
                                                                      {"type": "instance", "ref": "carte", "x": 10, "y": 10, "w": 400, "h": 200},
                                                                      {"type": "instance", "ref": "absent", "w": 1, "h": 1}]}]})
    kids = doc["frames"][0]["children"]
    assert len({k["id"] for k in kids}) == 3 and kids[2]["type"] == "instance"
    g = D.expand_instance(kids[2], doc)
    assert g["children"][0]["w"] == 400 and g["children"][0]["h"] == 200


def test_text_wrap_matches_box_width():
    n = {"text": "Le bon pain du quartier, cuit chaque matin au feu de bois", "w": 300, "fontSize": 24, "fontFamily": "Inter", "fontWeight": 400}
    lines = D.wrap(n)
    assert len(lines) > 1 and all(D.text_width(line, 24) <= 300.5 * 1.04 + 1 for line in lines[:-1])
    assert D.wrap({**n, "text": "a\nb"}) == ["a", "b"]


# ── Conversions ───────────────────────────────────────────────────────────────
def test_svg_export_is_valid_and_complete():
    doc = D.check(sample())
    svg = D.to_svg(doc)
    root = ET.fromstring(svg)
    assert root.get("width") == "1440" and root.get("viewBox") == "0 0 1440 1024"
    assert "#f5a623" in svg.lower()  # style de couleur appliqué à la place du noir
    assert "Le bon pain" in svg and "Ouvert dès 6 h" in svg and svg.count("<tspan") >= 5  # titre coupé sur plusieurs lignes
    assert "@font-face" in svg and "Poppins" in svg  # police embarquée (style de texte « Titre »)
    assert 'data-id="photo"' in svg and 'viewBox="0 0 100 80"' in svg
    with pytest.raises(D.DesignError):
        D.to_svg(doc, "inconnu")


def test_svg_roundtrip_keeps_geometry_and_text():
    doc = D.check(sample())
    fr = D.svg_to_frame(D.to_svg(doc, embed_fonts=False))
    back = D.validate({"frames": [fr]})[0]["frames"][0]
    assert (back["w"], back["h"]) == (1440, 1024)
    flat = list(D.walk(back["children"]))
    rect = next(n for n in flat if n["type"] == "rect" and n["w"] == 220)
    assert (rect["x"], rect["y"], rect.get("radius")) == (120, 410, 28)
    texts = {n["text"].replace("\n", " "): n for n in flat if n["type"] == "text"}
    assert "Le bon pain du quartier" in texts and abs(texts["Le bon pain du quartier"]["y"] - 140) < 1
    assert any(n["type"] == "ellipse" and n["w"] == 80 for n in flat)
    assert any(n["type"] == "path" for n in flat)


def test_svg_import_from_model_style_svg():
    fr = D.svg_to_frame('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200" width="800" height="400"><rect width="100%" height="100%" fill="#112233"/>'
                        '<g transform="translate(10 20)"><circle cx="50" cy="50" r="40" fill="red"/><polygon points="0,0 20,0 10,20" fill="#00ff00"/></g>'
                        '<text x="200" y="150" font-size="24" text-anchor="middle">Bonjour</text></svg>')
    assert fr["fill"] == "#112233" and (fr["w"], fr["h"]) == (800, 400)
    doc = D.check({"frames": [fr]})
    g = doc["frames"][0]["children"][0]
    assert g["type"] == "group"
    circle = g["children"][0]
    assert (circle["x"], circle["y"], circle["w"]) == (40, 60, 160)  # translation puis échelle × 2
    t = doc["frames"][0]["children"][1]
    assert t["text"] == "Bonjour" and t["fontSize"] == 48 and t["align"] == "center"


def test_to_code_is_responsive_and_structured():
    doc = D.check(sample())
    res = D.to_code(doc)
    html, css = res["files"]["boulangerie.html"], res["files"]["boulangerie.css"]
    assert html.startswith("<!DOCTYPE html>") and 'name="viewport"' in html and 'href="boulangerie.css"' in html
    assert '<h1 class="titre"' in html and '<a class="bouton" href="#"' in html and ">Commander</a>" in html
    assert 'class="colonne"' in html  # titre, texte et bouton empilés à côté de la photo
    assert "@media (max-width: 720px)" in css and "flex-direction: column" in css and "clamp(" in css
    assert "--primaire: #f5a623" in css and "var(--primaire)" in css
    assert "fonts/Poppins-ExtraBold.woff2" in res["files"]
    assert "Levain naturel &amp; farines locales" in html


def test_html_import_static_layout():
    html = """<html><head><title>Ma page</title><style>body{background:#fbf6ea}.hero{background:#f5a623;padding:48px}
    .cta{background:#1b1a2e;color:#fff;padding:12px 24px;border-radius:24px}.row{display:flex;gap:24px}</style></head>
    <body><section class="hero"><h1>Bienvenue</h1><p>Du pain tous les jours.</p><a class="cta" href="#">Commander</a></section>
    <div class="row"><div><h3>Levain</h3></div><div><h3>Farine</h3></div></div><img src="img/pain.jpg" width="300" height="200" alt="pain"></body></html>"""
    fr = D.html_to_frame(html, 1200)
    doc = D.check({"frames": [fr]})
    f = doc["frames"][0]
    assert f["name"] == "Ma page" and f["fill"] == "#fbf6ea" and f["w"] == 1200
    by_text = {n.get("text"): n for n in f["children"] if n["type"] == "text"}
    assert by_text["Bienvenue"]["fontSize"] == 40 and by_text["Bienvenue"]["x"] == 48
    assert by_text["Commander"]["fill"] == "#ffffff"
    assert by_text["Farine"]["x"] > by_text["Levain"]["x"] + 400  # rangée flex : côte à côte
    assert by_text["Levain"]["y"] > by_text["Commander"]["y"]
    img = next(n for n in f["children"] if n["type"] == "image")
    assert img["src"] == "img/pain.jpg" and (img["w"], img["h"]) == (300, 200)


def test_parse_output_variants_and_retry():
    ok = '{"message":"ok","frames":[{"w":100,"h":100,"children":[{"type":"rect","w":10,"h":10}]}]}'
    assert D.parse_output("Voici le design :\n```json\n" + ok.replace("}]}]}", "},]},]}") + "\n```")["message"] == "ok"
    assert D.parse_output("<think>je réfléchis {</think>" + ok)["frames"][0]["w"] == 100
    cut = D.parse_output(ok[:-12])  # sortie tronquée : refermée proprement
    assert cut["frames"][0]["children"][0]["type"] == "rect"
    assert D.parse_output('[{"type":"text","text":"a"}]')["nodes"][0]["text"] == "a"
    assert D.parse_output("<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'><rect width='5' height='5'/></svg>")["frames"]
    with pytest.raises(D.DesignError):
        D.parse_output("Désolé, je ne peux pas.")
    calls = []
    res, issues, tries = D.ask(0, "x", call=lambda m: calls.append(m) or ("rien" if len(calls) == 1 else ok))
    assert tries == 2 and "ERREUR DE FORMAT" in calls[1][-1]["content"]
    with pytest.raises(D.DesignError, match="La toile n'a pas été modifiée"):
        D.ask(0, "x", call=lambda m: "toujours rien")


def test_merge_edit_by_id_and_assets_preserved():
    doc = D.check(sample())
    doc["frames"][0]["children"][5]["src"] = "data:image/png;base64,iVBORw0KGgo="
    assets = {}
    text, scope = D.edit_prompt(doc, "passe le titre en gras", ["titre"], assets)
    assert scope == "selection" and '"id":"titre"' in text
    text, scope = D.edit_prompt(doc, "plus aéré", [], assets)
    assert scope == "doc" and "data:image" not in text and "asset:photo" in text
    res = json.loads(text.split("```json\n")[1].split("\n```")[0])
    res["frames"][0]["children"][1]["y"] = 200
    res = D.restore_assets(res, assets)
    new, changed = D.merge(doc, res)
    assert next(n for n in new["frames"][0]["children"] if n["id"] == "titre")["y"] == 200
    assert next(n for n in new["frames"][0]["children"] if n["id"] == "photo")["src"].startswith("data:image/png")
    new2, changed2 = D.merge(new, {"nodes": [{"id": "titre", "type": "text", "x": 120, "y": 140, "w": 640, "text": "Nouveau", "fontWeight": 700},
                                             {"type": "text", "text": "Ajouté", "x": 0, "y": 0}], "delete": ["sous"]}, ["titre"])
    ids = [n["id"] for n in new2["frames"][0]["children"]]
    assert "sous" not in ids and "titre" in changed2 and len(changed2) == 2
    assert new2["frames"][0]["children"][ids.index("titre") + 1]["text"] == "Ajouté"


# ── API (vrai serveur, faux moteur) ───────────────────────────────────────────
@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    notes = tmp_path_factory.mktemp("notes")
    model = home / "m.gguf"
    model.write_bytes(b"GGUF")
    port, eport = free_port(), free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    subprocess.run([sys.executable, "-c", SETUP, str(MOCK), str(model), str(port), str(eport), str(notes)], cwd=ROOT, env=env, check=True)
    log = open(home / "serve.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-c", f"from seydam.server import serve; serve(port={port}, open_browser=False)"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(f"{base}/api/status", timeout=2).json()["status"] == "ready":
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.5)
    else:
        proc.kill()
        pytest.fail("serveur non prêt : " + (home / "serve.log").read_text(encoding="utf-8", errors="replace")[-2000:])
    proj = tmp_path_factory.mktemp("projet")
    r = httpx.post(f"{base}/api/studio/create", json={"path": str(proj), "name": "Fournil", "type": "web", "level": "debutant", "idea": "Site d'une boulangerie"})
    assert r.status_code == 200, r.text
    yield {"base": base, "proj": proj}
    proc.kill()
    proc.wait(10)
    log.close()


def post(srv, url, **json_):
    return httpx.post(srv["base"] + url, json={"path": str(srv["proj"]), **json_}, timeout=60)


def test_api_meta(srv):
    m = httpx.get(srv["base"] + "/api/design/meta").json()
    assert {p["id"] for p in m["presets"]} >= {"web", "mobile", "diapo", "affiche", "carte", "post", "story"}
    assert len(m["widths"]) == 95 and "Inter" in m["fonts"] and "home" in m["icons"]


def test_api_create_generate_edit_versions(srv):
    r = post(srv, "/api/design/create", name="Page d'accueil", preset="web", mode="projet")
    assert r.status_code == 200, r.text
    file, doc = r.json()["file"], r.json()["doc"]
    assert file == "design/page-d-accueil.design.json" and (srv["proj"] / file).exists() and doc["mode"] == "projet"
    lst = post(srv, "/api/design/list").json()
    assert lst["designs"][0]["file"] == file and lst["codeDir"] == "maquettes"
    # consigne → la toile vide est remplie
    r = post(srv, "/api/design/ai", file=file, doc=doc, action="generate", prompt="une page d'accueil pour une boulangerie")
    assert r.status_code == 200, r.text
    g = r.json()
    f = g["doc"]["frames"][0]
    assert f["id"] == doc["frames"][0]["id"] and len(f["children"]) == 6 and g["message"] and g["tries"] == 1
    assert next(n for n in f["children"] if n.get("name") == "Titre")["text"].startswith("une page d'accueil")
    # piste (mode projet) : proposée sans toucher la toile
    p = post(srv, "/api/design/ai", file=file, doc=g["doc"], action="piste", prompt="boulangerie", direction=D.DIRECTIONS[0][1], name="Sobre").json()
    assert p["piste"]["name"] == "Sobre" and p["piste"]["frames"][0]["preset"] == "web" and "doc" not in p
    # retouche de la sélection : le titre passe en gras, rien d'autre ne bouge
    title = next(n for n in f["children"] if n.get("name") == "Titre")
    e = post(srv, "/api/design/ai", file=file, doc=g["doc"], action="edit", prompt="passe le titre en gras", selection=[title["id"]]).json()
    assert e["scope"] == "selection" and e["changed"] == [title["id"]]
    t2 = next(n for n in e["doc"]["frames"][0]["children"] if n["id"] == title["id"])
    assert t2["fontWeight"] == 700 and len(e["doc"]["frames"][0]["children"]) == 6
    # retouche de toute la toile : « plus aéré »
    a = post(srv, "/api/design/ai", file=file, doc=e["doc"], action="edit", prompt="plus aéré").json()
    icon_before = next(n for n in e["doc"]["frames"][0]["children"] if n["type"] == "icon")
    icon_after = next(n for n in a["doc"]["frames"][0]["children"] if n["type"] == "icon")
    assert a["scope"] == "doc" and icon_after["y"] > icon_before["y"] and icon_after["id"] == icon_before["id"]
    # enregistrement avec version, historique et retour en arrière
    s = post(srv, "/api/design/save", file=file, doc=a["doc"], version="IA : plus aéré").json()
    assert s["ok"] and s["version"]["label"] == "IA : plus aéré"
    vs = post(srv, "/api/design/versions", file=file).json()["versions"]
    assert [v["label"] for v in vs][:2] == ["IA : plus aéré", "Création"]
    back = post(srv, "/api/design/restore", file=file, id=vs[1]["id"]).json()
    assert back["doc"]["frames"][0]["children"] == [] and back["versions"][0]["label"].startswith("Retour à : Création")
    saved = json.loads((srv["proj"] / file).read_text(encoding="utf-8"))
    assert saved["frames"][0]["children"] == []


def test_api_invalid_output_is_recovered_or_refused(srv):
    doc = D.new_doc("x", "post")
    r = post(srv, "/api/design/ai", doc=doc, action="generate", prompt="un design cassé")  # 1re réponse sans JSON, la 2e est bonne
    assert r.status_code == 200 and r.json()["tries"] == 2
    svg = post(srv, "/api/design/ai", doc=D.new_doc("x", "logo"), action="generate", prompt="un logo en SVG").json()
    kids = svg["doc"]["frames"][0]["children"]
    assert svg["doc"]["frames"][0]["fill"] == "#fbf6ea" and {k["type"] for k in kids} == {"ellipse", "text"}
    bad = post(srv, "/api/design/save", file="design/../../evil.design.json", doc=doc)
    assert bad.status_code == 400
    assert post(srv, "/api/design/ai", doc=doc, prompt="").status_code == 400


def test_api_code_import_export(srv):
    doc = D.check(sample())
    r = post(srv, "/api/design/code", doc=doc, dir="maquettes")
    assert r.status_code == 200, r.text
    res = r.json()
    assert "maquettes/boulangerie.html" in res["files"] and "maquettes/boulangerie.css" in res["files"]
    page = httpx.get(res["pages"][0]["url"], timeout=10)
    assert page.status_code == 200 and "Le bon pain du quartier" in page.text
    imp = post(srv, "/api/design/import-code", file="maquettes/boulangerie.html").json()
    texts = [n.get("text") for n in D.walk(imp["frame"]["children"]) if n["type"] == "text"]
    assert "Le bon pain du quartier" in texts and "Commander" in texts and imp["base"].endswith("/maquettes/")
    assert post(srv, "/api/design/import-code", file="../secret.html").status_code == 400
    svg = httpx.post(srv["base"] + "/api/design/svg", json={"doc": doc}).json()["svg"]
    assert svg.startswith("<svg")
    ex = post(srv, "/api/design/export-save", name="Accueil", ext="svg", data=base64.b64encode(svg.encode()).decode()).json()
    assert ex["file"] == "exports/accueil.svg" and (srv["proj"] / "exports" / "accueil.svg").read_text(encoding="utf-8") == svg
    (srv["proj"] / "img").mkdir(exist_ok=True)
    (srv["proj"] / "img" / "p.png").write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
    assert post(srv, "/api/design/asset", file="img/p.png").json()["src"].startswith("data:image/png;base64,")


# ── Designs autonomes (hors projet) et liaison à un projet ────────────────────
def test_api_standalone_design_lifecycle(srv, tmp_path_factory):
    base = srv["base"]
    r = httpx.post(base + "/api/design/solo/create", json={"name": "Affiche du concert", "preset": "affiche", "mode": "libre"}, timeout=30)
    assert r.status_code == 200, r.text
    sid, file, doc = r.json()["id"], r.json()["file"], r.json()["doc"]
    assert file == "design/affiche-du-concert.design.json" and r.json()["solo"]["project"] is None and doc["frames"][0]["preset"] == "affiche"
    lst = httpx.post(base + "/api/design/solo/list", json={}).json()["designs"]
    assert [d["id"] for d in lst] == [sid] and lst[0]["mode"] == "libre"
    # la toile, l'IA et les versions marchent sans projet
    sp = lambda url, **j: httpx.post(base + url, json={"design": sid, **j}, timeout=60)  # noqa: E731
    g = sp("/api/design/ai", file=file, doc=doc, action="generate", prompt="une affiche de concert").json()
    assert g["doc"]["frames"][0]["children"]
    s = sp("/api/design/save", file=file, doc=g["doc"], version="IA : affiche").json()
    assert s["ok"] and [v["label"] for v in sp("/api/design/versions", file=file).json()["versions"]] == ["IA : affiche", "Création"]
    ld = sp("/api/design/load", file=file).json()
    assert ld["doc"]["frames"][0]["children"] and ld["solo"]["id"] == sid
    # export sans projet : dans le dossier du design ; code : il faut d'abord lier un projet
    ex = sp("/api/design/export-save", name="Affiche", ext="svg", data=base64.b64encode(b"<svg/>").decode()).json()
    assert Path(ex["file"]).is_file() and Path(ex["file"]).parent.parent.name == sid
    assert sp("/api/design/code", file=file, doc=g["doc"], dir="maquettes").status_code == 400
    assert sp("/api/design/solo/meta", mode="projet").json()["solo"]["mode"] == "projet"
    # pas de chemin hors du dossier du design, pas d'identifiant fabriqué
    assert sp("/api/design/save", file="design/../../x.design.json", doc=doc).status_code == 400
    assert httpx.post(base + "/api/design/load", json={"design": "../../etc", "file": file}).status_code == 400
    assert httpx.post(base + "/api/design/load", json={"design": "0123456789", "file": file}).status_code == 404
    # liaison au projet : il le voit dans son onglet Design, « Transformer en code » écrit chez lui
    assert sp("/api/design/solo/link", project=str(tmp_path_factory.mktemp("pasunprojet"))).status_code == 404
    lk = sp("/api/design/solo/link", project=str(srv["proj"])).json()["solo"]
    assert lk["projectName"] == "Fournil" and not lk["broken"]
    pl = post(srv, "/api/design/list").json()
    assert [d["id"] for d in pl["linked"]] == [sid] and all(d.get("file") != file for d in pl["designs"])
    code = sp("/api/design/code", file=file, doc=g["doc"], dir="front").json()
    assert "front/affiche-du-concert.html" in code["files"] and (srv["proj"] / "front" / "affiche-du-concert.html").exists()
    assert sp("/api/design/load", file=file).json()["doc"]["code"]["file"] == "front/affiche-du-concert.html"  # retenu dans le design
    assert "front/affiche-du-concert.html" in sp("/api/design/list").json()["html"]
    assert sp("/api/design/import-code", file="front/affiche-du-concert.html").status_code == 200
    assert sp("/api/design/export-save", name="A", ext="svg", data=base64.b64encode(b"<svg/>").decode()).json()["file"] == "exports/a.svg"
    # délier : le projet ne le voit plus, le design reste intact
    assert sp("/api/design/solo/link", project="").json()["solo"]["project"] is None
    assert post(srv, "/api/design/list").json()["linked"] == []
    assert sp("/api/design/load", file=file).status_code == 200
    # lier en créant le projet dans un dossier vide
    newp = tmp_path_factory.mktemp("front")
    nl = sp("/api/design/solo/link", project=str(newp), create=True, name="Site du concert").json()["solo"]
    assert nl["projectName"] == "Site du concert" and (newp / ".seydam" / "projet.json").exists()
    # corbeille
    assert sp("/api/design/solo/delete").json()["ok"]
    assert httpx.post(base + "/api/design/solo/list", json={}).json()["designs"] == []


def test_format_laisse_a_seydam():
    from seydam import design
    doc = design.new_doc("Essai", design.AUTO)
    assert doc["frames"][0]["preset"] == "auto" and (doc["frames"][0]["w"], doc["frames"][0]["name"]) == (1440, "Cadre")
    assert design.validate(doc)[0]["frames"][0]["preset"] == "auto"                       # gardé à l'enregistrement
    vus = []
    assert design.choisir_format(0, "une affiche de concert", lambda m: vus.append(m) or '{"format": "affiche"}')["id"] == "affiche"
    assert "une affiche de concert" in vus[0][0]["content"] and "story" in vus[0][0]["content"]
    for illisible in ("", None, "je ne sais pas", '{"format": "inconnu"}'):
        assert design.choisir_format(0, "x", lambda m, r=illisible: r)["id"] == "web"
