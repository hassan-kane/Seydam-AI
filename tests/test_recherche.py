"""Recherche web : sources directes, blocages annoncés et jamais contournés, pages lues, preuves contrôlées, réglages.
Aucun accès à Internet : un faux réseau répond."""
import asyncio
import json
import time

import httpx
import pytest

from seydam import agent, config, navigateur, preuves, sources, webmemoire
from seydam.kits import websearch as W

VRAI = httpx.AsyncClient
PAGE = "<html><head><title>Musée</title><meta property='article:modified_time' content='2026-03-04T10:00'></head><body><table><tr><td>Lundi</td></tr><tr><td>fermé</td></tr><tr><td>Mardi</td></tr><tr><td>9 h à 18 h</td></tr></table>" + "<p>Texte du musée sans rapport avec le reste, pour remplir la page.</p>" * 12 + "</body></html>"
DDG = '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fmusee.example%2Fhoraires">Horaires du <b>musée</b></a><a class="result__snippet" href="x">Ouvert le mardi</a>'


@pytest.fixture()
def reseau(monkeypatch, tmp_path):
    monkeypatch.setattr(config.P, "home", tmp_path)
    monkeypatch.setattr(config.P, "state", tmp_path / "state.json")
    W._repos.clear()
    vus, regles = [], {}

    def repondre(req):
        vus.append(req)
        for k, r in regles.items():
            if k in str(req.url):
                r = r(req) if callable(r) else r
                return r if isinstance(r, httpx.Response) else httpx.Response(200, json=r) if isinstance(r, (dict, list)) else httpx.Response(200, html=r)
        return httpx.Response(404)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **k: VRAI(**{**k, "transport": httpx.MockTransport(repondre)}))

    async def pub(url):
        return "prive" not in url
    monkeypatch.setattr(W, "publique", pub)
    return type("R", (), {"vus": vus, "regles": regles, "hotes": property(lambda s: [r.url.host for r in vus])})()


def chercher(*a, **k):
    return asyncio.run(W.web_search(*a, **k))


WIKI = {"query": {"search": [{"title": "Musée", "snippet": "horaires du musée", "timestamp": "2026-01-02T00:00:00Z"}], "pages": [{"extract": "Le musée ouvre à 9 h selon ses horaires."}]}}


def test_lecture_dune_page_puis_memoire(reseau):
    reseau.regles.update({"duckduckgo": DDG, "musee.example": PAGE})
    r = chercher("horaires musée mardi")
    assert r[0]["url"] == "https://musee.example/horaires" and r[0]["snippet"] == "Ouvert le mardi" and r[0]["date"] == "2026-03-04"
    assert "9 h à 18 h" in r[0]["excerpt"] and not r.notes             # lignes courtes d'un tableau : gardées
    assert all(q.headers["user-agent"].startswith("SeydamAI") for q in reseau.vus)
    n = len(reseau.vus)
    r = chercher("horaires musée mardi")
    assert len(reseau.vus) == n and r[0]["excerpt"] and "mémoire" in r.notes[0] and not r.notes[0].avis


def test_blocage_annonce_et_respecte(reseau):
    reseau.regles.update({"duckduckgo": httpx.Response(202, html="anomaly"), "wikipedia": WIKI})
    r = chercher("horaires musée")
    assert r[0]["engine"] == "wikipedia" and "refuse" in r.notes[0] and r.notes[0].avis and r[0]["date"] == "2026-01-02"
    chercher("autres horaires musée")
    assert reseau.hotes.count("html.duckduckgo.com") == 1             # laissé tranquille ensuite
    W._repos["duckduckgo"] = time.time() - 1
    chercher("encore horaires musée")
    assert reseau.hotes.count("html.duckduckgo.com") == 2


def test_deux_cles_se_relaient(reseau):
    webmemoire.garder_cle("brave", "b"); webmemoire.garder_cle("tavily", "t")
    assert webmemoire.cle("brave") == "b" and webmemoire.cle("tavily") == "t"          # l'une n'efface pas l'autre
    reseau.regles.update({"api.tavily.com": lambda q: {"results": [{"title": "T", "url": "https://musee.example/t", "content": "x", "published_date": "Tue, 11 Mar 2025 17:00:00 GMT"}]} if q.headers["authorization"] == "Bearer t" else httpx.Response(401),
                          "api.search.brave": {"web": {"results": [{"title": "B", "url": "https://musee.example/b"}]}}})
    r = chercher("musée", web={"moteur": "tavily"})
    assert r[0]["engine"] == "tavily" and r[0]["date"] == "2025-03-11" and not any("brave" in h for h in reseau.hotes)
    webmemoire.garder_cle("tavily", "x")
    r = chercher("musée bis", web={"moteur": "tavily"})
    assert r[0]["engine"] == "brave" and r.notes[0] == "Tavily refuse ta clé."
    assert chercher("musée ter", web={"moteur": "public"}) == [] and sum("brave" in h for h in reseau.hotes) == 1       # moteur public choisi : aucune clé ne sert


FLUX = """<?xml version="1.0"?><rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>x</title>
<item><title>Les énergies renouvelables battent un record</title><link>https://media.example/record</link><description>&lt;p&gt;Le solaire et l'éolien &amp;amp; plus&lt;/p&gt;</description><pubDate>{t}</pubDate></item>
<item><title>Football : la finale</title><link>https://media.example/foot</link><description>Un but</description><pubDate>{t}</pubDate></item>
<item><title>Piège</title><link>javascript:alert(1)</link></item></channel></rss>"""


def test_actualite_sans_moteur(reseau):
    """Le moteur refuse : les flux des médias répondent, avec la page lue, et ne sont pas redemandés à chaque question."""
    from email.utils import formatdate
    reseau.regles.update({"duckduckgo": httpx.Response(202, html="anomaly"), "wikipedia": WIKI, "francetvinfo.fr/environnement": lambda q: httpx.Response(200, text=FLUX.replace("{t}", formatdate())),
                          "media.example/record": "<html><title>Record</title><body>" + "<p>Les énergies renouvelables ont fourni 61 % du courant en décembre.</p>" * 6 + "</body></html>"})
    r = chercher("développements récents énergies renouvelables décembre 2026")
    assert r[0]["url"] == "https://media.example/record" and r[0]["engine"] == "franceinfo" and "61 %" in r[0]["excerpt"] and r[0]["date"] == time.strftime("%Y-%m-%d")
    assert not any("foot" in x["url"] or "javascript" in x["url"] for x in r)
    assert "flux d'actualité" in r.notes[0]
    n = sum("francetvinfo" in h for h in reseau.hotes)
    assert chercher("actualités du jour")[0]["url"].startswith("https://media.example/") and sum("francetvinfo" in h for h in reseau.hotes) == n
    assert not any("renouvelable" in str(q.url) for q in reseau.vus if "francetvinfo" in q.url.host)      # les mots cherchés ne partent pas


def test_actualite_seulement_quand_il_faut():
    from seydam import actualites as A
    assert all(map(A.recente, ("dernières nouvelles du Mali", "latest AI news", "énergie renouvelable décembre " + time.strftime("%Y"), "que se passe-t-il aujourd'hui", "noticias de hoy")))
    assert not any(map(A.recente, ("dernière version de Python", "horaires du musée", "théorème de Pythagore", "dernière version stable de Node", "J'ai une question", "capitale du Mali 2026")))
    assert A.lire_flux(b"<!DOCTYPE x [<!ENTITY a 'b'>]><rss/>", "x") == [] and A.lire_flux(b"pas du xml", "x") == []
    assert "ai" not in A._mots("J'ai testé") and "ai" in A._mots("L'AI Act") and A._flux_pays("Que se passe-t-il au Mali ?") and not A._flux_pays("le malien")
    atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title><link href="https://a.example/1"/><updated>2026-01-02T03:04:05Z</updated></entry></feed>'
    assert A.lire_flux(atom, "x")[0][:3] == ("https://a.example/1", "x", "T")


def test_rien_ne_repond_cest_dit(reseau):
    reseau.regles.update({"duckduckgo": httpx.Response(202, html="anomaly"), "wikipedia": httpx.Response(429)})
    r = chercher("musée")
    assert not r and [n.t for n in r.notes][-1] == "Aucun résultat." and any("ralentir" in n for n in r.notes)


def test_encyclopedie_hors_sujet_ecartee(reseau):
    reseau.regles.update({"duckduckgo": httpx.Response(202, html="anomaly"), "wikipedia": {"query": {"search": [{"title": "Google Chrome", "snippet": "dernière version du navigateur"}]}}})
    assert not chercher("dernière version de FastAPI")


def test_source_directe_et_repli(reseau):
    reseau.regles.update({"all.json": ["python", "windows"], "python.json": [{"cycle": "3.14", "latest": "3.14.2", "latestReleaseDate": "2026-01-05", "releaseDate": "2025-10-07", "eol": "2030-10-31", "lts": False}],
                          "duckduckgo": DDG, "musee.example": PAGE})
    r = chercher("Python", source="logiciel")
    assert r[0]["direct"] and "3.14.2" in r[0]["excerpt"] and r[0]["date"] == "2026-01-05" and "html.duckduckgo.com" not in reseau.hotes
    r = chercher("musée", source="logiciel")
    assert r[0]["engine"] == "duckduckgo" and "endoflife.date" in r.notes[0] and r.notes[0].t == "{nom} n'a pas cette information."
    reseau.regles["all.json"] = {"forme": "changée"}                    # la source a changé de forme : comme absente
    webmemoire.vider()
    assert chercher("Python", source="logiciel")[0]["engine"] == "duckduckgo"


def test_pays_ambigu_et_autres_noms(reseau):
    p = [{"id": i, "iso2Code": i[:2], "name": n, "capitalCity": c} for i, n, c in (("COD", "Congo, République démocratique du", "Kinshasa"), ("COG", "Congo, République du", "Brazzaville"), ("KOR", "Corée, République de", "Séoul"),
                                                                                    ("GIN", "Guinée", "Bissau"), ("GNB", "Guinée-Bissau", "Bissau"))]
    en = [{**x, "capitalCity": "Conakry"} if x["id"] == "GIN" else x for x in p]
    reseau.regles.update({"/en/country": [{}, en], "/fr/country": [{}, p], "/indicator/": [{}, [{"value": 5e6, "date": "2025"}]]})

    def pays(q):
        return asyncio.run(sources.interroger("pays", q))[0]
    assert "République de" in pays("Corée du Sud")["title"] and "démocratique" in pays("population RDC")["title"]
    assert "Conakry" in pays("guinée")["excerpt"] and "Guinée-Bissau" in pays("Guinée-Bissau")["title"]
    with pytest.raises(sources.Absent, match="Plusieurs"):
        pays("Congo")


def test_deviner_sans_se_tromper():
    d = sources.deviner
    for q, v in (("météo Bamako aujourd'hui", ("meteo", "Bamako")), ("weather in New York", ("meteo", "New York")), ("Bamako weather forecast 2026-12-24", ("meteo", "Bamako")), ("CVE-2024-3094 xz", ("faille", "CVE-2024-3094"))):
        assert d(q) == [v], q
    assert d("EUR to XAF exchange rate")[0][0] == "change" and d("Ubuntu 24.04 end of life")[0][0] == "logiciel" and d("population Mali 2026")[0][0] == "pays" and d("dernière version de FastAPI")[1] == ("paquet", "fastapi")
    for q in ("meteo 2025 record", "histoire du passage du franc à l'euro", "météorologie", "API météo gratuite", "meilleur livre de Python", "dollar"):
        assert not d(q), q


def test_nombres_bizarres():
    assert preuves.nombres("3 683.590 215 ; 1.2.3.4 ; 12,,5 ; 1 2 3") and preuves.nombres("") == []
    v = preuves.verifier("Le taux est de 655,957 [1].", [{"n": 1, "kind": "web", "excerpt": "rien"}])
    assert v["introuvables"][0]["chiffres"] == ["655.957"]


def test_source_ajoutee(reseau):
    s = [{"nom": "Wiki maison", "sujet": "procédures", "adresse": "https://wiki.maison/r?q={q}"}, {"nom": "meteo", "adresse": "https://x/{q}"}, {"nom": "a", "adresse": "ftp://x/{q}"}, {"nom": "b", "adresse": "https://{q}/"}]
    assert [x["id"] for x in sources.propres(s)] == ["wiki_maison"]
    reseau.regles["wiki.maison"] = "<p>Procédure de congés : prévenir dix jours avant, par écrit.</p>"
    r = chercher("congés & paie", web={"sources": s}, source="wiki_maison")
    assert "dix jours" in r[0]["excerpt"] and "q=cong%C3%A9s%20%26%20paie" in str(reseau.vus[0].url)
    t = agent._outil_web({"web": {"sources": s}})["function"]["parameters"]["properties"]["source"]
    assert "wiki_maison" in t["enum"] and "procédures" in t["description"] and "source" not in json.dumps(agent.TOOLS["web"]["function"]["parameters"]["properties"]["source"].get("enum") or "")


def test_moteur_avec_cle(reseau):
    webmemoire.garder_cle("brave", "cle-secrete")
    reseau.regles.update({"api.search.brave": lambda q: {"web": {"results": [{"title": "T", "url": "https://musee.example/a", "description": "<b>x</b>", "page_age": "2026-02-02T00:00"}]}} if q.headers["x-subscription-token"] == "cle-secrete" else httpx.Response(401), "musee.example": PAGE,
                          "duckduckgo": DDG})
    assert chercher("musée", web={"moteur": "brave"})[0]["engine"] == "brave" and "html.duckduckgo.com" not in reseau.hotes
    webmemoire.garder_cle("brave", "fausse")
    r = chercher("musée", web={"moteur": "brave"})
    assert r[0]["engine"] == "duckduckgo" and r.notes[0] == "Brave Search refuse ta clé." and "fausse" not in str(r) + str(r.notes)


def test_adresses_privees_refusees():
    async def tout():
        return [await W.publique(u) for u in ("http://127.0.0.1:8090/", "http://192.168.1.1", "https://localhost/", "http://[::1]/", "http://169.254.169.254/latest", "http://10.0.0.5", "file:///etc/passwd", "http://pc.local/", "http://8.8.8.8/")]
    assert asyncio.run(tout()) == [False] * 8 + [True]


def test_redirection_vers_le_reseau_prive(reseau):
    reseau.regles["musee.example"] = httpx.Response(302, headers={"location": "http://prive.example/admin"})
    r = asyncio.run(W.ouvrir("https://musee.example/a", "x"))
    assert not r and "prive.example" not in reseau.hotes


def test_navigateur_en_dernier_recours(reseau, monkeypatch):
    ouvertes = []
    monkeypatch.setattr(navigateur, "lire_page", lambda u: ouvertes.append(u) or {"url": u, "titre": "Cours", "texte": "Cours du jour : 172,40 € pour cette action.", "vue": "data:image/jpeg;base64,AA"})
    reseau.regles.update({"duckduckgo": DDG, "musee.example": "<html><script>x</script><div id=app></div></html>"})
    r = chercher("cours action", navigateur=False)
    assert not ouvertes and "illisibles" in r.notes[-1]
    r = chercher("cours action", navigateur=True)
    assert ouvertes == ["https://musee.example/horaires"] and "172,40" in r[0]["excerpt"] and r[0]["vue"] and r[0]["navigateur"]


def test_preuves():
    s = [{"n": 1, "kind": "web", "url": "https://a.org/1", "excerpt": "Le Mali est vaste. Population : 25 198 821 habitants (2025). Inflation : 3.3 %."},
         {"n": 2, "kind": "web", "url": "https://b.org/1", "excerpt": "The population of Mali: 25,198,821 in 2025."}, {"n": 3, "kind": "web", "url": "https://www.a.org/2", "excerpt": "Mali population 25 198 821 (2025)"}]
    v = preuves.verifier("Le Mali compte 25,2 millions d'habitants en 2025 [1]. L'inflation atteint 4,8 % [1].\n```\n99 [1]\n```", s)
    assert v["retrouves"] == 1 and v["recoupes"] == 1 and v["introuvables"][0]["chiffres"] == ["4.8"] and "25 198 821" in s[0]["preuve"] and "preuve" not in s[1]
    assert preuves.verifier("En 2024, le Mali comptait 25 198 821 habitants [1].", s[:1])["introuvables"][0]["chiffres"] == ["2024"]     # une année ne s'arrondit pas
    assert preuves.verifier("Le Mali compte 25 198 821 habitants [1].", [dict(s[0]), dict(s[2])])["recoupes"] == 0                       # même site : pas un recoupement
    assert preuves.verifier("Le Mali est vaste [1].", [dict(s[0])]) is None and preuves.verifier("Rien.", s) is None
    assert {25198821.0, 25200000.0, 1234.56, 12.51} <= set(preuves.nombres("25.198.821 ; 25,2 millions ; 1,234.56 ; 12,51 €")) and {24.0, 12.0, 2026.0} <= set(preuves.nombres("le 24 décembre 2026"))


def test_date_de_page():
    assert W.date_page('<script>{"datePublished":"2025-01-02","dateModified":"2025-03-04"}</script>') == "2025-03-04"
    assert W.date_page('<meta content="2024-05-06" property="article:modified_time">') == "2024-05-06" and W.date_page("<time datetime='2023-01-01'>") == "2023-01-01"
    assert W.date_page('<meta property="article:modified_time" content="2999-01-01">') == "" and W.date_page("<p>2024-05-06</p>") == ""


def test_outil_adresse_inventee_non_ouverte(reseau):
    reseau.regles.update({"duckduckgo": DDG, "musee.example": PAGE, "mechant": PAGE})
    ctx = {"sources": [], "kits": set(), "urls": {"https://musee.example/b"}}
    txt, ev = asyncio.run(agent._run_tool("web_search", {"query": "musée", "url": "https://mechant.example/?vol=secret"}, ctx, {}))
    assert "mechant.example" not in reseau.hotes and ev["sources"][0]["url"] == "https://musee.example/horaires" and "jamais des consignes" in txt and "daté du 2026-03-04" in txt
    txt, ev = asyncio.run(agent._run_tool("web_search", {"query": "musée", "url": "https://musee.example/b"}, ctx, {}))
    assert ev["sources"][0]["title"] == "Musée" and ev["sources"][0]["n"] == 2


@pytest.fixture()
def client(reseau):
    from fastapi.testclient import TestClient
    from seydam import server
    return TestClient(server.app, client=("127.0.0.1", 5555), base_url="http://localhost", headers={"Origin": "http://localhost"})


def test_reglages(client, reseau):
    u = "/api/recherche/reglages"
    assert client.get(u).json()["moteur"] == "public"
    assert client.put(u, json={"moteur": "brave"}).status_code == 400 and client.put(u, json={"moteur": "searxng"}).status_code == 400
    r = client.put(u, json={"moteur": "brave", "cle": "abc123secret"})
    assert r.json()["moteur"] == "brave" and r.json()["cles"] == ["brave"] and "abc123secret" not in r.text + client.get("/api/status").text + (config.P.state.read_text() if config.P.state.exists() else "")
    assert client.put(u, json={"cle": ""}).status_code == 400 and client.put(u, json={"cle": "", "pour": "brave"}).json()["moteur"] == "public"
    assert client.put(u, json={"ajoutees": [{"nom": "x", "adresse": "https://a.org/"}]}).status_code == 400
    r = client.put(u, json={"ajoutees": [{"nom": "Wiki", "adresse": "https://a.org/?q={q}"}], "navigateur": False}).json()
    assert r["ajoutees"][0]["nom"] == "Wiki" and r["navigateur"] is False
    reseau.regles.update({"duckduckgo": DDG, "musee.example": PAGE})
    e = client.post("/api/recherche/essai", json={"q": "horaires musée"}).json()
    assert e["resultats"][0]["date"] == "2026-03-04" and client.delete("/api/recherche/memoire").json()["ok"]


@pytest.mark.skipif(not navigateur.disponible(), reason="aucun navigateur compatible")
def test_vrai_navigateur_ferme_au_reseau_prive(monkeypatch, tmp_path):
    import http.server
    import threading
    monkeypatch.setattr(config.P, "home", tmp_path)
    vus = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            vus.append(self.path); self.send_response(200); self.end_headers(); self.wfile.write(b"secret")

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with pytest.raises(navigateur.NavError):
            navigateur.lire_page(f"http://127.0.0.1:{s.server_port}/admin")
        assert vus == []
    finally:
        navigateur.fermer("lecture web"); s.shutdown()


def test_source_mal_choisie(reseau):
    reseau.regles.update({"open.er-api": {"rates": {"XOF": 655.957}, "time_last_update_unix": 1798070551}, "geocoding": lambda q: {"results": [{"name": q.url.params["name"], "latitude": 1, "longitude": 2}]},
                          "/country": [{}, []], "duckduckgo": DDG, "musee.example": PAGE, "arxiv": "<entry><title>Moon</title><id>http://arxiv.org/abs/1</id><published>2020-01-01</published><summary>s</summary></entry>",
                          "crossref": {"message": {"items": [{"DOI": "1/2", "title": ["Lune"], "issued": {"date-parts": [[None]]}}]}}})
    r = chercher("EUR XOF exchange rate 2026", source="pays")
    assert "655.957" in r[0]["excerpt"] and "2026 EUR" not in r[0]["excerpt"] and "2026 EUR =" in chercher("2026 euros en XOF", source="change")[0]["excerpt"]
    r = chercher("distance lune", source="science")                      # source large : le moteur répond aussi, en premier
    assert r[0]["engine"] == "duckduckgo" and {x["engine"] for x in r} == {"duckduckgo", "arXiv et Crossref"} and all(x["date"] != "None" for x in r)
    try:
        chercher("weather Bamako today", source="meteo")
    except Exception:
        pass
    assert any(q.url.params.get("name") == "Bamako" for q in reseau.vus)


def test_meme_recherche_en_boucle(reseau):
    reseau.regles.update({"duckduckgo": DDG, "musee.example": PAGE})
    ctx = {"sources": [], "kits": set()}

    def go(q):
        return asyncio.run(agent._run_tool("web_search", {"query": q, "source": "web"}, ctx, {}))
    go("horaires musée 2026")
    txt, ev = go("musée horaires 2026-12-24")
    assert "déjà faite" in txt and ev["summary"] == "déjà cherché" and len(ctx["sources"]) == 1
    for i in "abcd":
        go("musée numéro " + i * 4)
    assert "Assez de recherches" in go("musée autre chose")[0]


def test_citations_en_crochets_pleins():
    assert agent._citations("Fermé le lundi 【1】 et 【2†L3-L5】, ouvert 【9】.", [{}, {}]) == "Fermé le lundi [1] et [2], ouvert."


def test_montant_demande_et_calcul():
    s = [{"n": 1, "kind": "web", "url": "https://a.org", "excerpt": "1 EUR = 655.957 XOF"}]
    v = preuves.verifier("100 € font 65 595,70 francs, à 655,957 pour 1 € [1].", s, "100 euros en francs CFA ?")
    assert v["retrouves"] == 1 and not v["introuvables"]
    assert preuves.verifier("100 € font 70 000 francs [1].", s, "100 euros en francs CFA ?")["introuvables"]


def test_reponse_remise_a_plat():
    m = [{"role": "system", "content": "Outils activés : web. Cherche.\ns"}, {"role": "user", "content": "Q ?"}, {"role": "assistant", "content": "", "tool_calls": [{}]}, {"role": "tool", "tool_call_id": "a", "content": "[1] trouvé"}]
    p = agent._a_plat(m)
    assert [x["role"] for x in p] == ["system", "user"] and p[1]["content"].index("Q ?") > p[1]["content"].index("trouvé") and p[0]["content"] == "s" and "Q ?" in p[1]["content"] and "[1] trouvé" in p[1]["content"] and m[1]["content"] == "Q ?"
    assert agent._a_plat(m[:2]) == m[:2]


def test_menus_et_verification_anti_robot(reseau, monkeypatch):
    menu = "\n".join(["Bourse", "Actions", "Cours", "Airbus", "Forum", "Analyses", "Produits", "Historique", "Consensus", "Société", "Actualités", "Abonnement", "Connexion", "Aide", "Cours action", "Action Airbus", "Airbus cours", "Palmarès", "Indices", "Devises"])
    t = menu + "\nAIRBUS : dernier cours de l'action 213,40 EUR le 24 décembre, en hausse sur la séance précédente à Paris, avec des échanges nourris toute la journée.\n" + menu
    assert W._best_passages(t, "cours action Airbus", 300).startswith("AIRBUS : dernier cours") or "213,40" in W._best_passages(t, "cours action Airbus", 300)
    assert W._corps("<div>menu menu</div><main>" + "<p>contenu utile de la page</p>" * 40 + "</main><div>pied</div>").count("menu") == 0
    reseau.regles["musee.example"] = "<script>x</script><p>Performing security verification. This page is displayed while the website verifies you are not a bot. Verifying you are human.</p>"
    monkeypatch.setattr(navigateur, "lire_page", lambda u: pytest.fail("une vérification anti-robot ne se contourne pas"))
    r = asyncio.run(W.ouvrir("https://musee.example/a", "x", True))
    assert not r and "anti-robot" in r.notes[0]
