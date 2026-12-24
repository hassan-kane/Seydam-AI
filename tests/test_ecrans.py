"""Design : plusieurs écrans en une demande, liens entre eux, pages exportées qui s'enchaînent."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from mock_llama import design_reply  # noqa: E402
from seydam import blocs as B, design as D, ecrans as E  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from seydam import config, server
    monkeypatch.setattr(config.P, "home", tmp_path / "home", raising=False)
    monkeypatch.setattr(config.P, "state", tmp_path / "home" / "state.json", raising=False)
    (tmp_path / "home").mkdir()
    vus = []

    def chat(port, messages, *a, **k):
        vus.append(messages[-1]["content"])
        return design_reply(messages[-1]["content"])
    monkeypatch.setattr(D, "_chat", chat)
    monkeypatch.setattr("seydam.design_web._engine", lambda: server)
    monkeypatch.setattr(server.RT, "ctx", lambda *a, **k: {"port": 1})
    c = TestClient(server.app, client=("127.0.0.1", 5555), base_url="http://localhost", headers={"Origin": "http://localhost"})
    c.vus = vus
    return c


def _cree(c):
    r = c.post("/api/design/solo/create", json={"name": "Fournil", "preset": "mobile"})
    assert r.status_code == 200, r.text
    j = r.json()
    return j.get("id") or j["design"]["id"] if not isinstance(j.get("design"), str) else j["design"]


def test_plan_propre():
    p = E.nettoyer({"nom": "X", "navigation": ["accueil", "Absent"], "ecrans": [{"nom": "Accueil", "vers": ["panier", "Accueil", "Nulle part"]}, {"nom": "Panier"}, {"nom": "ACCUEIL"}, "bruit", {"nom": ""}]})
    assert [e["nom"] for e in p["ecrans"]] == ["Accueil", "Panier"] and p["ecrans"][0]["vers"] == ["Panier"] and p["navigation"] == ["Accueil"]
    assert E.nettoyer(p) == p   # relu tel quel : mêmes identifiants
    with pytest.raises(D.DesignError):
        E.nettoyer({"ecrans": []})
    assert len(E.nettoyer({"ecrans": [{"nom": f"E{i}"} for i in range(40)]})["ecrans"]) == E.MAX


def test_noms_en_ecriture_non_latine():
    p = E.nettoyer({"ecrans": [{"nom": "الرئيسية", "vers": ["السلة"]}, {"nom": "السلة"}]})
    assert len(p["ecrans"]) == 2 and p["ecrans"][0]["vers"] == ["السلة"]


def test_ecrans_relies(client):
    did = _cree(client)
    base = {"design": did, "prompt": "une appli de boulangerie", "preset": "mobile"}
    r = client.post("/api/design/ecrans", json=base)
    assert r.status_code == 200, r.text
    plan = r.json()["plan"]
    assert [e["nom"] for e in plan["ecrans"]] == ["Accueil", "Produit", "Panier"] and plan["ecrans"][1]["vers"] == ["Panier"]
    cadres, modele = [], None
    for i in range(3):
        r = client.post("/api/design/ecrans", json={**base, "plan": plan, "i": i, "modele": modele})
        assert r.status_code == 200, r.text
        cadres.append(r.json()["cadre"])
        modele = modele or cadres[0]
    ids = [e["id"] for e in plan["ecrans"]]
    assert [f["id"] for f in cadres] == ids and [f["name"] for f in cadres] == ["Accueil", "Produit", "Panier"]
    n = {x.get("text") or x.get("name"): x for x in D.walk(cadres[0]["children"])}
    assert n["Voir"]["link"] == n["Bouton Voir"]["link"] == f"#ecran:{ids[1]}"   # tout le bouton, vers un écran dessiné ensuite
    assert n["Panier"]["link"] == f"#ecran:{ids[2]}" and "link" not in n["Accueil"] and n["Accueil"]["fontWeight"] == 700 and "link" not in n["Écran Accueil"]
    assert any(x.get("link") == "#retour" for x in D.walk(cadres[1]["children"]))
    doc = D.check({"name": "Fournil", "frames": cadres})   # les liens passent la validation stricte
    out = D.to_code(doc)
    pages = {p["frame"]: p["file"] for p in out["pages"]}
    acc = out["files"][pages[ids[0]]]
    assert f'href="{pages[ids[1]]}"' in acc and "#ecran:" not in "".join(v for v in out["files"].values() if isinstance(v, str))
    assert f'href="{pages[ids[0]]}"' in out["files"][pages[ids[1]]]   # retour : l'écran d'où l'on vient
    assert any(x.get('link') == '#retour' for x in D.walk(doc['frames'][1]['children']))   # l'original n'est pas touché


def test_demandes_refusees(client):
    did = _cree(client)
    assert client.post("/api/design/ecrans", json={"design": did, "prompt": " "}).status_code == 400
    plan = {"ecrans": [{"nom": "A"}]}
    assert client.post("/api/design/ecrans", json={"design": did, "prompt": "x", "plan": plan, "i": 4}).status_code == 400
    assert client.post("/api/design/ecrans", json={"design": did, "prompt": "x", "plan": {"ecrans": []}, "i": 0}).status_code == 422


def test_plan_illisible_redemande(client, monkeypatch):
    did, essais = _cree(client), []

    def chat(port, messages, *a, **k):
        essais.append(1)
        return "désolé" if len(essais) == 1 else json.dumps({"ecrans": [{"nom": "A"}]})
    monkeypatch.setattr(D, "_chat", chat)
    r = client.post("/api/design/ecrans", json={"design": did, "prompt": "x"})
    assert r.status_code == 200 and len(essais) == 2


def test_reponse_bancale_et_ecran_sans_bouton():
    p = E.nettoyer({"ecrans": [{"nom": "Accueil", "vers": ["Fiche produit", "Panier"]}, {"nom": "Fiche produit"}, {"nom": "Panier"}]})
    ids = [e["id"] for e in p["ecrans"]]
    res = {"frames": ["bruit", {"w": 9, "h": 9, "children": ["texte perdu", [{"type": "image", "x": 0, "y": 100, "w": 390, "h": 200, "alt": "Pain"}],
        {"type": "text", "x": 10, "y": 10, "w": 90, "text": "Voir", "link": "Écran inconnu"},
        {"type": "rect", "x": 20, "y": 500, "w": 200, "h": 50, "fill": "#000000"}, {"type": "text", "x": 20, "y": 515, "w": 200, "text": "Voir détails"}]}]}
    f = E.cadre(res, p, 0, D.PRESET["mobile"])
    assert (f["w"], f["h"], f["id"]) == (390, 844, ids[0])
    liens = {n.get("text") or n["type"]: n.get("link") for n in f["children"]}
    assert liens == {"image": f"#ecran:{ids[2]}", "Voir": None, "rect": f"#ecran:{ids[1]}", "Voir détails": f"#ecran:{ids[1]}"}
    with pytest.raises(D.DesignError):
        E.cadre({"frames": [{"children": ["rien"]}]}, p, 0, D.PRESET["mobile"])


def test_soin_et_barre_commune():
    p = E.nettoyer({"style": "#ffffff, #222222, #d2691e", "navigation": ["Accueil", "Panier"], "ecrans": [{"nom": "Accueil"}, {"nom": "Panier"}]})
    res = {"frames": [{"children": [
        {"type": "text", "x": 95, "y": 16, "w": 200, "text": "Boulangerie Mobile", "fontSize": 24, "fontWeight": 700, "align": "center"},
        {"type": "icon", "icon": "cart", "x": 270, "y": 16, "w": 24, "h": 24}, {"type": "icon", "icon": "home", "x": 90, "y": 16, "w": 24, "h": 24},
        {"type": "rect", "x": 100, "y": 300, "w": 80, "h": 30, "fill": "#d2691e"}, {"type": "text", "x": 100, "y": 300, "w": 70, "text": "Détails", "fontSize": 13, "align": "center"},
        {"type": "rect", "name": "vide", "x": 0, "y": 784, "w": 390, "h": 60, "fill": "#ffffff"}]}]}
    f = E.cadre(res, p, 1, D.PRESET["mobile"])
    tous = list(D.walk(f["children"]))
    ic = {n["icon"]: n for n in f["children"] if n["type"] == "icon"}
    assert ic["cart"]["x"] == 350 and ic["home"]["x"] == 16
    t = next(n for n in tous if n.get("text") == "Détails")
    assert abs((t["y"] + 13 * 1.25 / 2) - 315) < 1 and (t["x"], t["w"]) == (100, 80)
    assert not any(n.get("name") == "vide" for n in tous)
    b = f["children"][-1]
    assert b["name"] == "Barre de navigation" and b["y"] + b["h"] == 844
    moi, autre = next(n for n in b["children"] if n.get("text") == "Panier"), next(n for n in b["children"] if n.get("text") == "Accueil")
    assert moi["fill"].lower() == "#d2691e" and "link" not in moi and autre["link"] == f"#ecran:{p['ecrans'][0]['id']}"
    large = E.cadre({"frames": [{"children": [{"type": "text", "x": 0, "y": 0, "w": 90, "text": "a"}]}]}, p, 0, D.PRESET["web"])
    assert len(large["children"]) == 1   # écran large : le menu est en haut, dessiné par le modèle


TOUT = [{"type": "entete", "titre": "Un titre assez long pour devoir passer à la ligne sur un téléphone, et même plus", "texte": "sous-titre", "retour": True},
        {"type": "banniere", "titre": "Le pain du jour, encore chaud, à emporter", "texte": "Commande avant midi et passe le chercher quand tu veux.", "bouton": "Commander", "vers": "Panier"},
        {"type": "recherche", "texte": "Chercher un pain"}, {"type": "filtres", "items": ["Pains", "Viennoiseries", "Gâteaux", "Boissons", "Sandwichs"]}, {"type": "inconnu", "texte": "x"},
        {"type": "titre", "texte": "Nos pains"}, {"type": "texte", "texte": "Un paragraphe. " * 20}, {"type": "image", "alt": "Fournil"},
        {"type": "liste", "items": [{"titre": "Pain de campagne au levain naturel et aux graines", "texte": "Farine de blé ancien, cuisson lente, croûte épaisse et mie serrée " * 2, "valeur": "12 500 FCFA"}, {"titre": "Anticonstitutionnellementissimement", "valeur": 3}, "simple texte"]},
        {"type": "grille", "items": [{"titre": f"Produit {i} au nom vraiment très long", "valeur": "4 €"} for i in range(5)]},
        {"type": "chiffres", "items": [{"valeur": "128", "titre": "Commandes"}, {"valeur": "4,8", "titre": "Note moyenne"}, {"valeur": "12 min", "titre": "Attente"}]},
        {"type": "recapitulatif", "items": [{"titre": "2 baguettes", "valeur": "2,40 €"}, {"titre": "Total", "valeur": "2,40 €"}]},
        {"type": "formulaire", "items": [{"titre": "Nom", "texte": "Awa Diop"}, {"titre": "Téléphone"}]}, {"type": "liste", "items": []}, {"type": "bouton", "texte": "Valider", "vers": "Panier"}, {"type": "bouton", "texte": "Annuler", "secondaire": True}]


def _textes_qui_se_touchent(f):
    """Paires de textes, ou texte et icône, dont l'encre se recouvre ; et textes qui sortent du cadre."""
    e = []
    for n in D.walk(f["children"]):
        if n["type"] == "text" and n["text"].strip():
            a, b = E._encre({**n, "text": max(D.wrap(n), key=len)})
            e.append((a, n["y"], b, n["y"] + D.text_height(n), n["text"][:30]))
        elif n["type"] == "icon":
            e.append((n["x"], n["y"], n["x"] + n["w"], n["y"] + n["h"], n["icon"]))
    hors = [x for x in e if x[0] < -1 or x[2] > f["w"] + 1 or x[3] > f["h"] + 1]
    return hors + [(p[4], q[4]) for i, p in enumerate(e) for q in e[i + 1:] if p[0] < q[2] - 1 and q[0] < p[2] - 1 and p[1] < q[3] - 1 and q[1] < p[3] - 1]


@pytest.mark.parametrize("format_", ["mobile", "tablette", "web"])
@pytest.mark.parametrize("style", ["#ffffff, #333333, #ff6f61, #ffc107, Inter", "#17161f, #f7f6f2, #f5a623, Georgia", "#fffbe6, #fff3c4, #fff9d6", ""])
def test_mise_en_page_sans_chevauchement(format_, style):
    p = E.nettoyer({"nom": "Fournil", "style": style, "navigation": ["Accueil", "Panier", "Profil"], "ecrans": [{"nom": "Accueil", "vers": ["Panier"]}, {"nom": "Panier"}, {"nom": "Profil"}]})
    f = E.cadre(B.composer({"blocs": json.loads(json.dumps(TOUT))}, p, 0, D.PRESET[format_]), p, 0, D.PRESET[format_])
    assert not _textes_qui_se_touchent(f)
    t = B.theme(style)
    assert B.contraste(t["fond"], t["texte"]) >= 7 and B.contraste(t["vive"], t["sur_vive"]) >= 3 and B.contraste(t["fond"], t["vive"]) >= 1.6
    assert D.check({"name": "x", "frames": [f]})["frames"][0]["h"] == f["h"]


def test_blocs_vides_ou_absurdes():
    p = E.nettoyer({"ecrans": [{"nom": "A"}]})
    for bl in ([], None, "x", [{"type": "entete", "titre": "seul"}], [{"type": "liste", "items": "x"}], [3, None]):
        with pytest.raises(D.DesignError):
            B.composer({"blocs": bl}, p, 0, D.PRESET["mobile"])


def test_nouveaux_ecrans_dans_le_style_existant():
    f = D.validate({"frames": [{"fill": "#fbf6ea", "children": [{"type": "text", "x": 0, "y": 0, "w": 9, "text": "a", "fill": "#123456", "fontFamily": "Georgia"}]}]})[0]["frames"][0]
    assert "#123456" in E.consigne_plan("x", 1, 1, "m", E.couleurs(f)) and "Georgia" in E.couleurs(f) and E.couleurs(None) == ""


def test_mener_a_un_ecran_deja_la(client):
    did = _cree(client)
    r = client.post("/api/design/ecrans", json={"design": did, "prompt": "compte", "preset": "mobile", "existants": [{"id": "fvieux", "nom": "Mes commandes"}, {"id": "../x", "nom": "faux"}, "bruit"]})
    p = r.json()["plan"]
    assert p["existants"] == [{"id": "fvieux", "nom": "Mes commandes"}] and "Mes commandes" in client.vus[-1]
    p["ecrans"][1]["vers"] = ["Mes commandes"]
    f = client.post("/api/design/ecrans", json={"design": did, "prompt": "compte", "preset": "mobile", "plan": p, "i": 1}).json()["cadre"]
    assert any(n.get("link") == "#ecran:fvieux" for n in D.walk(f["children"]))


def test_diapositives_dessin_libre(client):
    did = _cree(client)
    plan = {"ecrans": [{"nom": "Accueil", "vers": ["Produit"]}, {"nom": "Produit"}]}
    r = client.post("/api/design/ecrans", json={"design": did, "prompt": "x", "preset": "diapo", "plan": plan, "i": 0})
    assert r.status_code == 200 and r.json()["cadre"]["w"] == 1920 and "Tu dessines" in client.vus[-1]


def test_deux_cadres_du_meme_nom():
    f = {"name": "Carte", "w": 300, "h": 300, "children": [{"type": "text", "x": 0, "y": 0, "w": 100, "text": "a"}]}
    out = D.to_code(D.validate({"name": "d", "frames": [{**f, "name": "Un"}, f, f]})[0])
    assert len({p["file"] for p in out["pages"]}) == 3
