"""Ce que le modèle garde en tête d'un message à l'autre.

Rien ne disparaît en silence :
- les fichiers joints plus tôt restent transmis (entiers, ou leurs passages utiles à la question en cours) ;
- les actions déjà faites (fichiers lus et modifiés, commandes, résultats) sont rappelées en quelques lignes ;
- quand la conversation dépasse ce que le modèle peut lire, les échanges les plus anciens sont résumés par le modèle
  lui-même. Cela prend quelques secondes, et l'interface le dit ;
- pendant une longue tâche, les anciens résultats d'outils sont abrégés avant d'atteindre la limite du modèle.

Les tailles sont comptées en caractères : environ 3 par token, valeur prudente pour le français et le code.
"""
from __future__ import annotations

import asyncio
import json

import httpx

from . import gouvernance, providers, store

CAR = 3.0                 # caractères par token (prudent)
PART_FICHIERS = 0.4       # part de la place libre laissée aux fichiers joints plus tôt
FICHIER_MAX = 24000       # caractères au plus par ancien fichier
IMAGES_MAX = 2            # anciennes images encore montrées au modèle
GARDE = 0.55              # après un résumé, part de la place occupée par les échanges récents gardés mot pour mot
RECENTS = 4               # derniers résultats d'outils jamais abrégés en premier
CONSIGNE = """Tu tiens la mémoire d'une conversation entre un utilisateur et son assistant. Résume les échanges ci-dessous pour que l'assistant puisse continuer sans rien demander à nouveau.
Garde précisément : ce que l'utilisateur veut et ses préférences, les décisions prises et leurs raisons, les noms de fichiers, de fonctions et de variables, les chiffres, les erreurs rencontrées et leur correction, ce qui reste à faire.
N'invente rien. Écris des puces courtes, dans la langue de la conversation, sans introduction."""


def trace(m: dict) -> str:
    """Actions faites pendant une réponse passée, en quelques lignes (le texte seul de la réponse ne les dit pas)."""
    L = []
    for t in m.get("tools") or []:
        nom, dit = t.get("name") or "", (t.get("summary") or "").strip()
        if nom in ("switch_model", "resume_contexte"):
            continue
        if t.get("command"):
            fin = (t.get("stdout") or "").strip()[-300:] if t.get("exitCode") else ""
            L.append(f"- commande `{t['command'][:160]}` : {dit}" + (f"\n  fin de la sortie : {fin}" if fin else ""))
        elif nom == "run_python":
            L.append(f"- code Python : {dit}" + (f" ; sortie : {(t.get('stdout') or '').strip()[:300]}" if t.get("stdout") else ""))
        elif nom == "run_code":
            L.append(f"- laboratoire : {dit}" + (f" ; sortie : {(t.get('stdout') or '').strip()[:300]}" if t.get("stdout") else ""))
        else:
            L.append(f"- {nom} : {dit}")
    if len(L) > 24:
        L = L[:8] + [f"- … {len(L) - 24} autres actions"] + L[-16:]
    return "\n[Actions que tu as faites pendant cette réponse :\n" + "\n".join(L) + "]" if L else ""


def texte(m: dict) -> str:
    """Un message passé tel que le modèle le relira : son texte, ses pièces jointes nommées, ses actions."""
    from .agent import strip_think
    if m["role"] != "user":
        return strip_think(m.get("content")) + trace(m)
    c = m.get("content") or ""
    if m.get("attachments"):
        c += "\n[pièces jointes : " + ", ".join(a["name"] for a in m["attachments"]) + "]"
    return c


# ── Résumé des échanges anciens ───────────────────────────────────────────────
def resume_valide(conv: dict) -> dict | None:
    """Résumé déjà fait, s'il correspond toujours aux premiers messages (un message corrigé ou supprimé l'annule)."""
    r = conv.get("resume") or {}
    n, msgs = int(r.get("n") or 0), conv.get("messages") or []
    if not r.get("texte") or not 0 < n < len(msgs) or msgs[n - 1].get("ts") != r.get("ts") or len(msgs[n - 1].get("content") or "") != r.get("long"):
        return None
    return r


def a_resumer(conv: dict, place: int) -> int:
    """Nombre de messages du début à résumer pour que le reste tienne dans `place` caractères (0 : tout tient)."""
    msgs = conv["messages"][:-1]
    deja = resume_valide(conv)
    debut = deja["n"] if deja else 0
    tailles = [len(texte(m)) for m in msgs]
    if sum(tailles[debut:]) + len((deja or {}).get("texte", "")) <= place:
        return 0
    reste, n = 0, len(msgs)
    while n > debut and reste + tailles[n - 1] <= place * GARDE:
        n -= 1
        reste += tailles[n]
    while n < len(msgs) and msgs[n]["role"] != "user":  # la partie gardée commence par une question
        n += 1
    return n if n > debut else 0


async def _demander(runtime, corps: dict) -> str:
    cible = gouvernance.pour(runtime, "resume")
    async with httpx.AsyncClient(timeout=providers.timeout_for(runtime)) as c:
        for _ in providers.EFFORTS:
            url, tetes, envoi = providers.request(cible, corps, reflexion=False)
            r = await c.post(url, json=envoi, headers=tetes)
            if not providers.effort_refuse(cible, envoi, r.status_code):
                break
        r.raise_for_status()
        from .agent import strip_think
        return strip_think(gouvernance.reinjecter(r.json()["choices"][0]["message"].get("content") or "", cible)).strip()


async def resumer(conv: dict, runtime: dict, n: int) -> dict:
    """Résume les `n` premiers messages (à la suite du résumé existant), l'enregistre avec la conversation et le renvoie."""
    from . import router
    deja = resume_valide(conv)
    msgs, debut = conv["messages"], deja["n"] if deja else 0
    memoire = deja["texte"] if deja else ""
    bloc = max(6000, int((runtime["ctx"] - 3000) * CAR * 0.7))
    morceaux, cur = [], ""
    for m in msgs[debut:n]:
        t = ("UTILISATEUR : " if m["role"] == "user" else "ASSISTANT : ") + texte(m)
        t = t if len(t) <= bloc // 3 else t[: bloc // 4] + "\n[…]\n" + t[-bloc // 12:]
        if cur and len(cur) + len(t) > bloc:
            morceaux.append(cur); cur = ""
        cur += t + "\n\n"
    if cur:
        morceaux.append(cur)
    for part in morceaux:
        avant = f"Résumé des échanges encore plus anciens, à compléter :\n{memoire}\n\n" if memoire else ""
        memoire = await _demander(runtime, {"messages": [{"role": "system", "content": CONSIGNE}, {"role": "user", "content": avant + "Échanges à résumer :\n\n" + part}],
                                            "max_tokens": 1500, "temperature": 0.2, "chat_template_kwargs": router.reasoning_kwargs(runtime.get("model"), False)})
        if not memoire:
            raise ValueError("résumé vide")
    r = {"n": n, "ts": msgs[n - 1].get("ts"), "long": len(msgs[n - 1].get("content") or ""), "texte": memoire[:9000]}

    def garder():
        frais = store.get(conv["id"]) if conv.get("id") else None
        if frais:
            frais["resume"] = r
            store.save(frais, touch=False)
    await asyncio.to_thread(garder)
    return r


# ── Historique transmis ───────────────────────────────────────────────────────
def historique(conv: dict, place: int, question: str, vision: bool, ouverts: set[str]) -> tuple[list[dict], str]:
    """(messages passés à transmettre, résumé des plus anciens). `place` : caractères disponibles."""
    from .agent import _attachment_path, _attachment_text
    from . import office
    from .kits import data as datakit, docs
    deja = resume_valide(conv)
    msgs = conv["messages"][deja["n"] if deja else 0:-1]
    resume = deja["texte"] if deja else ""
    place -= len(resume)
    textes = [texte(m) for m in msgs]
    libre, images, vus, garde = max(0, place - sum(map(len, textes))), IMAGES_MAX, set(ouverts), []
    fichiers = int(max(libre * 0.8, place * PART_FICHIERS)) if place > 0 else 0
    # fichiers : du plus récent au plus ancien ; un même nom n'est joint qu'une fois (sa dernière version)
    ajouts: dict[int, str] = {}
    pics: dict[int, list] = {}
    for i in range(len(msgs) - 1, -1, -1):
        for a in (msgs[i].get("attachments") or []) if msgs[i]["role"] == "user" else []:
            p = _attachment_path(a)
            if a["name"] in vus or not p.exists():
                continue
            if a["kind"] == "image":
                if vision and images > 0 and place > 1500:
                    pics.setdefault(i, []).append(p); images -= 1; place -= 1500; vus.add(a["name"])
                continue
            if fichiers < 1500:
                continue
            try:
                raw = p.read_bytes()
                if a["kind"] == "data":
                    t = datakit.profile(a["name"], raw) if p.suffix.lower() in (".csv", ".tsv") else office.data_profile(a["name"], raw)
                else:
                    t = _attachment_text(a, p, docs.read_bytes(a["name"], raw) or "", question, limit=min(fichiers, FICHIER_MAX))
            except Exception:  # noqa: BLE001 - fichier devenu illisible : son nom reste cité
                continue
            vus.add(a["name"])
            ajouts[i] = ajouts.get(i, "") + "\n\n" + t
            fichiers -= len(t)
    for i in range(len(msgs) - 1, -1, -1):
        c = textes[i] + ajouts.get(i, "")
        if len(c) > place and i in ajouts:  # le message compte plus que ses fichiers
            c = textes[i]
        if len(c) > place:
            break
        place -= len(c)
        garde.append({"role": msgs[i]["role"], "content": [{"type": "text", "text": c}, *map(_image, pics[i])] if i in pics else c})
    return garde[::-1], resume


def _image(p) -> dict:
    import base64
    mime = {".png": "image/png", ".webp": "image/webp"}.get(p.suffix.lower(), "image/jpeg")
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"}}


# ── Pendant une longue tâche ──────────────────────────────────────────────────
def taille(messages: list[dict], outils: list | None = None) -> int:
    n = len(json.dumps(outils, ensure_ascii=False)) if outils else 0
    for m in messages:
        c = m.get("content")
        n += len(c) if isinstance(c, str) else sum(len(x.get("text") or "") if x.get("type") == "text" else 1500 for x in c or [])
        n += len(m.get("reasoning_content") or "")
        n += sum(len(t["function"].get("arguments") or "") for t in m.get("tool_calls") or [])
    return n


def _court(t: str, n: int, note: str) -> str:
    return t if len(t) <= n + 80 else t[: n * 2 // 3] + f"\n[… {note}]\n" + t[-n // 3:]


court = _court


def alleger(messages: list[dict], place: int, outils: list | None = None) -> int:
    """Abrège sur place les plus anciens résultats d'outils et contenus de fichiers écrits, jusqu'à tenir dans `place`
    caractères. Les derniers résultats sont gardés entiers tant que c'est possible. Renvoie le nombre d'éléments abrégés."""
    trop, n = taille(messages, outils) - place, 0
    if trop <= 0:
        return 0
    idx = [i for i, m in enumerate(messages) if m["role"] == "tool"]
    for zone, garde in ((idx[:-RECENTS], 400), (idx[-RECENTS:-1], 2500), (idx[-1:], 6000)):
        for i in zone:
            if trop <= 0:
                return n
            m = messages[i]
            c = _court(m["content"], garde, "résultat abrégé pour garder de la place : relis le fichier ou relance l'outil si tu en as besoin")
            appel = next((t for x in reversed(messages[:i]) for t in x.get("tool_calls") or [] if t.get("id") == m.get("tool_call_id")), None)
            if garde == 400 and appel:  # contenu écrit dans un fichier : il est sur le disque
                try:
                    a = json.loads(appel["function"].get("arguments") or "{}")
                    b = {k: _court(v, garde, "contenu abrégé, déjà enregistré dans le fichier") if isinstance(v, str) else v for k, v in a.items()} if isinstance(a, dict) else a
                    brut = json.dumps(b, ensure_ascii=False)
                    if len(brut) < len(appel["function"]["arguments"]):
                        trop -= len(appel["function"]["arguments"]) - len(brut)
                        appel["function"]["arguments"] = brut
                except ValueError:
                    pass
            if len(c) < len(m["content"]):
                trop -= len(m["content"]) - len(c)
                m["content"] = c
                n += 1
    return n
