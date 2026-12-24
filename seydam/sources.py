"""Annuaire de sources directes : demander la donnée à qui la publie, au lieu de fouiller des pages.

Chaque source est publique, sans clé ni compte. L'administrateur peut en ajouter (Réglages → Recherche web), y compris sur le réseau de l'entreprise."""
from __future__ import annotations

import asyncio
import html
import re
import time
import unicodedata
from urllib.parse import quote

import httpx

from . import webmemoire

MOI = "SeydamAI/1.0 (+https://github.com/hassan-kane/Seydam-AI)"
JOUR = 86400


class Absent(Exception):
    """La source ne connaît pas ce qui est demandé."""


def simple(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^\w.+-]+", " ", s).strip()


async def _json(c: httpx.AsyncClient, url: str, duree: float):
    vu = await asyncio.to_thread(webmemoire.lire, "source", url, duree)
    if vu:
        return vu[0]
    r = await c.get(url)
    if r.status_code in (400, 404, 422):
        raise Absent(url)
    r.raise_for_status()
    j = r.json()
    await asyncio.to_thread(webmemoire.garder, "source", url, j)
    return j


CIEL = {0: "ciel dégagé", 1: "plutôt dégagé", 2: "partiellement nuageux", 3: "couvert", 45: "brouillard", 48: "brouillard givrant", 51: "bruine faible", 53: "bruine",
        55: "bruine forte", 61: "pluie faible", 63: "pluie", 65: "pluie forte", 66: "pluie verglaçante", 67: "pluie verglaçante forte", 71: "neige faible", 73: "neige", 75: "neige forte",
        77: "neige en grains", 80: "averses faibles", 81: "averses", 82: "averses violentes", 85: "averses de neige", 86: "fortes averses de neige", 95: "orage", 96: "orage avec grêle", 99: "orage avec forte grêle"}


_HORS_VILLE = r"m[ée]t[ée]o\w*|weather|forecast|pr[ée]visions?|temp[ée]ratures?|climat|wetter|clima|tiempo|tempo|temps|quel(?:le)?s?|fait|il|aujourd'?hui|today|demain|tomorrow|now|current|actuel\w*|maintenant|semaine|week|this|cette|la|le|les|à|a|au|de|du|en|in|at|for|the|\d[\d/.-]*"


def ville_de(q: str) -> str:
    """« weather Bamako today » → « Bamako »"""
    return re.sub(r"\s+", " ", re.sub(rf"(?<![\w'-])(?:{_HORS_VILLE})(?![\w'-])", " ", q, flags=re.I)).strip(" ,?!.")


async def meteo(c, q):
    q = ville_de(q) or q
    g = await _json(c, f"https://geocoding-api.open-meteo.com/v1/search?name={quote(q)}&count=1&language=fr", 30 * JOUR)
    if not g.get("results"):
        raise Absent(q)
    v = g["results"][0]
    j = await _json(c, f"https://api.open-meteo.com/v1/forecast?latitude={v['latitude']}&longitude={v['longitude']}&current=temperature_2m,apparent_temperature,relative_humidity_2m,"
                       "weather_code,wind_speed_10m&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&timezone=auto&forecast_days=7", 900)
    n, d = j["current"], j["daily"]
    jours = [f"{d['time'][i]} : {CIEL.get(d['weather_code'][i], '?')}, {d['temperature_2m_min'][i]} à {d['temperature_2m_max'][i]} °C, risque de pluie {d['precipitation_probability_max'][i]} %"
             for i in range(len(d["time"]))]
    lieu = ", ".join(x for x in (v["name"], v.get("admin1"), v.get("country")) if x)
    return [{"title": f"Météo à {lieu}", "url": "https://open-meteo.com/", "date": n["time"],
             "excerpt": f"{lieu}, relevé de {n['time']} (heure locale) : {n['temperature_2m']} °C, ressenti {n['apparent_temperature']} °C, {CIEL.get(n['weather_code'], '?')}, "
                        f"humidité {n['relative_humidity_2m']} %, vent {n['wind_speed_10m']} km/h.\nPrévisions :\n" + "\n".join(jours)}]


async def logiciel(c, q):
    tous = await _json(c, "https://endoflife.date/api/all.json", 7 * JOUR)
    s = simple(q)
    colle = s.replace(" ", "-")
    bons = [p for p in tous if p == colle or re.search(rf"(^|-){re.escape(p)}(-|$)", colle)] or [p for p in tous if len(colle) > 3 and p.startswith(colle)]
    if not bons:
        raise Absent(q)
    p = max(bons, key=len) if colle not in bons else colle
    j = await _json(c, f"https://endoflife.date/api/{p}.json", JOUR)

    def oui(x):
        return "non" if x is False else "oui" if x is True else x
    veut = [x for x in j if {str(x["cycle"]).lower(), str(x["cycle"]).lower().split("-")[0]} & set(s.split())]
    lignes = [f"version {x['cycle']}" + (f" (dernière : {x['latest']}" + (f", du {x['latestReleaseDate']}" if x.get("latestReleaseDate") else "") + ")" if x.get("latest") else "")
              + f", sortie le {x.get('releaseDate', '?')}, fin de support : {oui(x.get('eol', '?'))}" + (", support long" if x.get("lts") else "") for x in [*veut, *(x for x in j if x not in veut)][:8]]
    return [{"title": f"Versions et fin de support : {p}", "url": f"https://endoflife.date/{p}", "date": max((str(x.get("latestReleaseDate") or "") for x in j), default="")[:10], "excerpt": "\n".join(lignes)}]


async def paquet(c, q):
    m = re.findall(r"@?[A-Za-z0-9][\w.\-]*(?:/[\w.\-]+)?", q)
    if not m:
        raise Absent(q)
    nom = max((x for x in m if simple(x) not in ("python", "npm", "pypi", "package", "paquet", "version", "node", "js", "latest", "derniere")), key=len, default=m[0])

    async def pypi():
        j = await _json(c, f"https://pypi.org/pypi/{quote(nom)}/json", 3600)
        i, u = j["info"], (j.get("urls") or [{}])[0]
        return {"title": f"{i['name']} (Python, PyPI)", "url": f"https://pypi.org/project/{i['name']}/", "date": (u.get("upload_time") or "")[:10],
                "excerpt": f"{i['name']} : version {i['version']}, publiée le {(u.get('upload_time') or '?')[:10]}. {i.get('summary') or ''} Python demandé : {i.get('requires_python') or 'non précisé'}. "
                           f"Licence : {i.get('license_expression') or (i.get('license') or 'non précisée')[:80]}."}

    async def npm():
        j = await _json(c, f"https://registry.npmjs.org/{quote(nom.lower(), safe='@')}/latest", 3600)
        lic = j.get("license")
        return {"title": f"{j['name']} (JavaScript, npm)", "url": f"https://www.npmjs.com/package/{j['name']}", "date": "",
                "excerpt": f"{j['name']} : version {j['version']}. {j.get('description') or ''} Licence : {lic if isinstance(lic, str) else 'non précisée'}."}
    r = [x for x in await asyncio.gather(pypi(), npm(), return_exceptions=True) if isinstance(x, dict)]
    s = simple(q)
    r = [x for x in r if ("npm" in x["title"]) == bool(re.search(r"npm|node|javascript|\bjs\b", s))] or r if re.search(r"npm|node|javascript|\bjs\b|python|pypi|pip", s) else r
    if not r:
        raise Absent(q)
    return r


async def faille(c, q):
    m = re.search(r"\b(CVE-\d{4}-\d{4,}|GHSA(?:-[\w]{4}){3})\b", q, re.I)
    if not m:
        raise Absent(q)
    j = await _json(c, f"https://api.osv.dev/v1/vulns/{m[0] if m[0].upper().startswith('GHSA') else m[0].upper()}", JOUR)
    noms = sorted({a["package"]["name"] for a in j.get("affected") or [] if a.get("package", {}).get("name")})[:12]
    corr = sorted({e["fixed"] for a in j.get("affected") or [] for r in a.get("ranges") or [] for e in r.get("events") or [] if e.get("fixed") and len(e["fixed"]) < 20})[:12]
    return [{"title": f"Faille {j['id']}", "url": f"https://osv.dev/vulnerability/{j['id']}", "date": (j.get("modified") or "")[:10],
             "excerpt": f"{j['id']} ({', '.join((j.get('aliases') or [])[:4]) or 'sans autre nom'}), publiée le {(j.get('published') or '?')[:10]}. {j.get('summary') or ''}\n{(j.get('details') or '')[:1100]}"
                        + (f"\nPaquets touchés : {', '.join(noms)}." if noms else "") + (f"\nVersions corrigées : {', '.join(corr)}." if corr else "")}]


MONNAIES = {"XOF": r"cfa|xof|bceao", "XAF": r"xaf|beac", "EUR": r"euros?|eur|€", "USD": r"dollars?(?! can| aus)|usd|\$|us dollar", "GBP": r"livres? sterling|pounds?|gbp|£", "JPY": r"yens?|jpy|¥",
            "CHF": r"francs? suisses?|swiss francs?|chf", "CAD": r"dollars? canadiens?|canadian dollars?|cad", "CNY": r"yuans?|renminbi|cny", "MAD": r"dirhams? marocains?|mad", "AED": r"dirhams? des emirats|aed",
            "NGN": r"nairas?|ngn", "GNF": r"francs? guineens?|gnf", "DZD": r"dinars? algeriens?|dzd", "TND": r"dinars? tunisiens?|tnd", "INR": r"roupies? indiennes?|rupees?|inr", "BRL": r"reais|real|brl",
            "TRY": r"livres? turques?|try", "RUB": r"roubles?|rub", "ZAR": r"rands?|zar", "GHS": r"cedis?|ghs", "EGP": r"livres? egyptiennes?|egp", "XDR": r"xdr"}


async def change(c, q):
    s = re.sub(r"[^\w€$£¥]+", " ", "".join(x for x in unicodedata.normalize("NFKD", q) if not unicodedata.combining(x)).lower())
    vus = sorted((m.start(), k) for k, rx in MONNAIES.items() if (m := re.search(rf"(?<!\w)(?:{rx})(?!\w)", s)))
    codes = list(dict.fromkeys(k for _, k in vus))
    if "XOF" in codes and len(codes) == 1 or not codes:
        codes = ["EUR", *codes] if codes else codes
    if not codes:
        raise Absent(q)
    a = codes[0]
    j = await _json(c, f"https://open.er-api.com/v6/latest/{a}", 6 * 3600)
    vers = codes[1:3] or [x for x in ("EUR", "USD", "XOF") if x != a]
    maj = time.strftime("%Y-%m-%d", time.gmtime(j["time_last_update_unix"]))
    n = re.search(r"\d[\d ]*(?:[.,]\d+)?", re.sub(r"\b(?:19|20)\d\d(?:[-/.]\d{1,2}){0,2}\b(?!\s*(?:€|\$|eur|usd|euro|dollar|fcfa|franc|xof))", " ", q, flags=re.I))   # une date n'est pas un montant
    mt = float(n[0].replace(" ", "").replace(",", ".")) if n else 1.0
    lignes = [f"1 {a} = {j['rates'][v]} {v}" + (f" ; {mt:g} {a} = {round(mt * j['rates'][v], 2)} {v}" if mt != 1 else "") for v in vers if j["rates"].get(v)]
    if not lignes:
        raise Absent(q)
    return [{"title": f"Taux de change {a} → {', '.join(vers)}", "url": "https://www.exchangerate-api.com", "date": maj,
             "excerpt": f"Taux du {maj} (mis à jour une fois par jour, indicatif : une banque applique le sien) : " + " ; ".join(lignes)}]


INDICATEURS = (("SP.POP.TOTL", "Population", "{:,.0f} habitants"), ("NY.GDP.MKTP.CD", "PIB", "{:,.0f} dollars courants"), ("NY.GDP.PCAP.CD", "PIB par habitant", "{:,.0f} dollars"),
               ("NY.GDP.MKTP.KD.ZG", "Croissance", "{:.1f} %"), ("FP.CPI.TOTL.ZG", "Inflation", "{:.1f} %"), ("SP.DYN.LE00.IN", "Espérance de vie", "{:.1f} ans"), ("AG.LND.TOTL.K2", "Superficie des terres", "{:,.0f} km²"))


AUTRES_NOMS = {"coree du sud": "KOR", "south korea": "KOR", "coree du nord": "PRK", "north korea": "PRK", "rdc": "COD", "congo kinshasa": "COD", "republique democratique du congo": "COD", "congo brazzaville": "COG",
               "etats unis": "USA", "usa": "USA", "royaume uni": "GBR", "uk": "GBR", "angleterre": "GBR", "russie": "RUS", "russia": "RUS", "egypte": "EGY", "egypt": "EGY", "iran": "IRN", "syrie": "SYR", "turquie": "TUR",
               "turkey": "TUR", "venezuela": "VEN", "yemen": "YEM", "vietnam": "VNM", "viet nam": "VNM", "laos": "LAO", "gambie": "GMB", "hong kong": "HKG", "republique tcheque": "CZE", "pays bas": "NLD", "hollande": "NLD"}


async def _pays(c, q) -> dict:
    s, mots = simple(q).replace("-", " "), None
    code = next((AUTRES_NOMS[n] for n in sorted(AUTRES_NOMS, key=len, reverse=True) if re.search(rf"(?<!\w){n}(?!\w)", s)), None)
    anglais = {x["id"]: x for x in (await _json(c, "https://api.worldbank.org/v2/en/country?format=json&per_page=400", 60 * JOUR))[1]}
    for langue in ("fr", "en"):
        j = await _json(c, f"https://api.worldbank.org/v2/{langue}/country?format=json&per_page=400", 60 * JOUR)
        vrais = [x for x in j[1] if (x.get("capitalCity") or "").strip()]
        court = {x["id"]: simple(x["name"].split(",")[0]).replace("-", " ") for x in vrais}
        exact = [x for x in vrais if x["id"] == code or not code and s in (court[x["id"]], x["iso2Code"].lower(), x["id"].lower())]
        mots = exact or [x for x in vrais if re.search(rf"(?<!\w){re.escape(court[x['id']])}(?!\w)", s)]
        if mots:
            n = max(len(court[x["id"]]) for x in mots)
            mots = [x for x in mots if len(court[x["id"]]) == n]
            if len(mots) > 1:   # « Congo » : deux pays ; on ne choisit pas à la place de la personne
                raise Absent("Plusieurs pays portent ce nom : " + " ; ".join(x["name"] for x in mots))
            return {**mots[0], "capitalCity": anglais.get(mots[0]["id"], mots[0])["capitalCity"]}   # la liste traduite se trompe de capitale (Guinée)
    raise Absent(q)


async def pays(c, q):
    p = await _pays(c, q)

    async def un(code):
        j = await _json(c, f"https://api.worldbank.org/v2/country/{p['id']}/indicator/{code}?format=json&mrnev=1", 7 * JOUR)
        return j[1][0] if len(j) > 1 and j[1] else None
    vals = await asyncio.gather(*(un(i[0]) for i in INDICATEURS), return_exceptions=True)
    lignes = [f"{nom} : {fmt.format(v['value']).replace(',', ' ')} ({v['date']})" for (_, nom, fmt), v in zip(INDICATEURS, vals) if isinstance(v, dict) and v.get("value") is not None]
    if not lignes:
        raise Absent(q)
    return [{"title": f"{p['name']} : chiffres de la Banque mondiale", "url": f"https://data.worldbank.org/country/{p['iso2Code']}", "date": max(str(v["date"]) for v in vals if isinstance(v, dict)),
             "excerpt": f"{p['name']}, capitale {p['capitalCity']}. " + " ; ".join(lignes) + "."}]


async def entreprise(c, q):
    j = await _json(c, f"https://recherche-entreprises.api.gouv.fr/search?q={quote(q)}&per_page=3", JOUR)
    r = []
    for x in j.get("results") or []:
        s = x.get("siege") or {}
        r.append({"title": f"{x['nom_complet']} (registre français)", "url": f"https://annuaire-entreprises.data.gouv.fr/entreprise/{x['siren']}", "date": (x.get("date_mise_a_jour") or "")[:10],
                  "excerpt": f"{x['nom_complet']}, SIREN {x['siren']}, siège : {s.get('adresse') or '?'}. Créée le {x.get('date_creation') or '?'}. État : {'active' if x.get('etat_administratif') == 'A' else 'cessée'}. "
                             f"Code d'activité {x.get('activite_principale') or '?'}. Établissements ouverts : {x.get('nombre_etablissements_ouverts', '?')}."})
    if not r:
        raise Absent(q)
    return r


async def science(c, q):
    async def arxiv():
        mots = " AND ".join(f"all:{quote(m)}" for m in simple(q).split()[:8])
        url = f"https://export.arxiv.org/api/query?search_query={mots.replace(' ', '+')}&max_results=4&sortBy=relevance"
        vu = await asyncio.to_thread(webmemoire.lire, "source", url, JOUR)
        x = vu[0] if vu else (await c.get(url)).text
        if not vu:
            await asyncio.to_thread(webmemoire.garder, "source", url, x)

        def ch(e, b):
            m = re.search(rf"<{b}[^>]*>(.*?)</{b}>", e, re.S)
            return re.sub(r"\s+", " ", m[1]).strip() if m else ""
        return [{"title": f"{ch(e, 'title')} (arXiv)", "url": ch(e, "id").replace("http:", "https:"), "date": ch(e, "published")[:10],
                 "excerpt": f"{', '.join(re.findall(r'<name>(.*?)</name>', e)[:6])}, {ch(e, 'published')[:10]}. {ch(e, 'summary')[:1000]}"} for e in re.findall(r"<entry>(.*?)</entry>", x, re.S)]

    async def crossref():
        j = await _json(c, f"https://api.crossref.org/works?query.bibliographic={quote(q)}&rows=3&select=title,DOI,issued,author,container-title", 7 * JOUR)
        return [{"title": (w.get("title") or ["?"])[0], "url": f"https://doi.org/{w['DOI']}", "date": "-".join(f"{k:02d}" for k in (w.get("issued", {}).get("date-parts") or [[]])[0] if k),
                 "excerpt": f"{', '.join(' '.join(filter(None, (a.get('given'), a.get('family')))) for a in (w.get('author') or [])[:6])}. {(w.get('container-title') or [''])[0]}, "
                            f"{(w.get('issued', {}).get('date-parts') or [['?']])[0][0] or '?'}. DOI {w['DOI']}."} for w in j["message"]["items"]]
    r = [y for x in await asyncio.gather(asyncio.wait_for(arxiv(), 9), asyncio.wait_for(crossref(), 9), return_exceptions=True) if isinstance(x, list) for y in x]
    if not r:
        raise Absent(q)
    return r


async def livre(c, q):
    j = await _json(c, f"https://openlibrary.org/search.json?q={quote(q)}&limit=4&fields=key,title,author_name,first_publish_year,edition_count", 7 * JOUR)
    r = [{"title": x["title"], "url": f"https://openlibrary.org{x['key']}", "date": str(x.get("first_publish_year") or ""),
          "excerpt": f"« {x['title']} », {', '.join(x.get('author_name') or ['auteur inconnu'])}, première publication : {x.get('first_publish_year') or '?'}, {x.get('edition_count', '?')} éditions connues."} for x in j.get("docs") or []]
    if not r:
        raise Absent(q)
    return r


async def modele(c, q):
    j = await _json(c, f"https://huggingface.co/api/models?search={quote(q)}&sort=downloads&direction=-1&limit=4", 6 * 3600)
    r = []
    for x in j:
        lic = next((t[8:] for t in x.get("tags") or [] if t.startswith("license:")), "non précisée")
        r.append({"title": f"{x['id']} (modèle)", "url": f"https://huggingface.co/{x['id']}", "date": (x.get("createdAt") or "")[:10],
                  "excerpt": f"{x['id']} : licence {lic}, usage {x.get('pipeline_tag') or 'non précisé'}, {x.get('downloads', '?')} téléchargements récents, mis en ligne le {(x.get('createdAt') or '?')[:10]}."})
    if not r:
        raise Absent(q)
    return r


async def code(c, q):
    """Questions déjà résolues par des développeurs, avec la réponse retenue ; documentation du web."""
    from .kits.websearch import _best_passages, html_to_text

    async def questions():
        j = await _json(c, f"https://api.stackexchange.com/2.3/search/advanced?q={quote(q)}&site=stackoverflow&pagesize=3&order=desc&sort=relevance&answers=1", JOUR)
        ids = [x["question_id"] for x in j.get("items") or []]
        if not ids:
            return []
        a = await _json(c, f"https://api.stackexchange.com/2.3/questions/{';'.join(map(str, ids))}/answers?site=stackoverflow&sort=votes&order=desc&pagesize=12&filter=withbody", JOUR)
        out = []
        for x in j["items"]:
            rep = next((y for y in a.get("items") or [] if y["question_id"] == x["question_id"]), None)   # la mieux notée
            if rep:
                le = time.strftime("%Y-%m-%d", time.gmtime(rep.get("last_edit_date") or rep["creation_date"]))
                out.append({"title": f"{html.unescape(x['title'])} (Stack Overflow)", "url": f"https://stackoverflow.com/a/{rep['answer_id']}", "date": le,
                            "excerpt": f"Réponse la mieux notée ({rep['score']} votes, {le}) :\n{html_to_text(rep['body'])[:1400]}"})
        return out

    async def mdn():
        j = await _json(c, f"https://developer.mozilla.org/api/v1/search?q={quote(q)}&locale=en-US", JOUR)
        return [{"title": f"{d['title']} (MDN)", "url": f"https://developer.mozilla.org{d['mdn_url']}", "date": "", "excerpt": d.get("summary") or ""} for d in (j.get("documents") or [])[:2] if d.get("summary")]
    web = re.search(r"css|html|javascript|\bjs\b|\bdom\b|http|fetch|navigateur|browser", q, re.I)
    r = [y for x in await asyncio.gather(questions(), *([mdn()] if web else []), return_exceptions=True) if isinstance(x, list) for y in x]
    if not r:
        raise Absent(q)
    return r


async def feries(c, q):
    p, an = await _pays(c, re.sub(r"\b\d{4}\b", "", q)), re.search(r"\b(20\d\d)\b", q)
    an = an[1] if an else time.strftime("%Y")
    r = await c.get(f"https://date.nager.at/api/v3/PublicHolidays/{an}/{p['iso2Code']}")
    if r.status_code != 200 or not r.text.strip():
        raise Absent(q)
    return [{"title": f"Jours fériés {an} : {p['name']}", "url": f"https://date.nager.at/Country/{p['iso2Code']}", "date": an,
             "excerpt": "\n".join(f"{x['date']} : {x['localName']}" + ("" if x.get("global") else " (certaines régions seulement)") for x in r.json())}]


SOURCES = {   # nom de la source → (fonction, ce qu'elle sait, ce qu'il faut donner)
    "meteo": (meteo, "temps qu'il fait et prévisions", "ville"), "logiciel": (logiciel, "dernière version et fin de support d'un système, langage ou logiciel", "nom"),
    "paquet": (paquet, "dernière version d'une bibliothèque Python ou JavaScript", "nom exact"), "faille": (faille, "faille de sécurité connue", "numéro CVE"),
    "change": (change, "taux de change", "deux monnaies"), "pays": (pays, "population, PIB, inflation, capitale", "pays"),
    "entreprise": (entreprise, "entreprise française : siège, SIREN, état", "nom"), "science": (science, "articles scientifiques", "mots-clés en anglais"),
    "livre": (livre, "auteur et date d'un livre", "titre"), "code": (code, "questions de programmation déjà résolues", "erreur ou question en anglais"), "modele": (modele, "licence et date d'un modèle publié", "nom"), "feries": (feries, "jours fériés", "pays et année"),
}
NOMS = {"meteo": "Open-Meteo", "logiciel": "endoflife.date", "paquet": "PyPI et npm", "faille": "OSV", "change": "ExchangeRate-API", "pays": "Banque mondiale", "entreprise": "Annuaire des entreprises (France)",
        "science": "arXiv et Crossref", "livre": "Open Library", "code": "Stack Overflow et MDN", "modele": "Hugging Face", "feries": "Nager.Date"}


LARGES = {"science", "livre", "code", "entreprise", "modele"}   # répondent toujours quelque chose, parfois à côté : le moteur est consulté en même temps


_BANAL = set("latest version versions derniere current stable newest release of the de du la le les l d python pypi npm package paquet library bibliotheque framework quelle est what is new nouvelle date numero number".split())


def deviner(q: str) -> list[tuple[str, str]]:
    """Les demandes sans ambiguïté, reconnues à leurs mots : le choix de la source ne dépend pas du modèle."""
    s = simple(q)
    if m := re.search(r"\bCVE-\d{4}-\d{4,}\b", q, re.I):
        return [("faille", m[0])]
    vues = sum(bool(re.search(rf"(?<!\w)(?:{rx})(?!\w)", s)) for rx in MONNAIES.values())
    if vues >= 2 and (len(s.split()) <= 4 or re.search(r"taux|cours|change|rate|convert|combien|how much|\d", s)) and not re.search(r"histo|histor|pourquoi|why|crise|devalu|19\d\d", s):
        return [("change", q)]
    if re.search(r"(?<!\w)(meteo|weather|wetter)(?!\w)", s) and not re.search(r"record|histo|normale|definition|statist|appli|api|station|france 2|\b(19|200|201)\d", s):
        ville = ville_de(q)
        if ville and len(ville.split()) <= 4 and not re.search(r"\d", ville):
            return [("meteo", ville)]
    if len(s.split()) <= 7 and re.search(r"(?<!\w)(population|habitants|inflation|pib|gdp)(?!\w)", s) and not re.search(r"histo|\b1\d\d\d\b|ville|city|densite|repartition|active", s):
        return [("pays", q)]
    if re.search(r"fin de (support|vie)|end of (support|life)|\beol\b|support end", s):
        return [("logiciel", q)]
    if re.search(r"derniere version|latest version|version actuelle|current version|latest stable", s):
        reste = [m for m in s.split() if m not in _BANAL and not re.fullmatch(r"[\d.]+", m)]
        nom = reste[0] if len(reste) == 1 else None
        return [("logiciel", q), *([("paquet", nom)] if nom else [])]
    return []


def propres(liste) -> list[dict]:
    """Sources ajoutées par l'administrateur : nom, sujet, adresse contenant {q}."""
    out = []
    for x in liste if isinstance(liste, list) else []:
        if not isinstance(x, dict):
            continue
        nom, adr = str(x.get("nom") or "").strip()[:40], str(x.get("adresse") or "").strip()[:500]
        ident = re.sub(r"[^a-z0-9]+", "_", simple(nom)).strip("_")[:24]
        if ident and ident not in SOURCES and ident not in [y["id"] for y in out] and re.match(r"^https?://[^\s/{]+", adr) and "{q}" in adr:
            out.append({"id": ident, "nom": nom, "sujet": str(x.get("sujet") or "").strip()[:120], "adresse": adr})
    return out[:20]


async def interroger(source: str, q: str, ajoutees: list[dict] | None = None) -> list[dict]:
    """Résultats de la source directe ; Absent ou httpx.HTTPError si elle ne peut pas répondre."""
    q = q.strip()[:200]
    if not q:
        raise Absent("")
    async with httpx.AsyncClient(headers={"User-Agent": MOI, "Accept-Language": "fr,en;q=0.8"}, timeout=10, follow_redirects=True) as c:
        perso = next((x for x in ajoutees or [] if x["id"] == source), None)
        if perso:
            from .kits import websearch
            r = await c.get(perso["adresse"].replace("{q}", quote(q)))
            r.raise_for_status()
            t = r.text[:800_000]
            t = websearch.html_to_text(t) if "html" in r.headers.get("content-type", "") else t
            if not t.strip():
                raise Absent(q)
            return [{"title": f"{perso['nom']} : {q}", "url": str(r.url), "date": websearch.date_page(r.text), "excerpt": websearch._best_passages(t, q), "engine": perso["nom"], "direct": True}]
        try:
            res = await SOURCES[source][0](c, q)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as e:   # la source a changé de forme : comme si elle se taisait
            raise Absent(q) from e
    return [{**r, "snippet": "", "engine": NOMS[source], "direct": True} for r in res]
