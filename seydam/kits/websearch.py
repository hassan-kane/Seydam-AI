"""Kit Recherche web : la donnée à sa source quand elle existe, sinon un moteur de recherche, puis les pages lues et leurs passages utiles.

Seydam se présente sous son nom. Quand un service demande une vérification anti-robot ou de ralentir, il n'insiste pas et ne la contourne
pas : il le laisse tranquille un moment, essaie autre chose et le DIT, au modèle comme à la personne."""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import time
from html import unescape
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse

import httpx

from .. import actualites, sources, webmemoire
from .docs import html_to_text
from .retrieval import tokenize

HEURE = 3600
PAUSE_S = 600            # après un refus, le moteur public n'est plus sollicité pendant ce temps
MAX_OCTETS = 15_000_000
_repos: dict[str, float] = {}      # moteur → heure à laquelle on pourra lui redemander
_file = asyncio.Semaphore(3)


class Refus(RuntimeError):
    """Le moteur ne veut pas répondre pour l'instant."""


class Note(str):
    """Phrase dite au modèle et, traduite, à la personne. `avis` : à montrer sans qu'elle ait à déplier l'étape."""

    def __new__(cls, t: str, avis: bool = True, **v):
        n = super().__new__(cls, t.format(**v))
        n.t, n.v, n.avis = t, v, avis
        return n

    def vue(self) -> dict:
        return {"t": self.t, "v": self.v, "avis": self.avis}


class Resultats(list):
    """Résultats, avec ce que la personne et le modèle doivent savoir de la recherche."""

    def __init__(self, r=(), notes=()):
        super().__init__(r)
        self.notes: list[Note] = list(notes)


def _clean(s: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


def _real_url(href: str) -> str:
    href = unescape(href)
    if href.startswith("//"):
        href = "https:" + href
    q = parse_qs(urlparse(href).query)
    return unquote(q["uddg"][0]) if "uddg" in q else href


# ── Moteurs ───────────────────────────────────────────────────────────────────
def _au_repos(moteur: str) -> int:
    return max(0, int(_repos.get(moteur, 0) - time.time()))


async def ddg(query: str, n: int = 6) -> list[dict]:
    if _au_repos("duckduckgo"):
        raise Refus("duckduckgo")
    async with httpx.AsyncClient(headers={"User-Agent": sources.MOI}, timeout=10, follow_redirects=True) as c:
        r = await c.post("https://html.duckduckgo.com/html/", data={"q": query, "kl": "fr-fr"})
    page, results = r.text, []
    for bloc in re.split(r'(?=<a[^>]+class="result__a")', page)[1:]:
        m = re.match(r'<a[^>]+?href="([^"]+)"[^>]*>(.*?)</a>', bloc, re.S)
        if not m:
            continue
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', bloc, re.S)
        url = _real_url(m[1])
        if "duckduckgo.com/y.js" in url or not url.startswith("http"):
            continue  # annonces
        results.append({"title": _clean(m[2]), "url": url, "snippet": _clean(sn[1]) if sn else ""})
        if len(results) >= n:
            break
    if not results and (r.status_code in (202, 403, 418, 429) or "anomaly" in page or "captcha" in page.lower()):
        _repos["duckduckgo"] = time.time() + PAUSE_S
        raise Refus("duckduckgo")
    return results


async def searxng(base: str, query: str, n: int = 6) -> list[dict]:
    async with httpx.AsyncClient(timeout=12) as c:
        r = await c.get(base.rstrip("/") + "/search", params={"q": query, "format": "json", "language": "fr"})
        r.raise_for_status()
        return [{"title": x.get("title", ""), "url": x["url"], "snippet": x.get("content", ""), "date": str(x.get("publishedDate") or "")[:10]} for x in r.json().get("results", [])[:n]]


async def brave(cle: str, query: str, n: int = 6) -> list[dict]:
    async with httpx.AsyncClient(timeout=12) as c:
        r = await c.get("https://api.search.brave.com/res/v1/web/search", params={"q": query[:400], "count": n}, headers={"X-Subscription-Token": cle, "Accept": "application/json"})
        r.raise_for_status()
        return [{"title": _clean(x.get("title", "")), "url": x["url"], "snippet": _clean(x.get("description", "")), "date": str(x.get("page_age") or "")[:10]}
                for x in ((r.json().get("web") or {}).get("results") or [])[:n]]


async def tavily(cle: str, query: str, n: int = 6) -> list[dict]:
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post("https://api.tavily.com/search", json={"query": query[:400], "max_results": n, "search_depth": "basic", "include_published_date": True}, headers={"Authorization": f"Bearer {cle}"})
        r.raise_for_status()
        return [{"title": _clean(x.get("title") or ""), "url": x["url"], "snippet": _clean(x.get("content") or "")[:600], "date": _jour(x.get("published_date"))} for x in (r.json().get("results") or [])[:n]]


def _jour(d) -> str:
    t = actualites._quand(str(d or ""))
    return time.strftime("%Y-%m-%d", time.gmtime(t)) if t else ""


A_CLE = {"tavily": ("Tavily", tavily), "brave": ("Brave Search", brave)}


async def wikipedia(query: str, n: int = 4) -> list[dict]:
    """Encyclopédie par son accès officiel, dans les deux langues à la fois ; ce qui ne parle pas du sujet est écarté."""
    mots = {t for t in tokenize(query) if len(t) > 2 and not t.isdigit()}
    propres = {t for i, m in enumerate(re.findall(r"[^\W_][\w.+#-]*", query)) if re.search(r"[A-Z]", m[1:] if not i else m) for t in tokenize(m)}

    async def langue(c, lang):
        r = await c.get(f"https://{lang}.wikipedia.org/w/api.php", params={"action": "query", "list": "search", "srsearch": query, "srlimit": n, "format": "json", "formatversion": 2})
        if r.status_code == 429:
            raise Refus("wikipedia")
        r.raise_for_status()
        out = []
        for h in r.json().get("query", {}).get("search", []):
            vus = set(tokenize(h["title"] + " " + _clean(h.get("snippet", ""))))
            if len(mots & vus) * 2 >= len(mots) and (not propres or propres & vus):
                out.append({"title": f"{h['title']} (Wikipédia, {lang})", "url": f"https://{lang}.wikipedia.org/wiki/{quote(h['title'].replace(' ', '_'))}", "snippet": _clean(h.get("snippet", "")),
                            "date": str(h.get("timestamp") or "")[:10], "_l": lang, "_t": h["title"]})
        return out

    async def texte(c, r):
        lang, t = r.pop("_l"), r.pop("_t")
        try:
            x = await c.get(f"https://{lang}.wikipedia.org/w/api.php", params={"action": "query", "prop": "extracts", "explaintext": 1, "titles": t, "redirects": 1, "format": "json", "formatversion": 2})
            r["excerpt"] = _best_passages(x.json()["query"]["pages"][0].get("extract") or "", query) or r["snippet"]
        except (httpx.HTTPError, ValueError, KeyError, IndexError):
            r["excerpt"] = r["snippet"]
    async with httpx.AsyncClient(headers={"User-Agent": sources.MOI}, timeout=8) as c:
        r = await asyncio.gather(langue(c, "fr"), langue(c, "en"), return_exceptions=True)
        bons = [x for x in r if isinstance(x, list)]
        if not bons:
            raise next((x for x in r if isinstance(x, Refus)), Refus("wikipedia"))
        out = [x for paire in zip(*[b + [None] * (n - len(b)) for b in bons]) for x in paire if x][:n]
        await asyncio.gather(*(texte(c, x) for x in out[:3]))
    for x in out[3:]:
        x.pop("_l"); x.pop("_t")
    return out


# ── Lecture des pages ─────────────────────────────────────────────────────────
async def publique(url: str) -> bool:
    """Une page du web, jamais une adresse de cette machine ou du réseau de la maison ou de l'entreprise."""
    u = urlparse(str(url))
    if u.scheme not in ("http", "https") or not u.hostname or u.hostname.lower() == "localhost" or u.hostname.lower().endswith((".localhost", ".local", ".internal", ".lan", ".home")):
        return False
    try:
        adr = [ipaddress.ip_address(u.hostname)]
    except ValueError:
        try:
            adr = [ipaddress.ip_address(x[4][0].split("%")[0]) for x in await asyncio.get_running_loop().getaddrinfo(u.hostname, None, type=socket.SOCK_STREAM)]
        except (OSError, UnicodeError):
            return True   # nom inconnu d'ici (proxy d'entreprise, ou site absent) : la lecture tranchera
    return all(a.is_global for a in adr)


def date_page(h: str) -> str:
    """Date annoncée par la page elle-même (modification, sinon publication) ; vide si elle n'en donne pas."""
    tete = h[:400_000]
    for rx in (r'(?:article:modified_time|og:updated_time|dateModified|last-modified|DC\.date\.modified)["\'][^>]{0,80}?(?:content|:)\s*=?\s*["\']\s*(\d{4}-\d{2}-\d{2})',
               r'content=["\'](\d{4}-\d{2}-\d{2})[^>]{0,60}(?:modified_time|dateModified)',
               r'(?:article:published_time|datePublished|DC\.date|citation_publication_date|["\']date["\'])["\']?[^>]{0,80}?(?:content|:)\s*=?\s*["\']\s*(\d{4}-\d{2}-\d{2})',
               r'<time[^>]+datetime=["\'](\d{4}-\d{2}-\d{2})'):
        if (m := re.search(rx, tete, re.I)) and "1990" < m[1][:4] and m[1] <= time.strftime("%Y-%m-%d", time.gmtime(time.time() + 86400)):
            return m[1]
    return ""


_ROBOT = re.compile(r"verif(?:y|ying) (?:that )?you are (?:not a bot|human)|performing security verification|checking your browser|are you a robot|enable javascript and cookies to continue|v[ée]rifi\w+ que vous (?:n'[êe]tes pas un robot|[êe]tes humain)|unusual traffic", re.I)


def garde_robot(t: str) -> bool:
    """La page ne montre qu'une vérification anti-robot : on s'arrête là, on ne la passe pas."""
    return len(t) < 2500 and bool(_ROBOT.search(t))


def _corps(h: str) -> str:
    """Le contenu principal d'une page, sans ses menus, quand elle le signale."""
    for rx in (r"<main\b.*?</main>", r"<article\b.*?</article>", r'<div[^>]+(?:role=["\']main|id=["\'](?:content|main)["\']).*'):
        t = "\n\n".join(html_to_text(m[0]) for m in re.finditer(rx, h, re.S | re.I))
        if len(t) > 600:
            return t
    return html_to_text(h)


async def lire_page(c: httpx.AsyncClient, url: str) -> dict:
    """{texte, date, titre, vide} ; « vide » : la page ne montre rien sans un vrai navigateur."""
    rien = {"texte": "", "date": "", "titre": "", "vide": False}
    vu = await asyncio.to_thread(webmemoire.lire, "page", url, HEURE)
    if vu:
        return {**vu[0], "lue": vu[1]}
    try:
        async with _file:
            for _ in range(6):
                if not await publique(url):
                    return rien
                async with c.stream("GET", url, follow_redirects=False) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code >= 400:
                        return rien
                    data = b""
                    async for b in r.aiter_bytes():
                        data += b
                        if len(data) > MAX_OCTETS:
                            break
                    genre, code = r.headers.get("content-type", "").lower(), r.charset_encoding
                break
            else:
                return rien
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, UnicodeError):
        return rien
    if "pdf" in genre or data[:5] == b"%PDF-":
        from .. import office
        try:
            t = await asyncio.to_thread(office.read, "page.pdf", data)
        except Exception:  # noqa: BLE001 - PDF abîmé ou protégé
            t = ""
        p = {"texte": (t or "")[:120_000], "date": "", "titre": "", "vide": False}
    elif "html" in genre or "text" in genre or "json" in genre or not genre:
        try:
            h = data.decode(code or "utf-8", "replace")
        except LookupError:
            h = data.decode("utf-8", "replace")
        t = _corps(h[:1_500_000]) if "<" in h[:2000] else h
        tm = re.search(r"<title[^>]*>(.*?)</title>", h, re.S | re.I)
        p = {"texte": t[:120_000], "date": date_page(h), "titre": _clean(tm[1])[:200] if tm else "", "vide": len(t) < 500 and "<script" in h.lower()}
        if garde_robot(t):
            return {**rien, "robot": True}
    else:
        return rien
    if p["texte"] and not p["vide"]:
        await asyncio.to_thread(webmemoire.garder, "page", url, p)
    return p


def _best_passages(text: str, query: str, budget: int = 1800) -> str:
    """Garde les passages qui parlent le plus de la question ; les lignes courtes (tableaux, horaires) sont lues par groupes."""
    q = set(tokenize(query))
    blocs, court, menus = [], "", set()
    for p in (x.strip() for x in re.split(r"\n+", text)):
        if not p:
            continue
        court = f"{court} · {p}" if court else p
        if len(court) > 160:
            blocs.append(court); court = ""
    if court:
        blocs.append(court)
    vus: dict[str, None] = {}
    for b in blocs:
        vus.setdefault(b[:900])
        if (n := b.count(" · ")) >= 4 and len(b) / (n + 1) < 30 and len(re.findall(r"\d+", b)) < (n + 1) * 0.4:
            menus.add(b[:900])     # suite de mots courts presque sans chiffres : un menu, pas une réponse
    blocs = list(vus)

    def note(p: str) -> float:
        t = tokenize(p)
        return (len(q & set(t)) * 2 + sum(x in q for x in t) * 0.3 + (1 if re.search(r"\d", p) else 0)) / (1 + len(p) / 900) * (0.2 if p in menus else 1) if q & set(t) else 0
    notes = [note(p) for p in blocs]
    for i, p in enumerate(blocs[1:], 1):      # le tableau de chiffres vient souvent juste après la phrase qui l'annonce
        if len(re.findall(r"\d+", p)) >= 4 and notes[i - 1] > 0 and p not in menus:
            notes[i] = max(notes[i], notes[i - 1] * 0.9)
    keep, size = [], 0
    for n, i, p in sorted(((n, i, p) for i, (n, p) in enumerate(zip(notes, blocs))), key=lambda x: (-x[0], x[1])):
        if n <= 0 or size + len(p) > budget and keep:
            break
        keep.append((i, p)); size += len(p)
    return "\n".join(p for _, p in sorted(keep)) or text[:budget]


async def _par_navigateur(url: str) -> dict | None:
    """Dernier recours : la page est ouverte dans le navigateur intégré, sans aucun compte ni mot de passe."""
    from .. import navigateur
    try:
        p = await asyncio.wait_for(asyncio.to_thread(navigateur.lire_page, url), 25)
    except (navigateur.NavError, TimeoutError, asyncio.TimeoutError, OSError):
        return None
    return p if p and not garde_robot(p["texte"]) and await publique(p["url"]) else None


# ── Recherche ─────────────────────────────────────────────────────────────────
def _echec_cle(nom: str, code: int) -> Note:
    if code in (401, 403, 422):
        return Note("{nom} refuse ta clé.", nom=nom)
    if code in (402, 432, 433):
        return Note("Le crédit de ta clé {nom} est épuisé.", nom=nom)
    return Note("{nom} demande de ralentir, ou le quota de ta clé est atteint.", nom=nom) if code == 429 else Note("{nom} ne répond pas.", nom=nom)


async def _chercher(query: str, web: dict, notes: list[Note]) -> tuple[list[dict], str]:
    """(résultats, moteur) : le moteur choisi, puis les autres dont la clé est donnée, puis le moteur public, puis l'encyclopédie. Chaque repli est annoncé."""
    choix = web.get("moteur") or ("searxng" if web.get("searxng") else "public")
    if choix == "searxng" and web.get("searxng"):
        try:
            if r := await searxng(web["searxng"], query):
                return r, "searxng"
            notes.append(Note("Ton moteur SearXNG n'a rien trouvé."))
        except (httpx.HTTPError, ValueError, KeyError):
            notes.append(Note("Ton moteur SearXNG ne répond pas : vérifie qu'il est démarré."))
    for m in [] if choix == "public" else sorted(A_CLE, key=lambda m: m != choix):
        if not (cle := webmemoire.cle(m)):
            continue
        nom, fonction = A_CLE[m]
        try:
            if r := await fonction(cle, query):
                return r, m
            notes.append(Note("{nom} n'a rien trouvé.", nom=nom))
        except httpx.HTTPStatusError as e:
            notes.append(_echec_cle(nom, e.response.status_code))
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            notes.append(Note("{nom} ne répond pas.", nom=nom))
    try:
        if r := await ddg(query):
            return r, "duckduckgo"
    except Refus:
        notes.append(Note("Le moteur de recherche public (DuckDuckGo) refuse pour l'instant les demandes automatiques : Seydam a consulté les flux d'actualité et Wikipédia."))
    except httpx.HTTPError:
        notes.append(Note("Le moteur de recherche public (DuckDuckGo) est injoignable : Seydam a consulté les flux d'actualité et Wikipédia."))
    try:
        # l'année en cours, que les modèles ajoutent à tout, ne ferait remonter que des pages d'actualité
        q = " ".join(actualites._utiles(query)) if actualites.recente(query) else ""
        return await wikipedia(q or re.sub(rf"\b{time.strftime('%Y')}(?:-\d\d){{0,2}}\b", " ", query).strip() or query), "wikipedia"
    except Refus:
        notes.append(Note("Wikipédia demande de ralentir : réessaie dans une minute."))
    except (httpx.HTTPError, ValueError, KeyError):
        notes.append(Note("Wikipédia est injoignable."))
    return [], "wikipedia"


async def web_search(query: str, read: int = 3, web: dict | None = None, source: str | None = None, navigateur: bool = False, seul: bool = False) -> Resultats:
    """Source directe si elle est nommée ou évidente ; sinon moteur, pages lues et passages utiles. `.notes` dit ce qui n'a pas marché."""
    web, notes, query = web or {}, [], (query or "").strip()
    if not query:
        return Resultats(notes=[Note("Recherche vide.")])
    ajoutees = sources.propres(web.get("sources"))
    pistes = [] if seul else sources.deviner(query)
    if source in sources.SOURCES or source in [x["id"] for x in ajoutees]:
        if source in sources.LARGES:
            a, b = await asyncio.gather(sources.interroger(source, query, ajoutees), web_search(query, read, web, None, navigateur, seul=True), return_exceptions=True)
            if isinstance(b, BaseException):
                raise b
            large = a[:3] if isinstance(a, list) else []
            return Resultats([*b[:4], *large], b.notes if not large else [n for n in b.notes if n.t != "Aucun résultat."])
        pistes = [(source, query), *(p for p in pistes if p[0] != source)]    # source mal choisie par le modèle : celle que les mots désignent suit
    for ident, quoi in pistes[:3]:
        nom = sources.NOMS.get(ident) or next(x["nom"] for x in ajoutees if x["id"] == ident)
        try:
            return Resultats(await sources.interroger(ident, quoi, ajoutees))
        except sources.Absent as e:
            if ident == source:      # une piste devinée qui ne donne rien n'intéresse personne
                notes.append(Note("Plusieurs pays portent ce nom : {noms}", False, noms=str(e).split(" : ", 1)[1]) if str(e).startswith("Plusieurs") else Note("{nom} n'a pas cette information.", False, nom=nom))
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, TimeoutError):
            notes.append(Note("{nom} ne répond pas.", nom=nom))
    # ce qui vient de se passer : les flux des médias, en même temps que le moteur
    flux = asyncio.create_task(actualites.chercher(query)) if actualites.recente(query) else None
    cle = f"{web.get('moteur')}|{web.get('searxng')}|{query}"
    vu = await asyncio.to_thread(webmemoire.lire, "recherche", cle, HEURE)
    if vu:
        results, engine = vu[0]
        notes.append(Note("Recherche déjà faite il y a {n} min, relue de mémoire.", False, n=max(1, int((time.time() - vu[1]) / 60))))
    else:
        results, engine = await _chercher(query, web, notes)
        if results and engine in ("duckduckgo", "searxng"):       # les services à clé n'autorisent pas tous à garder leurs résultats
            await asyncio.to_thread(webmemoire.garder, "recherche", cle, [results, engine])
    results = [{**r, "engine": engine} for r in results]
    if flux or engine == "wikipedia":
        articles = await (flux or actualites.chercher(query))
        vues = {r["url"] for r in results}
        articles = [a for a in articles if a["url"] not in vues]
        if engine == "wikipedia":          # sans moteur, l'actualité passe devant l'encyclopédie
            results = [*articles, *results[:0 if len(articles) > 2 else 2 if articles else None]]
        elif articles:
            results, read = [*results[:4], *articles[:3]], read + 2
    if not results:
        return Resultats(notes=[*notes, Note("Aucun résultat.")])
    a_lire = [r for r in results if r["engine"] != "wikipedia"][:read]
    if a_lire:
        async with httpx.AsyncClient(headers={"User-Agent": sources.MOI, "Accept-Language": "fr,en;q=0.8"}, timeout=8) as c:
            pages = await asyncio.gather(*[lire_page(c, r["url"]) for r in a_lire])
        fermees = 0
        for r, p in zip(a_lire, pages):
            if p["vide"] and navigateur:     # au plus une page à la fois, et seulement si la lecture simple n'a rien donné
                if vue := await _par_navigateur(r["url"]):
                    p, r["navigateur"] = {**p, **vue}, True
                    if vue.get("vue"):
                        r["vue"] = vue["vue"]
            r["excerpt"] = _best_passages(p["texte"], query) if p["texte"] else ""
            r["date"] = p["date"] or r.get("date") or ""
            fermees += not p["texte"]
        if fermees:
            notes.append(Note("Pages trouvées mais illisibles : {n} sur {total}. Seul le résumé du moteur est utilisé pour elles.", False, n=fermees, total=len(pages)))
    return Resultats(results, notes)


async def ouvrir(url: str, question: str, navigateur: bool = False) -> Resultats:
    """Lit une page précise, dont l'adresse vient de la personne ou d'un résultat."""
    if not await publique(url):
        return Resultats(notes=[Note("Cette adresse n'est pas une page publique d'Internet : Seydam ne l'ouvre pas ici.")])
    async with httpx.AsyncClient(headers={"User-Agent": sources.MOI, "Accept-Language": "fr,en;q=0.8"}, timeout=12) as c:
        p = await lire_page(c, url)
    r = {"title": p["titre"] or url, "url": url, "snippet": "", "engine": "page"}
    if (p["vide"] or not p["texte"]) and not p.get("robot") and navigateur and (vue := await _par_navigateur(url)):
        p = {**p, **vue}
        r.update(navigateur=True, title=vue.get("titre") or r["title"], **({"vue": vue["vue"]} if vue.get("vue") else {}))
    if not p["texte"]:
        return Resultats(notes=[Note("Ce site demande une vérification anti-robot : Seydam ne la passe pas. Ouvre la page toi-même." if p.get("robot") else "Cette page ne se laisse pas lire (accès refusé, page vide ou site injoignable).")])
    return Resultats([{**r, "date": p["date"], "excerpt": _best_passages(p["texte"], question, 6000)}])
