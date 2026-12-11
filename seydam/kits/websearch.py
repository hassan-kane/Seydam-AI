"""Kit Recherche web : DuckDuckGo (version HTML), lecture des pages, extraits pertinents et sources citées."""
from __future__ import annotations

import asyncio
import re
from html import unescape
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from .docs import html_to_text
from .retrieval import tokenize

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def _clean(s: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


def _real_url(href: str) -> str:
    href = unescape(href)
    if href.startswith("//"):
        href = "https:" + href
    q = parse_qs(urlparse(href).query)
    return unquote(q["uddg"][0]) if "uddg" in q else href


async def ddg(query: str, n: int = 6) -> list[dict]:
    async with httpx.AsyncClient(headers={"User-Agent": UA}, timeout=12, follow_redirects=True) as c:
        r = await c.post("https://html.duckduckgo.com/html/", data={"q": query, "kl": "fr-fr"})
        page = r.text
        results = []
        for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?(?:class="result__snippet"[^>]*>(.*?)</a>)?', page, re.S):
            url = _real_url(m[1])
            if "duckduckgo.com/y.js" in url or not url.startswith("http"):
                continue  # annonces
            results.append({"title": _clean(m[2]), "url": url, "snippet": _clean(m[3] or "")})
            if len(results) >= n:
                break
        if not results and ("anomaly" in page or "captcha" in page.lower()):
            raise RuntimeError("DuckDuckGo demande une vérification anti-robot ; réessaie dans quelques minutes.")
        return results


async def _fetch_text(c: httpx.AsyncClient, url: str) -> str:
    try:
        r = await c.get(url)
        if "html" not in r.headers.get("content-type", "") and "text" not in r.headers.get("content-type", ""):
            return ""
        return html_to_text(r.text[:800_000])
    except httpx.HTTPError:
        return ""


def _best_passages(text: str, query: str, budget: int = 1800) -> str:
    """Garde les paragraphes qui parlent le plus de la question."""
    q = set(tokenize(query))
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if len(p.strip()) > 60]
    scored = sorted(((sum(1 for t in tokenize(p) if t in q) / (1 + len(p) / 600), i, p) for i, p in enumerate(paras)), reverse=True)
    keep, size = [], 0
    for s, i, p in scored:
        if s <= 0 or size > budget:
            break
        keep.append((i, p[:700])); size += min(len(p), 700)
    return "\n".join(p for _, p in sorted(keep)) or text[:budget]


WIKI_UA = "SeydamAI/1.0 (assistant local open source)"


async def _wiki_get(c: httpx.AsyncClient, lang: str, params: dict) -> dict:
    """Appel à l'API Wikipédia ; si le service demande de ralentir (429), on attend un peu et on réessaie une fois."""
    for wait in (0, 2, 5):
        if wait:
            await asyncio.sleep(wait)
        try:
            r = await c.get(f"https://{lang}.wikipedia.org/w/api.php", params={**params, "format": "json"})
            if r.status_code == 200:
                return r.json()
        except (httpx.HTTPError, ValueError):
            pass
    return {}


async def wikipedia(query: str, n: int = 5) -> list[dict]:
    """Repli quand DuckDuckGo refuse : API publique de Wikipédia (fr puis en)."""
    out = []
    async with httpx.AsyncClient(headers={"User-Agent": WIKI_UA}, timeout=10) as c:
        for lang in ("fr", "en"):
            j = await _wiki_get(c, lang, {"action": "query", "list": "search", "srsearch": query, "srlimit": n, "utf8": 1})
            for h in j.get("query", {}).get("search", []):
                out.append({"title": h["title"] + f" — Wikipédia ({lang})", "url": f"https://{lang}.wikipedia.org/wiki/{h['title'].replace(' ', '_')}",
                            "snippet": _clean(h.get("snippet", "")), "_wiki": (lang, h["title"])})
            if len(out) >= 3:
                break
        for r in out[:3]:
            lang, title = r.pop("_wiki")
            j = await _wiki_get(c, lang, {"action": "query", "prop": "extracts", "explaintext": 1, "titles": title, "redirects": 1})
            page = next(iter(j.get("query", {}).get("pages", {}).values()), {})
            r["excerpt"] = _best_passages(page.get("extract", ""), query) if page.get("extract") else r["snippet"]
        for r in out[3:]:
            r.pop("_wiki", None); r["excerpt"] = ""
    return out[:n]


async def searxng(base: str, query: str, n: int = 6) -> list[dict]:
    async with httpx.AsyncClient(timeout=12) as c:
        r = await c.get(base.rstrip("/") + "/search", params={"q": query, "format": "json", "language": "fr"})
        r.raise_for_status()
        return [{"title": x.get("title", ""), "url": x["url"], "snippet": x.get("content", "")} for x in r.json().get("results", [])[:n]]


async def web_search(query: str, read: int = 3, searx: str | None = None) -> list[dict]:
    """Ordre : SearXNG (si configuré) → DuckDuckGo → Wikipédia. Renvoie aussi le moteur utilisé."""
    results, engine = [], "duckduckgo"
    if searx:
        try:
            results, engine = await searxng(searx, query), "searxng"
        except (httpx.HTTPError, ValueError):
            results = []
    if not results:
        try:
            results, engine = await ddg(query), "duckduckgo"
        except (RuntimeError, httpx.HTTPError):
            results = []
    if not results:
        results = await wikipedia(query)
        for r in results:
            r["engine"] = "wikipedia"
        return results
    async with httpx.AsyncClient(headers={"User-Agent": UA, "Accept-Language": "fr,en;q=0.8"}, timeout=8, follow_redirects=True) as c:
        texts = await asyncio.gather(*[_fetch_text(c, r["url"]) for r in results[:read]])
    for r, t in zip(results, texts):
        r["excerpt"] = _best_passages(t, query) if t else ""
        r["engine"] = engine
    return results
