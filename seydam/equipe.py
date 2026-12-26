"""Plusieurs agents en parallèle sur un même dossier (Atelier et Studio), sans qu'ils se gênent.

- L'agent principal découpe le travail (outil `equipe`) ; chaque équipier reçoit une copie privée du dossier et y travaille
  seul. Le vrai dossier ne bouge pas pendant ce temps : arrêter la réponse n'abîme rien.
- À la fin, Seydam rassemble fichier par fichier, à partir de la version de départ. Deux équipiers qui ont touché des endroits
  différents d'un même fichier : les deux changements sont gardés. Le même endroit : rien n'est écrasé, la seconde version
  est rendue à l'agent principal, qui tranche.
- Écrire dans une copie ne demande rien ; le rassemblement suit le niveau d'accord du dossier, et chaque fichier repris est
  sauvegardé et annulable. Les commandes suivent les règles habituelles.
- Un équipier en échec n'apporte rien : on ne reprend pas un travail à moitié fait.
- Moteur local : autant d'équipiers à la fois qu'il a de places libres, les autres attendent leur tour.
"""
from __future__ import annotations

import asyncio
import difflib
import os
import re
import shutil
import tempfile
import time
import uuid
from contextlib import aclosing
from pathlib import Path

from . import allure
from .config import P
from .workspace import SKIP_DIRS, Workspace, WorkspaceError, _diff

MAX_AGENTS = 4
A_LA_FOIS = 3                      # modèles distants : appels simultanés
MAX_OCTETS = 300 * 1024 * 1024     # dossier copié, hors dépendances
MAX_FICHIERS = 20_000
DUREE_MAX = 40 * 60                # par équipier
ATTENTES = (20, 60)                # secondes avant de reprendre un équipier coupé par la limite d'appels du fournisseur
PREFIXE = "seydam-equipe-"
NOM = "equipe"

DEMANDE = re.compile(r"\b(plusieurs|deux|trois|quatre|[2-4])\s+agents\b|\bagents?\s+en\s+parall[eè]le|\ben\s+[ée]quipe\b"
                     r"|\b(several|multiple|two|three|four|parallel)\s+agents\b|\bagents\s+in\s+parallel\b", re.I)

OUTIL = {"type": "function", "function": {
    "name": NOM,
    "description": "Fait travailler 2 à 4 agents en même temps, chacun dans sa propre copie du dossier, puis rassemble leurs fichiers dans le "
                   "vrai dossier. Pour des parties INDÉPENDANTES d'un même travail. Les agents ne se voient pas et ne voient pas la conversation.",
    "parameters": {"type": "object", "properties": {
        "contexte": {"type": "string", "description": "ce que tous doivent savoir : but, conventions, noms et formats partagés entre les parties"},
        "agents": {"type": "array", "minItems": 2, "maxItems": MAX_AGENTS, "items": {"type": "object", "properties": {
            "titre": {"type": "string", "description": "nom court de la partie, ex. « Page d'accueil »"},
            "consigne": {"type": "string", "description": "travail complet et précis, compréhensible seul : quoi faire, résultat attendu"},
            "fichiers": {"type": "array", "items": {"type": "string"}, "description": "fichiers ou dossiers que cet agent peut créer ou modifier"}},
            "required": ["titre", "consigne"]}}},
        "required": ["agents"]}}}

RAPPEL = "\n\n[« Plusieurs agents » est activé par la personne : ton prochain appel est equipe, avec une part indépendante par agent. Donne à chacun ce que tu viens de lire d'utile. Pour une analyse, personne ne crée, ne modifie ni ne déplace de fichier : le résultat est ta réponse.]"
# Bouton « Plusieurs agents » activé : la personne a choisi, le modèle ne décide plus à sa place.
VOULUE = ("\nLa personne a activé « Plusieurs agents » pour cette demande : après un seul coup d'œil au dossier, appelle equipe avec une part par agent, "
          "au lieu de faire le travail toi-même. Seule exception : une question à laquelle tu réponds sans outil.")
CONSIGNE = (
    "\n\n## Plusieurs agents\nL'utilisateur veut faire travailler plusieurs agents en même temps. Lis d'abord ce qu'il faut pour découper, "
    "puis appelle l'outil equipe UNE fois avec 2 à 4 parties indépendantes, chacune avec ses propres fichiers : deux agents ne doivent pas "
    "écrire au même endroit. Décide toi-même des noms, formats et conventions que les parties partagent et mets-les dans contexte. "
    "Ce qui dépend du résultat des autres, garde-le pour toi, après. Quand l'équipe a fini, relis, assemble, lance les tests ou la page, "
    "corrige, puis résume. Si le travail est trop petit ou ne se découpe pas, dis-le en une phrase et fais-le seul."
)

ROLE = (
    "Tu es l'un des {n} agents d'une équipe. Ta partie : « {titre} ». Tu travailles dans une copie privée du projet ; tes fichiers seront "
    "rassemblés avec ceux des autres à la fin.\n- Fais seulement ta partie, entièrement.\n{fichiers}"
    "- Les autres parties sont faites en ce moment par d'autres : {autres}. Ne les fais pas, même si leurs fichiers te manquent.\n"
    "- Les dépendances installées (node_modules, environnements Python) ne sont pas dans ta copie : n'en installe pas ; vérifie ce qui peut l'être sans elles.\n"
    "- Personne ne peut te répondre : décide, et note tes choix.\n"
    "- S'il s'agit d'analyser, de comparer ou de proposer : ne crée, ne modifie et ne déplace aucun fichier, donne tes constats dans ton résumé.\n"
    "- Termine par un résumé court : ce qui est fait, ce que les autres parties doivent savoir (noms, formats), ce qui reste."
)

REPRISE = ("\n\nUne première tentative a été coupée avant la fin. Regarde les fichiers déjà présents dans le dossier, garde ce qui est bon et "
           "termine ta partie.")
PASSAGER = re.compile(r"quota dépassé|saturé", re.I)


class EquipeError(Exception):
    """Demande impossible (parties manquantes, dossier trop gros…)."""


def demandee(texte: str) -> bool:
    return bool(DEMANDE.search(texte or ""))


def lire_parties(args: dict) -> list[dict]:
    out = []
    for a in args.get("agents") or [] if isinstance(args.get("agents"), list) else []:
        if isinstance(a, dict) and str(a.get("consigne") or "").strip():
            f = a.get("fichiers") if isinstance(a.get("fichiers"), list) else []
            out.append({"titre": str(a.get("titre") or f"Partie {len(out) + 1}").strip()[:80], "consigne": str(a["consigne"]).strip(),
                        "fichiers": [str(x)[:200] for x in f][:30]})
    if len(out) < 2:
        raise EquipeError("il faut au moins deux agents, chacun avec un titre et une consigne")
    if len(out) > MAX_AGENTS:
        raise EquipeError(f"{MAX_AGENTS} agents au plus")
    return out


# ── Copies ───────────────────────────────────────────────────────────────────
def fichiers_de(root: Path) -> dict[str, Path]:
    """Fichiers du projet, par chemin relatif : ni dépendances, ni caches, ni liens (jamais suivis hors du dossier)."""
    out = {}
    for d, sous, noms in os.walk(root):
        sous[:] = [s for s in sous if s not in SKIP_DIRS and not s.startswith(".seydam") and not _lien(Path(d) / s)]
        for n in noms:
            p = Path(d) / n
            if not _lien(p):
                out[p.relative_to(root).as_posix()] = p
    return out


def _lien(p: Path) -> bool:
    try:
        return p.is_symlink() or bool(getattr(p.lstat(), "st_reparse_tag", 0) in (0xA000000C, 0xA0000003))  # lien ou jonction Windows
    except OSError:
        return True


def copier(root: Path, n: int) -> tuple[Path, Path, list[Path]]:
    """(dossier temporaire, version de départ, copies des agents)."""
    _menage()
    fs = fichiers_de(root)
    if len(fs) > MAX_FICHIERS or sum(p.stat().st_size for p in fs.values()) > MAX_OCTETS:
        raise EquipeError(f"dossier trop gros pour en faire des copies ({MAX_OCTETS // 1048576} Mo et {MAX_FICHIERS} fichiers au plus)")
    tmp = Path(tempfile.mkdtemp(prefix=PREFIXE)).resolve()  # lisible par ce seul compte
    try:
        dossiers = [tmp / k / root.name for k in ("0", *(str(i + 1) for i in range(n)))]
        for d in dossiers:
            d.mkdir(parents=True)
            for rel, p in fs.items():
                (d / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, d / rel)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return tmp, dossiers[0], dossiers[1:]


def _menage(age: float = 86400) -> None:
    """Copies laissées par un arrêt brutal du serveur : effacées après un jour."""
    for d in Path(tempfile.gettempdir()).glob(PREFIXE + "*"):
        try:
            if d.is_dir() and time.time() - d.stat().st_mtime > age:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


# ── Rassemblement ────────────────────────────────────────────────────────────
def _lire(p: Path | None) -> bytes | None:
    try:
        return p.read_bytes() if p and p.is_file() else None
    except OSError:
        return None


def changements(base: Path, copie: Path) -> dict[str, bytes | None]:
    """Ce qu'un agent a changé : chemin → nouveau contenu (None : supprimé)."""
    a, b = fichiers_de(base), fichiers_de(copie)
    out = {}
    for rel in sorted({*a, *b}):
        x, y = _lire(a.get(rel)), _lire(b.get(rel))
        if x != y:
            out[rel] = y
    return out


def _blocs(base: list[str], autre: list[str]) -> list[tuple[int, int, list[str]]]:
    return [(i1, i2, autre[j1:j2]) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, autre, autojunk=False).get_opcodes() if op != "equal"]


def fusion3(base: bytes, a: bytes, b: bytes) -> bytes | None:
    """Réunit deux versions d'un texte parties de `base`. None : même endroit changé des deux côtés, ou fichier binaire."""
    try:
        tb, ta, tc = (x.decode("utf-8") for x in (base, a, b))
    except UnicodeDecodeError:
        return None
    if "\0" in tb + ta + tc:
        return None
    lb = tb.splitlines(keepends=True)
    ba, bb = _blocs(lb, ta.splitlines(keepends=True)), _blocs(lb, tc.splitlines(keepends=True))
    tous = list(ba)
    for bloc in bb:
        if bloc in ba:   # même changement des deux côtés
            continue
        i1, i2, _ = bloc
        if any(i1 < k2 and k1 < i2 or i1 == k1 or (i1 == i2 and k1 <= i1 <= k2) or (k1 == k2 and i1 <= k1 <= i2) for k1, k2, _t in ba):
            return None
        tous.append(bloc)
    out, pos = [], 0
    for i1, i2, lignes in sorted(tous, key=lambda x: (x[0], x[1])):
        out += lb[pos:i1] + lignes
        pos = i2
    return "".join(out + lb[pos:]).encode("utf-8")


def rassembler(root: Path, base: Path, faits: list[tuple[int, dict[str, bytes | None]]]) -> tuple[dict[str, dict], list[dict]]:
    """(fichiers à poser : chemin → {avant, apres, agents}, conflits : [{agent, path, avant, version}]). N'écrit rien."""
    plan: dict[str, dict] = {}
    conflits = []
    for n, chg in faits:
        for rel, version in chg.items():
            depart = _lire(base / rel)
            e = plan.get(rel)
            if e is None:
                reel = _lire(root / rel)
                e = {"avant": reel, "apres": reel, "agents": []}
            actuel = e["apres"]
            if actuel == version or actuel == depart:
                e["apres"] = version
            else:
                uni = fusion3(depart if depart is not None else b"", actuel, version) if None not in (actuel, version) and depart is not None else None
                if uni is None:
                    conflits.append({"agent": n, "path": rel, "avant": depart, "version": version})
                    continue
                e["apres"] = uni
            e["agents"].append(n)
            plan[rel] = e
    return {r: e for r, e in plan.items() if e["avant"] != e["apres"]}, conflits


def _texte(b: bytes | None) -> str:
    if b is None:
        return ""
    return "(fichier binaire)" if b"\0" in b[:8000] else b.decode("utf-8", "replace")


def diff(rel: str, avant: bytes | None, apres: bytes | None) -> str:
    return _diff(_texte(avant), _texte(apres), rel)


# ── Travail ──────────────────────────────────────────────────────────────────
def _message(p: dict, contexte: str) -> str:
    return (f"Contexte commun :\n{contexte.strip()}\n\n" if contexte.strip() else "") + f"Ta partie : {p['titre']}\n\n{p['consigne']}"


class _Places:
    """Équipiers en même temps. Le moteur local garde sa file d'attente : on ne prend que ses places libres."""

    def __init__(self, remote: bool, n: int):
        from .taches import TACHES
        self.moteur, self.pris = TACHES.moteur, 0
        if not remote and not self.moteur.excl and not self.moteur.file:
            self.pris = max(0, min(n - 1, self.moteur._cap() - self.moteur.used))
            self.moteur.used += self.pris
        self.n = min(n, A_LA_FOIS) if remote else 1 + self.pris

    def rendre(self) -> None:
        for _ in range(self.pris):
            self.moteur.rendre()
        self.pris = 0


ANALYSE = re.compile(r"^\W*(?:/\w+\s+)?(?:peux-tu |pourrais-tu |s'il te pla[iî]t,? )?(?:analyse|analyser|compare|comparer|explique|résume|examine|audite|évalue|étudie|décris|inspecte|analy[sz]e|compare|explain|review|summari[sz]e)\b", re.I)
ECRIRE = re.compile(r"\b(?:corrige|modifie|cré[ée]|écris|range|renomme|déplace|supprime|ajoute|applique|refais|répare|rédige|génère|enregistre|fix|write|create|edit|move|add|apply)", re.I)


def lecture_seule(texte: str) -> bool:
    """La personne demande un avis sur le dossier, pas des changements : les agents lisent, ils ne touchent à rien."""
    return bool(ANALYSE.search(texte or "")) and not ECRIRE.search(texte or "")


async def _equipier(i: int, p: dict, parties: list[dict], copie: Path, uid: str, contexte: str, conv: dict, state: dict, runtime: dict,
                    settings: dict, policy: str, feu: asyncio.Semaphore, fiche: dict, sortie: asyncio.Queue, pool: list) -> None:
    """Un agent complet dans sa copie. Sa fiche est tenue à jour ; ses demandes d'accord remontent telles quelles."""
    from . import agent
    async with feu:
        ici = pool.pop(0) if pool else runtime      # moteur de cette machine, ou d'une machine reliée
        fiche["etat"] = "travail"
        await sortie.put(None)
        autres = " ; ".join(f"« {x['titre']} »" for x in parties if x is not p)
        role = ROLE.format(n=len(parties), titre=p["titre"], autres=autres,
                           fichiers=f"- Tes fichiers : {', '.join(p['fichiers'])}. N'en modifie pas d'autres sans nécessité.\n" if p["fichiers"] else "")
        moi = {"id": f"{uid}-{i + 1}", "owner": conv.get("owner"), "label": conv.get("label"), "title": p["titre"],
               "messages": [{"role": "user", "content": _message(p, contexte)}]}
        reg = {k: settings.get(k) for k in ("temperature", "thinking", "maxTokens", "uiLang") if settings.get(k) is not None}
        reg |= {"equipier": True, "noConnectedTools": True, "system": role,
                "workspace": {"path": str(copie), "policy": "readonly" if lecture_seule(agent._last_user_text(conv)) else "all" if policy == "all" else "edits", "mode": "libre"}}
        kits = {k: bool(v) and k in ("web", "knowledge") for k, v in (state.get("kits") or {}).items()}
        rt = {**ici, "gouv": dict(runtime.get("gouv") or {})}  # suivi d'envoi à soi, table de masquage partagée
        texte, erreur, coupe = "", None, False

        async def essais():
            """Coupé par la limite d'appels ou un modèle saturé : on attend, puis il reprend dans sa copie, là où il en était."""
            nonlocal erreur, coupe, texte
            for pause in (*ATTENTES, None):
                erreur, coupe = None, False
                async with aclosing(agent.run(moi, {**state, "kits": kits}, rt, reg)) as suite:
                    async for ev in suite:
                        yield ev
                if not coupe or pause is None:
                    return
                texte = ""
                if ici is not runtime and rt.get("id") == ici.get("id"):      # machine reliée perdue : il continue ici, tout de suite
                    g = rt.get("gouv"); rt.clear(); rt.update({**runtime, "gouv": g})
                else:
                    fiche.update(etat="pause", action="", cible="")
                    await sortie.put(None)
                    await asyncio.sleep(pause)
                fiche["etat"] = "travail"
                moi["messages"] = [{"role": "user", "content": _message(p, contexte) + REPRISE}]
                await sortie.put(None)

        gen = essais()
        duree = int(DUREE_MAX * allure.facteur(allure.de(state, runtime, True)))  # machine lente : plus de temps, jamais coupé pour ça
        try:
            async with asyncio.timeout(duree):
                async for ev in gen:
                    k = ev["type"]
                    if k == "delta":
                        texte += ev["text"]
                        continue
                    if k == "replace":
                        texte = ev["text"]
                        continue
                    if k == "round":
                        texte = ""  # seul le dernier texte (le résumé) est rendu à l'agent principal
                        continue
                    if k == "tool_start":
                        a = ev.get("args") or {}
                        fiche.update(action=ev["name"], cible=str(a.get("path") or a.get("command") or a.get("query") or "")[:120])
                    elif k == "tool_end":
                        fiche["etapes"] += 1
                    elif k == "approval":
                        fiche["etat"] = "accord"
                        await sortie.put({**ev, "agent": p["titre"]})
                    elif k == "approval_done":
                        fiche["etat"] = "travail"
                        await sortie.put(ev)
                    elif k == "error":
                        erreur = str(ev.get("error") or "erreur")
                        coupe = bool(ev.get("sature") or ev.get("unreachable") or PASSAGER.search(erreur))
                    else:
                        continue
                    await sortie.put(None)
        except TimeoutError:
            erreur = f"arrêté après {duree // 60} minutes"
        except (OSError, ValueError, KeyError, WorkspaceError) as e:
            erreur = str(e) or type(e).__name__
        finally:
            await gen.aclose()
            pool.append(ici)
        fiche.update(etat="erreur" if erreur else "fini", action="", cible="", resume=(erreur or texte.strip())[:4000])
        await sortie.put(None)


async def lancer(args: dict, ws: Workspace, conv: dict, state: dict, runtime: dict, settings: dict, policy: str, pending: dict):
    """Événements de l'équipe (suivi, demandes d'accord), puis le couple (texte pour l'agent principal, événement de fin)."""
    try:
        parties = lire_parties(args)
        tmp, base, copies = await asyncio.to_thread(copier, ws.root, len(parties))
    except (EquipeError, OSError) as e:
        yield f"Erreur : {e}. Corrige l'appel, ou fais le travail seul.", {"summary": f"équipe non lancée : {e}"}
        return
    uid = "equipe-" + uuid.uuid4().hex[:10]
    fiches = [{"titre": p["titre"], "etat": "attente", "action": "", "cible": "", "etapes": 0, "resume": "", "fichiers": [], "conflits": []} for p in parties]
    vue = lambda: {"type": "equipe", "places": places.n, "agents": [{**f, "resume": f["resume"][:600]} for f in fiches]}  # noqa: E731
    places = _Places(bool(runtime.get("remote")), len(parties))
    pool = [runtime] * places.n
    if len(pool) < len(parties):
        from . import machines, server
        for m in machines.libres(state, {x["id"] for x in server.allowed_models(state)}, (runtime.get("gouv") or {}).get("label"), runtime.get("id"),
                                 minimum=machines._qualite(state, runtime.get("id") or "") - machines.ECART_QUALITE):
            if rt := server.RT.ctx_for(m["id"]):
                pool += [rt] * min(m["libre"], len(parties) - len(pool), A_LA_FOIS)
    places.n = max(places.n, len(pool))
    feu, sortie = asyncio.Semaphore(places.n), asyncio.Queue()
    taches = [asyncio.create_task(_equipier(i, p, parties, copies[i], uid, str(args.get("contexte") or ""), conv, state, runtime, settings,
                                            policy, feu, fiches[i], sortie, pool)) for i, p in enumerate(parties)]
    fin = asyncio.gather(*taches, return_exceptions=True)
    fin.add_done_callback(lambda _f: sortie.put_nowait(False))
    try:
        yield vue()
        while (ev := await sortie.get()) is not False:
            if ev:
                yield ev
            yield vue()
        for f, r in zip(fiches, fin.result()):
            if isinstance(r, BaseException):  # imprévu : cet équipier n'apporte rien, les autres restent valables
                f.update(etat="erreur", resume=str(r) or type(r).__name__)
        faits = [(i, await asyncio.to_thread(changements, base, copies[i])) for i, f in enumerate(fiches) if f["etat"] == "fini"]
        plan, conflits = await asyncio.to_thread(rassembler, ws.root, base, faits)
        refus = {}
        for rel in list(plan):
            if ws.guard and (non := ws.guard(rel, "write_file")):
                refus[rel] = non
                plan.pop(rel)
        oui = True
        if plan and policy == "ask":
            aid = uuid.uuid4().hex[:12]
            from . import agent
            pending[aid] = {"event": asyncio.Event(), "ok": False, "always": False, "qui": agent.demandeur()}
            tout = "\n".join(diff(r, e["avant"], e["apres"]) for r, e in plan.items())
            yield {"type": "approval", "id": aid, "name": NOM, "args": {}, "preview": {"target": " · ".join(plan)[:300], "diff": tout[:60000]}}
            try:
                await asyncio.wait_for(pending[aid]["event"].wait(), timeout=1800)
            except asyncio.TimeoutError:
                pass
            oui = pending.pop(aid)["ok"]
            yield {"type": "approval_done", "id": aid, "ok": oui}
        poses = []
        if oui:
            for rel, e in plan.items():
                if _lire(ws.root / rel) != e["avant"]:  # modifié entre-temps par la personne : son travail passe avant
                    conflits += [{"agent": n, "path": rel, "avant": e["avant"], "version": e["apres"]} for n in e["agents"][:1]]
                    continue
                poses.append(await asyncio.to_thread(ws.poser, rel, e["apres"]))
                for n in e["agents"]:
                    fiches[n]["fichiers"].append(rel)
        for c in conflits:
            fiches[c["agent"]]["conflits"].append(c["path"])
        yield vue()
        yield _compte_rendu(fiches, poses, conflits, refus, oui), {
            "summary": (f"{len(poses)} fichiers rassemblés" if oui else "refusé par l'utilisateur") + (f", {len(conflits)} à trancher" if conflits else ""),
            "changes": poses, "equipe": vue()["agents"], **({} if oui else {"refused": True})}
    finally:
        for t in taches:
            t.cancel()
        await asyncio.gather(*taches, return_exceptions=True)
        places.rendre()
        await asyncio.to_thread(_effacer, tmp, uid, len(parties))


def _effacer(tmp: Path, uid: str, n: int) -> None:
    """Copies et sauvegardes internes des équipiers (celles du vrai dossier restent)."""
    for _ in range(3):  # Windows : un programme lancé par un agent peut tenir un fichier encore un instant
        shutil.rmtree(tmp, ignore_errors=True)
        if not tmp.exists():
            break
        time.sleep(0.3)
    for i in range(n):
        shutil.rmtree(P.home / "agent-backups" / f"{uid}-{i + 1}", ignore_errors=True)


def _compte_rendu(fiches: list[dict], poses: list[dict], conflits: list[dict], refus: dict, oui: bool) -> str:
    out = ["L'équipe a terminé." if oui else "L'équipe a terminé, mais l'utilisateur a REFUSÉ de reprendre ses fichiers : rien n'a changé dans le dossier. Demande-lui ce qu'il souhaite."]
    for i, f in enumerate(fiches):
        etat = "échec, rien de repris" if f["etat"] == "erreur" else "fini"
        out.append(f"\n### {i + 1}. {f['titre']} ({etat})\nFichiers repris : {', '.join(f['fichiers']) or 'aucun'}\n{f['resume'][:1800]}")
    for rel, non in refus.items():
        out.append(f"\nNon repris, {rel} : {non}")
    if conflits and oui:
        out.append("\n## À trancher\nCes changements touchent un endroit déjà modifié. Le fichier du dossier est intact ; reporte à la main ce qui manque :")
        for c in conflits[:8]:
            out.append(f"\n{c['path']} (agent {c['agent'] + 1}) :\n```diff\n{diff(c['path'], c['avant'], c['version'])[:1500]}\n```")
    if oui:
        out.append("\nMaintenant : relis l'ensemble, règle ce qui reste, lance les tests ou la page, puis résume pour l'utilisateur. Ne relance pas l'équipe pour de petites corrections.")
    return "\n".join(out)
