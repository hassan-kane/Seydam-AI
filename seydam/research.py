"""Recherche approfondie : planifie plusieurs requêtes, lit les pages, comble les manques, trie les passages
par pertinence, puis laisse le modèle rédiger un rapport sourcé.

Déroulé (diffusé à l'interface comme une suite d'outils) :
  1. plan       — le modèle propose 4 à 6 requêtes complémentaires (français et anglais) ;
  2. recherche  — toutes les requêtes en parallèle, pages lues et passages utiles extraits ;
  3. relance    — le modèle repère ce qui manque et propose jusqu'à 3 requêtes de plus ;
  4. tri        — passages dédoublonnés et classés par proximité de sens avec la question ;
  5. rédaction  — rapport structuré, chaque affirmation citée [n].
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import AsyncIterator

import httpx
import numpy as np

from .kits import embedder, websearch

NO_SOURCE_RULES = (
    "Mode recherche approfondie, mais la recherche web n'a trouvé aucune source exploitable (services de recherche indisponibles ou bloqués). "
    "Commence par le dire en une phrase, puis réponds avec tes connaissances générales en précisant qu'elles ne sont pas vérifiées et "
    "peuvent être datées. N'écris AUCUNE citation [n] : il n'y a aucune source."
)

REPORT_RULES = (
    "Mode recherche approfondie. Rédige un rapport complet et rigoureux à partir des sources numérotées ci-dessous :\n"
    "1. commence par « En bref » : 3 à 5 points qui répondent directement à la question ;\n"
    "2. puis des sections avec titres (##) qui détaillent, avec chiffres, dates et noms précis ;\n"
    "3. signale les désaccords entre sources et ce qui reste incertain ou non couvert ;\n"
    "4. cite chaque affirmation factuelle avec son numéro [n] ; appuie-toi sur un maximum de sources différentes (au moins 5 si elles sont pertinentes) ; "
    "n'invente aucune source et n'affirme rien qui ne soit dans les sources ;\n"
    "5. si les sources ne suffisent pas pour un point, dis-le plutôt que de deviner."
)


async def _ask_json(port, prompt: str, key: str, limit: int) -> list[str]:
    """`port` : port du moteur local, ou contexte d'exécution du modèle actif (local ou distant, voir providers.request)."""
    import asyncio
    import time
    from . import gouvernance, pilotage
    from .providers import ProviderError, request, tls
    body = {"messages": [{"role": "user", "content": prompt}], "max_tokens": 400, "temperature": 0.2,
            "chat_template_kwargs": {"enable_thinking": False}}
    try:
        # même règle de sortie et même masquage que la conversation ; les requêtes proposées gardent leurs jetons
        # (« [EMAIL_1] ») : une donnée masquée n'est jamais envoyée au moteur de recherche
        target = gouvernance.pour(port, "recherche")
        url, headers, body = request(target, body)
        t0 = time.monotonic()
        async with httpx.AsyncClient(timeout=120, verify=tls(target)) as c:
            r = await c.post(url, json=body, headers=headers)
        await asyncio.to_thread(pilotage.noter, target, r.json(), (time.monotonic() - t0) * 1000, "recherche")
        txt = r.json()["choices"][0]["message"]["content"] or ""
        txt = re.sub(r"<(think|thought)>.*?</\1>", "", txt, flags=re.S)
        m = re.search(r"\{.*\}", txt, re.S)
        items = json.loads(m.group(0)).get(key, []) if m else []
        return [str(q).strip() for q in items if str(q).strip()][:limit]
    except (httpx.HTTPError, ValueError, KeyError, IndexError, AttributeError, TypeError, ProviderError):
        return []


async def plan(port: int, question: str, context: str = "") -> list[str]:
    qs = await _ask_json(port,
        "Tu prépares une recherche documentaire approfondie. Propose de 4 à 6 requêtes de recherche complémentaires, "
        "chacune de 2 à 6 mots-clés (pas de phrase interrogative) et contenant TOUJOURS le sujet principal (ex. « pompe à chaleur coût installation », pas « coût installation ») "
        "(angles différents : définition, chiffres récents, causes, controverses, comparaisons…), certaines en français, certaines en anglais. "
        'Réponds uniquement en JSON : {"queries": ["…", "…"]}\n\n'
        + (f"Contexte de la conversation : {context[:1500]}\n\n" if context else "") + f"Question : {question}", "queries", 6)
    return qs or [question]


async def follow_up(port: int, question: str, found: list[dict]) -> list[str]:
    digest = "\n".join(f"- {r['title']} : {(r.get('excerpt') or r.get('snippet') or '')[:200]}" for r in found[:20])
    return await _ask_json(port,
        "Voici ce qu'une première recherche a trouvé pour la question. Quels aspects importants manquent encore ? "
        "Propose au plus 3 requêtes de 2 à 6 mots-clés, contenant toujours le sujet principal, pour les couvrir, ou une liste vide si c'est suffisant. "
        'Réponds uniquement en JSON : {"queries": ["…"]}\n\n'
        f"Question : {question}\n\nTrouvé :\n{digest}", "queries", 3)


def rank(question: str, results: list[dict], budget_chars: int) -> list[dict]:
    """Dédoublonne par URL puis classe par proximité de sens avec la question (repli : ordre d'arrivée)."""
    seen, uniq = set(), []
    for r in results:
        key = (r.get("url") or r["title"]).split("#")[0]
        if key in seen or not (r.get("excerpt") or r.get("snippet")):
            continue
        seen.add(key); uniq.append(r)
    texts = [f"title: {r['title']} | text: {(r.get('excerpt') or r.get('snippet'))[:2000]}" for r in uniq]
    vecs = embedder.embed([f"task: search result | query: {question}"] + texts) if uniq else None
    if vecs is not None and len(vecs) == len(uniq) + 1:
        sims = vecs[1:] @ vecs[0]
        order = list(np.argsort(-sims))
        for i, s in enumerate(sims):
            uniq[i]["relevance"] = round(float(s), 3)
        uniq = [uniq[i] for i in order]
    out, used = [], 0
    for r in uniq:
        size = len(r.get("excerpt") or r.get("snippet") or "")
        if used + size > budget_chars:
            continue
        out.append(r); used += size
    return out


async def run(port: int, question: str, web: dict | None, budget_chars: int, context: str = "", navigateur: bool = False) -> AsyncIterator[dict]:
    """Événements tool_start/tool_end pour l'interface, puis {"type": "research_done", "results": [...]}."""
    yield {"type": "tool_start", "name": "research_plan", "args": {"query": question[:120]}}
    queries = await plan(port, question, context)
    yield {"type": "tool_end", "name": "research_plan", "summary": f"{len(queries)} recherches : " + " · ".join(queries)}

    gate = asyncio.Semaphore(1)  # une recherche à la fois : les services publics (Wikipédia) limitent les rafales

    async def one(q: str) -> list[dict]:
        try:
            async with gate:
                res = await websearch.web_search(q, read=4, web=web, navigateur=navigateur)
        except Exception:  # une recherche qui échoue ne doit pas faire échouer le rapport
            res = []
        for r in res:
            r["query"] = q
        return res

    found: list[dict] = []
    for round_queries in (queries, None):
        if round_queries is None:
            yield {"type": "tool_start", "name": "research_gaps", "args": {}}
            round_queries = await follow_up(port, question, found)
            yield {"type": "tool_end", "name": "research_gaps",
                   "summary": ("compléments : " + " · ".join(round_queries)) if round_queries else "rien d'important ne manque"}
            if not round_queries:
                break
        for q in round_queries:
            yield {"type": "tool_start", "name": "web_search", "args": {"query": q}}
        batches = await asyncio.gather(*[one(q) for q in round_queries])
        for q, res in zip(round_queries, batches):
            found += res
            eng = res[0]["engine"] if res else "web"
            notes = [n.vue() for n in getattr(res, "notes", [])]
            yield {"type": "tool_end", "name": "web_search", "summary": f"{len(res)} résultat{'s' if len(res) > 1 else ''} ({eng})", "notes": notes}

    yield {"type": "tool_start", "name": "research_rank", "args": {}}
    ranked = await asyncio.to_thread(rank, question, found, budget_chars)
    yield {"type": "tool_end", "name": "research_rank", "summary": f"{len(ranked)} passages retenus sur {len(found)} pages trouvées"}
    yield {"type": "research_done", "results": ranked}
