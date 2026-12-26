"""Actualité sans moteur de recherche : les flux que les médias et les organismes publient pour être lus par des programmes.

Rien n'est contourné : ces adresses sont faites pour cela. Seuls le titre, le résumé, la date et l'adresse sont gardés, 60 jours, sur cette
machine ; l'index s'enrichit donc à chaque recherche. Les mots cherchés ne partent nulle part : c'est l'index local qui est interrogé. Seule exception, un pays nommé dans la question fait lire
son flux chez RFI."""
from __future__ import annotations

import asyncio
import math
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import quote
from xml.etree import ElementTree

import httpx

from . import sources
from .config import P

FRAIS_S = 1200          # un flux n'est pas redemandé avant 20 minutes
GARDE_S = 60 * 86400
MAX_FLUX = 1_500_000
MAX_ARTICLES = 60       # par flux et par lecture

_F, _M, _G, _B = "https://www.francetvinfo.fr/{}.rss", "https://www.lemonde.fr/{}/rss_full.xml", "https://www.theguardian.com/{}/rss", "https://feeds.bbci.co.uk/news/{}/rss.xml"
FLUX: list[tuple[str, str]] = [
    *[("franceinfo", _F.format(x)) for x in ("titres", "monde", "politique", "economie", "sciences", "sante", "environnement", "sports", "culture")],
    *[("Le Monde", _M.format(x)) for x in ("international", "planete", "economie", "energies", "sciences", "pixels", "intelligence-artificielle", "sante", "afrique")],
    ("RFI", "https://www.rfi.fr/fr/rss"), ("RFI", "https://www.rfi.fr/fr/afrique/rss"), ("France 24", "https://www.france24.com/fr/rss"), ("France 24", "https://www.france24.com/en/rss"),
    ("ONU Info", "https://news.un.org/feed/subscribe/fr/news/all/rss.xml"), ("UN News", "https://news.un.org/feed/subscribe/en/news/all/rss.xml"),
    *[("The Guardian", _G.format(x)) for x in ("world", "environment", "environment/renewableenergy", "science", "technology", "technology/artificialintelligenceai", "business", "sport", "world/africa")],
    *[("BBC", _B.format(x)) for x in ("world", "business", "technology", "science_and_environment", "health", "world/africa")],
    ("BBC Afrique", "https://feeds.bbci.co.uk/afrique/rss.xml"), ("Studio Tamani", "https://www.studiotamani.org/feed"), ("allAfrica", "https://fr.allafrica.com/tools/headlines/rdf/mali/headlines.rdf"), ("Jeune Afrique", "https://www.jeuneafrique.com/feed/"),
    ("Sciences et Avenir", "https://www.sciencesetavenir.fr/rss.xml"), ("ESA", "https://www.esa.int/rssfeed/Our_Activities/Space_Science"), ("MIT News", "https://news.mit.edu/rss/feed"), ("TechCrunch", "https://techcrunch.com/feed/"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"), ("NASA", "https://www.nasa.gov/feed/"), ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
    ("Futura", "https://www.futura-sciences.com/rss/actualites.xml"), ("Le Monde informatique", "https://www.lemondeinformatique.fr/flux-rss/thematique/toutes-les-actualites/rss.xml"),
    ("CERT-FR", "https://www.cert.ssi.gouv.fr/feed/"), ("OMS", "https://www.who.int/rss-feeds/news-english.xml"),
    ("tagesschau", "https://www.tagesschau.de/index~rss2.xml"), ("El País", "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada"), ("ANSA", "https://www.ansa.it/sito/ansait_rss.xml"),
    ("Agência Brasil", "https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml"), ("NOS", "https://feeds.nos.nl/nosnieuwsalgemeen"),
]
# « quelles sont les nouvelles ? » : la une, dans la langue de la question
UNES = {"fr": ("franceinfo", "RFI", "France 24"), "en": ("BBC", "The Guardian", "Al Jazeera"), "de": ("tagesschau",), "es": ("El País",), "it": ("ANSA",), "pt": ("Agência Brasil",), "nl": ("NOS",)}
_LANGUE = {"fr": "actualite actualites nouvelle nouvelles jour monde derniere dernieres aujourd hui infos quoi", "de": "nachrichten heute aktuelle neuigkeiten", "es": "noticias hoy ultimas",
           "it": "notizie oggi ultime", "pt": "hoje ultimas noticia", "nl": "nieuws vandaag laatste"}
_MOIS = ("janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre january february march april may june july august september october november december")
_VIDES = set((" ".join(_LANGUE.values()) + " " + _MOIS + """ news latest today breaking recent recents recente recentes recently current headlines headline update updates info information informations recherche recherches web internet cherche trouve savoir
    developpement developpements development developments evolution avancee avancees annonce annonces semaine week month mois annee year hier yesterday
    le la les un une des de du d l et ou en au aux a sur dans pour par avec sans ce cet cette ces qui que quel quelle quels quelles est sont ete etre fait se sa son ses leur il elle on y plus
    the an of in on for to and or is are was were with about what which who how by from at as it its this that der die das und ist im von zu el los las por para con del il lo gli di che per o os as da do dos das em het een van""").split())
_RECENT = re.compile(r"\b(actualites?|(?:les |quelles )nouvelles|infos du|derni(?:er|ere)s? (?!(?:version|mise|release|lts|stable|theoreme|empereur|roi)\b)|recente?s?|recemment|aujourd hui|cette semaine|"
                     r"ce mois ci|hier|news|headlines|latest|recent(?:ly)?|today|yesterday|this week|breaking|nachrichten|heute|noticias|hoy|notizie|oggi|hoje|nieuws|vandaag)\b")


def recente(q: str) -> bool:
    """La question porte sur ce qui vient de se passer (et pas sur la dernière version d'un logiciel)."""
    s = re.sub(r"[^\w]+", " ", sources.simple(q))
    return bool(_RECENT.search(s) or re.search(rf"\b(?:{_MOIS.replace(' ', '|')}) {time.strftime('%Y')}\b", s))


# mots de l'actualité, en français et en anglais : une question posée dans une langue trouve aussi les articles de l'autre
_PAIRES = """energie energy|renouvelable renewable|solaire solar|eolien wind|nucleaire nuclear|climat climate|rechauffement warming|environnement environment|secheresse drought|inondation flood|incendie fire wildfire|seisme earthquake|ouragan hurricane|
guerre war|paix peace|armee army military|attaque attack|otage hostage|accord deal agreement|sommet summit|frontiere border|refugie refugee|migrant migrant|election election|vote vote|gouvernement government|ministre minister|president president|loi law bill|justice court|proces trial|
economie economy|croissance growth|chomage unemployment|emploi job|prix price|bourse stock market|banque bank|impot tax|petrole oil|gaz gas|or gold|commerce trade|droit tariff|usine factory|voiture car|electrique electric|avion plane aircraft|train train|
sante health|maladie disease|vaccin vaccine|medicament drug medicine|cancer cancer|hopital hospital|epidemie outbreak epidemic|paludisme malaria|chercheur researcher scientist|decouverte discovery|etude study|espace space|fusee rocket|lune moon|planete planet|etoile star|astronomie astronomy galaxie galaxy telescope exoplanete exoplanet|
ia ai|intelligence intelligence|artificielle artificial|robot robot|puce chip|ordinateur computer|logiciel software|cybersecurite cybersecurity|piratage hack hacker|donnee data|telephone phone|reseau network|
football football soccer|coupe cup|finale final|mondial world|joueur player|champion champion|mort dead death|police police|prison jail prison|ecole school|enfant child children|femme woman women|eau water|agriculture farming|cacao cocoa|coton cotton|afrique africa|chine china|
russie russia|allemagne germany|espagne spain|royaume kingdom|etats states|unis united|inde india|japon japan|coree korea|liban lebanon|syrie syria|turquie turkey|egypte egypt|maroc morocco|algerie algeria|tchad chad"""
_MEMES: dict[str, set[str]] = {}
for _g in _PAIRES.replace("\n", "").split("|"):
    for _x in _g.split():
        _MEMES.setdefault(_x, set()).update(_g.split())

# pays suivis de près par RFI : son flux est ajouté quand la question nomme le pays (le nom du pays est la seule chose que l'adresse contient)
_PAYS = "mali senegal côte-d-ivoire burkina-faso niger guinée cameroun rdc tchad togo bénin gabon congo-brazzaville centrafrique madagascar mauritanie maroc algérie tunisie rwanda burundi nigeria ghana soudan haïti ukraine liban iran chine".split()


def _mots(t: str) -> list[str]:
    t = re.sub(r"\b(?:[jJ]|[nN]|[qQ]ue? [jJ])['’]ai\b", " ", t)       # « j'ai » n'est pas « AI »
    return [m[:-1] if len(m) > 4 and m[-1] in "sx" else m for m in re.findall(r"[^\W_]+", sources.simple(t))]


def _utiles(q: str) -> list[str]:
    vides = _VIDES | {v[:-1] for v in _VIDES if len(v) > 4 and v[-1] in "sx"}
    return list(dict.fromkeys(m for m in _mots(q) if len(m) > 1 and m not in vides and not re.fullmatch(r"(?:19|20)\d\d|\d{1,2}", m)))


def _base() -> sqlite3.Connection:
    d = P.home / "cache"
    d.mkdir(parents=True, exist_ok=True)
    b = sqlite3.connect(d / "actualites.db", timeout=5)
    b.execute("CREATE TABLE IF NOT EXISTS a(url TEXT PRIMARY KEY, source TEXT, titre TEXT, resume TEXT, t REAL)")
    b.execute("CREATE TABLE IF NOT EXISTS f(url TEXT PRIMARY KEY, lu REAL)")
    return b


def _quand(s: str) -> float:
    s = (s or "").strip()
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return 0.0
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def _net(t: str | None) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]*>", " ", unescape(t or "")))).strip()


def lire_flux(xml: bytes, source: str) -> list[tuple]:
    """(adresse, source, titre, résumé, date) de chaque article d'un flux RSS ou Atom."""
    if len(xml) > MAX_FLUX or b"<!ENTITY" in xml:
        return []
    try:
        racine = ElementTree.fromstring(xml)
    except (ElementTree.ParseError, ValueError, LookupError):
        return []
    out = []
    for x in racine.iter():
        if x.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        c: dict[str, str] = {}
        for y in x:
            nom = y.tag.rsplit("}", 1)[-1].lower()
            c.setdefault(nom, (y.get("href") or "") if nom == "link" and y.get("href") else y.text or "")
        url, titre = (c.get("link") or "").strip(), _net(c.get("title"))[:300]
        quand = min(_quand(c.get("pubdate") or c.get("published") or c.get("updated") or c.get("date") or ""), time.time())
        if titre and re.match(r"https?://", url):
            out.append((url[:800], source, titre, _net(c.get("description") or c.get("summary"))[:700], quand))
        if len(out) >= MAX_ARTICLES:
            break
    return out


def _flux_pays(q: str) -> list[tuple[str, str]]:
    s = f" {re.sub(r'[^a-z0-9]+', ' ', sources.simple(q))} "
    return [("RFI", f"https://www.rfi.fr/fr/tag/{quote(p)}/rss") for p in _PAYS if f" {sources.simple(p).replace('-', ' ')} " in s][:3]


def _a_lire(q: str) -> list[tuple[str, str]]:
    with closing(_base()) as b:
        lus = dict(b.execute("SELECT url, lu FROM f"))
    return [(n, u) for n, u in FLUX + _flux_pays(q) if not 0 <= time.time() - lus.get(u, 0) < FRAIS_S]


def _garder(essayes: list[str], articles: list[tuple]) -> None:
    ici = time.time()
    with closing(_base()) as b, b:
        b.executemany("INSERT OR REPLACE INTO f VALUES(?,?)", [(u, ici) for u in essayes])     # un flux en panne n'est pas harcelé non plus
        b.executemany("INSERT INTO a VALUES(?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET titre=excluded.titre, resume=excluded.resume", [(*a[:4], a[4] or ici) for a in articles])
        b.execute("DELETE FROM a WHERE t < ?", (ici - GARDE_S,))


async def actualiser(q: str = "") -> None:
    voulus = await asyncio.to_thread(_a_lire, q)
    if not voulus:
        return
    async with httpx.AsyncClient(headers={"User-Agent": sources.MOI}, timeout=6, follow_redirects=True) as c:
        async def un(nom, url):
            try:
                r = await c.get(url)
                return await asyncio.to_thread(lire_flux, r.content, nom) if r.status_code == 200 else []
            except (httpx.HTTPError, httpx.InvalidURL):
                return []
        lus = await asyncio.gather(*[un(n, u) for n, u in voulus])
    if any(lus):      # tout en échec : pas de connexion, on réessaiera à la prochaine question
        await asyncio.to_thread(_garder, [u for _, u in voulus], [a for x in lus for a in x])


def _classer(q: str, n: int) -> list[dict]:
    with closing(_base()) as b:
        lignes = b.execute("SELECT url, source, titre, resume, t FROM a WHERE t > ?", (time.time() - GARDE_S,)).fetchall()
    mots, ici = _utiles(q), time.time()
    if mots:
        sacs = [(set(_mots(x[2])), set(_mots(x[3])), x) for x in lignes]
        sens = {m: _MEMES.get(m, set()) | {m} for m in mots}
        poids = {m: math.log(1 + len(sacs) / (1 + sum(bool(sens[m] & (a | r)) for a, r, _ in sacs))) for m in mots}
        rare = max(mots, key=poids.get)

        def noter(assez):
            for a, r, x in sacs:
                la = [m for m in mots if sens[m] & (a | r)]
                if assez(la, a):
                    yield sum(poids[m] * (3 if sens[m] & a else 1) for m in la) / (1 + (ici - x[4]) / (14 * 86400)), x
        notes = list(noter(lambda la, a: len(la) >= math.ceil(0.6 * len(mots))))
        if not notes and recente(q):       # rien ne parle de tout : ce qui porte sur le mot le plus précis
            notes = list(noter(lambda la, a: bool(sens[rare] & a)))
    else:
        s = set(re.findall(r"\w+", sources.simple(q)))
        langue = max(_LANGUE, key=lambda k: len(s & set(_LANGUE[k].split())))
        if not s & set(_LANGUE[langue].split()):
            langue = "en"
        notes = [(x[4], x) for x in lignes if x[1] in UNES[langue]]
    out, vus, par = [], set(), {}
    for _, (url, source, titre, resume, t) in sorted(notes, key=lambda x: -x[0]):
        if sources.simple(titre) not in vus and (mots or par.get(source, 0) < 2):      # la une : pas un seul média
            par[source] = par.get(source, 0) + 1
            vus.add(sources.simple(titre))
            out.append({"title": titre, "url": url, "snippet": resume, "date": datetime.fromtimestamp(t).strftime("%Y-%m-%d"), "engine": source})
        if len(out) >= n:
            break
    return out


async def chercher(q: str, n: int = 5) -> list[dict]:
    """Articles récents qui parlent de la question ; [] si rien ne correspond ou sans connexion."""
    try:
        await actualiser(q)
        return await asyncio.to_thread(_classer, q, n)
    except (sqlite3.Error, OSError):
        return []        # un index abîmé n'empêche pas de chercher ailleurs


def oublier() -> None:
    try:
        (P.home / "cache" / "actualites.db").unlink(missing_ok=True)
    except OSError:
        pass
