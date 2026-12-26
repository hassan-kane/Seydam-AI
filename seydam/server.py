"""Serveur Seydam AI : interface, conversations, kits, gestion des modèles et API compatible OpenAI."""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
import sys
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import httpx
import uvicorn
from fastapi import WebSocket, WebSocketDisconnect, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse

from . import agent, allure, auth, auth_web, config, courrier, dehors, ecoute, errors, fonctions, gouvernance, iam, machines, masquage, nomlocal, pilotage, profile, providers, reprise, router, scheduler, store, studio, taches, tunnel, workspace
from .catalog import CATALOG, by_id
from .config import P
from .engine import last_error, start_server, stop, wait_ready
from .kits import docs, embedder, learn, memory, voice
from .models import as_candidate, download_size, pull_model
from .optimizer import make_plan
from .util import bold, cyan, green, info, step, warn

UI = Path(__file__).parent / "ui"
PRESETS = config.PRESETS  # préréglages des capacités
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
DATA_EXT = {".csv", ".tsv", ".xlsx", ".xlsm", ".xls", ".ods"}


# ── Moteur ────────────────────────────────────────────────────────────────────
class Runtime:
    """Modèle actif : chargé dans le moteur local (llama.cpp, 127.0.0.1) ou servi par un fournisseur distant (providers.py).
    Passer sur un modèle distant ne décharge pas le modèle local : y revenir est alors immédiat."""

    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.info = {"status": "stopped", "model": None, "plan": None, "error": None, "loadMs": 0}
        self.local: dict | None = None   # ce que contient le moteur local : {"model", "plan", "loadMs", "unifiedMemory", "notice"}
        self.last_error: str | None = None  # échec du dernier changement de modèle (le modèle actif reste alors utilisable)
        self._remember = True
        self.replace_ts = 0.0   # dernier rechargement pour cause de lenteur

    def plan_for(self, state: dict, entry: dict) -> dict:
        p = state["plans"].get(entry["id"])
        if not p:
            hw = state["hardware"] if state["engine"]["backend"] != "cpu" else {**state["hardware"], "gpus": []}
            p = make_plan(hw, goal=state["goal"], models=[as_candidate(entry)])
            if p.get("error"):
                raise RuntimeError(p["error"])
        p = dict(p)
        p["mmprojPath"] = entry.get("mmproj")  # chemin à jour même si le plan est ancien
        return p

    def _remember_active(self, mid: str) -> None:
        if not self._remember:
            return
        state = config.load()
        state["active"] = mid
        config.save(state)

    def _launch_remote(self, state: dict, mid: str) -> bool:
        """Modèle distant : vérifie que le serveur répond (GET /v1/models), sans rien charger sur cette machine."""
        srv, m = providers.lookup(state, mid)
        if not srv:
            err = "Fournisseur introuvable."
        else:
            ok, err = providers.reachable(state, srv["id"])
            if ok:
                e = providers.entry(srv, m)
                self.info.update(status="ready", model=e, plan={"ctx": e["ctx"], "remote": True}, error=None, notice=None,
                                 unifiedMemory=False, loadMs=0)
                self.last_error = None
                self._remember_active(mid)
                info(green(f"Modèle distant prêt : {e['name']}"))
                return True
        self.last_error = err
        if self.info["status"] != "ready":  # rien d'utilisable : l'erreur s'affiche ; sinon le modèle actif reste en service
            self.info.update(status="error", error=err)
        warn(err)
        return False

    def launch(self, mid: str | None, remember: bool = True) -> bool:
        """Charge (local) ou connecte (distant) le modèle `mid`. remember=False : chargement pour le choix d'un compte,
        sans toucher au modèle par défaut de l'instance (state["active"])."""
        with self.lock:
            self._remember = remember
            if mid and self.info["status"] == "ready" and (self.info["model"] or {}).get("id") == mid and (
                    providers.is_remote(mid) or (self.proc and self.proc.poll() is None)):
                return True  # déjà chargé (préchargement ou demande simultanée) : rien à refaire
            state = config.load()
            self.last_error = None
            if providers.is_remote(mid):
                return self._launch_remote(state, mid)
            entry = next((m for m in state["models"] if m["id"] == mid), None) or (state["models"][0] if state["models"] else None)
            if not entry and not mid and providers.entries(state, auto=True):  # aucun modèle local : premier modèle distant permis
                return self._launch_remote(state, providers.entries(state, auto=True)[0]["id"])
            if not entry:
                self.info.update(status="error", error="Aucun modèle installé.")
                return False
            loc = self.local or {}
            if (loc.get("model") or {}).get("id") == entry["id"] and self.proc and self.proc.poll() is None:
                # retour sur le modèle local resté chargé pendant l'usage d'un modèle distant : immédiat
                self.info.update(status="ready", model=loc["model"], plan=loc["plan"], error=None, notice=loc.get("notice"),
                                 unifiedMemory=loc.get("unifiedMemory", False), loadMs=loc.get("loadMs", 0))
                self._remember_active(entry["id"])
                return True
            if entry.get("source") == "local" and not Path(entry["path"]).is_file():      # disque débranché, fichier déplacé ou supprimé
                self.info.update(status="error", error=f"Le fichier de {entry['name']} n'est plus à sa place ({entry['path']}). Rebranche le disque ou remets-le, ou retire ce modèle dans Réglages → Modèles.")
                return False
            avant = self.proc
            stop(self.proc); self.proc = None; self.local = None
            from .kits import voix_gpu
            voix_gpu.ceder()
            try:
                plan = self.plan_for(state, entry)
            except RuntimeError as e:
                self.info.update(status="error", error=str(e)); return False
            prevu, plan = plan, self._selon_libre(state, entry, plan, bool(avant))
            self.info.update(status="loading", model=entry, plan=plan, error=None, notice=None, unifiedMemory=False)
            try:
                from . import wsl
                if wsl.ensure_engine(state):
                    config.save(state)
                    if state["engine"].get("wsl"):
                        warn(state["engine"].get("fallback", {}).get("message") or "Moteur Windows refusé : bascule sur le moteur Linux (WSL).")
                    elif not (state.get("nativeProbe") or {}).get("blocked"):
                        info("Le moteur Windows natif est de nouveau autorisé : il remplace le moteur WSL.")
            except RuntimeError as e:
                self.info.update(status="error", error=str(e)); return False
            from . import loadmode
            eng = state["engine"]
            if loadmode.needs_probe(plan, eng, entry["path"]) and not plan.get("lazy"):
                # premier lancement sur ce disque / avec ce moteur : courte mesure de lecture du fichier pour choisir le mode
                step("Mesure de la lecture du disque (mode de chargement)")
                try:
                    loadmode.ensure(plan, eng, entry["path"], entry.get("fileBytes"))
                    info((plan.get("loadProbe") or {}).get("why", ""))
                except Exception as e:  # noqa: BLE001 - jamais bloquant
                    warn(f"Mesure du disque impossible : {e}")
            step(f"Chargement de {entry['name']} ({entry['quant']}) — ctx {plan['ctx']}, ngl {plan['ngl']}" + (f", experts CPU {plan['nCpuMoe']}" if plan.get("nCpuMoe") else "")
                 + (f", {loadmode.LABEL.get(plan['loadMode'], plan['loadMode'])}" if plan.get("loadMode") else ""))
            plan["parallel"] = self._slots(state, entry, plan)  # emplacements parallèles : mesurés à chaque chargement
            if plan["parallel"] > 1:
                info(f"{plan['parallel']} réponses en parallèle (contexte de {plan['ctx']} par réponse)")
            log = P.logs / "engine.log"
            from .engine import can_spill, is_oom
            port = state["server"]["enginePort"]
            unified = bool(plan.get("unifiedMemory")) and can_spill(eng)
            self.proc = start_server(eng, plan, entry["path"], port, log, unified=unified)
            r = wait_ready(self.proc, port, log)
            mode = plan.get("loadMode")
            if not r["ok"] and loadmode.args(eng, mode) and not is_oom(r["error"]):
                # repli : le mode de lecture choisi (ex. lecture directe) est refusé par ce disque ou ce moteur ; on relance
                # avec le réglage par défaut, et s'il passe, on le retient pour ne plus retenter l'échec
                warn(f"Échec du chargement en {loadmode.LABEL.get(mode, mode)} ({r['error']}) : nouvel essai avec le réglage par défaut.")
                stop(self.proc)
                self.proc = start_server(eng, {**plan, "loadMode": "mmap"}, entry["path"], port, log, unified=unified)
                r2 = wait_ready(self.proc, port, log)
                if r2["ok"]:
                    loadmode.refuse(plan, eng, mode, r["error"])
                r = r2
            if not r["ok"] and plan["parallel"] > 1 and is_oom(r["error"]):
                # plusieurs emplacements ne tiennent pas finalement : un seul, avant tout débordement en mémoire du PC
                warn("Mémoire graphique insuffisante pour plusieurs réponses en parallèle : nouvel essai avec une seule.")
                stop(self.proc); plan["parallel"] = 1
                self.proc = start_server(eng, plan, entry["path"], port, log, unified=unified)
                r = wait_ready(self.proc, port, log)
            if not r["ok"] and not unified and can_spill(eng) and is_oom(r["error"]):
                # filet de sécurité : le modèle ne tient pas en mémoire graphique, on le relance en débordant dans la mémoire du PC
                warn("Mémoire graphique insuffisante : nouvel essai en débordant dans la mémoire du PC (plus lent).")
                stop(self.proc); unified = True
                self.proc = start_server(state["engine"], plan, entry["path"], port, log, unified=True)
                r = wait_ready(self.proc, port, log)
            if not r["ok"]:
                self.info.update(status="error", error=r["error"]); warn(r["error"]); return False
            state = config.load()  # le chargement a pu durer : on relit l'état avant d'écrire
            if remember:
                state["active"] = entry["id"]
            plan_base = {**plan, **{k: prevu.get(k) for k in ("mode", "ngl", "nCpuMoe")}}   # l'ajustement du moment n'est pas retenu
            saved = state["plans"].setdefault(entry["id"], {k: v for k, v in plan_base.items() if k not in ("mmprojPath", "parallel")})
            saved["loadS"] = round(r["ms"] / 1000, 1)  # sert au choix automatique (coût d'un changement, seuil du routeur)
            for k in ("loadMode", "loadProbe", "loadModeRefused"):  # mesure du disque et replis : retenus
                if plan.get(k) is not None:
                    saved[k] = plan[k]
            if unified:
                saved["unifiedMemory"] = True  # retenu : les prochains chargements ne retentent pas l'échec
            try:
                config.save(state)  # avant d'annoncer « prêt » : ce qui vient d'être appris ne se perd pas si Seydam s'arrête juste après
            except OSError as e:
                warn(f"Réglages du modèle non enregistrés : {e}")
            self.info.update(status="ready", loadMs=r["ms"], unifiedMemory=unified,
                             notice="Ce modèle dépasse la mémoire graphique : il déborde dans la mémoire du PC, les réponses seront plus lentes. "
                                    "Un modèle plus petit ou une quantification plus légère serait plus rapide." if unified else None)
            self.local = {k: self.info.get(k) for k in ("model", "plan", "loadMs", "unifiedMemory", "notice")}
            info(green(f"Prêt en {r['ms'] / 1000:.1f} s"))
            return True

    @staticmethod
    def _selon_libre(state: dict, entry: dict, plan: dict, decharge: bool) -> dict:
        """Répartition carte/processeur selon la mémoire graphique libre maintenant (voir optimizer.selon_libre)."""
        try:
            from . import hardware
            from .optimizer import selon_libre
            gpu = next((g for g in (state.get("hardware") or {}).get("gpus", []) if not g.get("integrated")), None)
            if not gpu or gpu.get("vendor") != "nvidia" or state["engine"].get("backend") == "cpu":
                return plan
            if decharge:
                time.sleep(0.8)   # le pilote rend la mémoire du modèle précédent
            mib = hardware.free_vram_mib()
            neuf = selon_libre(as_candidate(entry), plan, mib * 1024 * 1024 if mib else None)
            if neuf is not plan:
                info(f"{mib} Mo libres sur la carte graphique : part confiée au processeur augmentée, pour garder une vitesse stable.")
            return neuf
        except Exception:  # noqa: BLE001 - jamais bloquant : plan prévu
            return plan

    def replacer(self, tps: float, jetons: int) -> bool:
        """Une réponse locale bien trop lente, carte pleine : d'autres logiciels ont pris de la mémoire depuis le chargement.
        Le modèle est rechargé à la bonne taille, seulement si personne n'attend, et au plus toutes les demi-heures."""
        from . import hardware
        loc = self.local or {}
        plan, mid = loc.get("plan") or {}, self.loaded_local()
        attendu = (plan.get("measured") or {}).get("tg") or (plan.get("estimates") or {}).get("tps") or 0
        if not mid or not attendu or jetons < 80 or tps >= attendu * 0.4 or time.time() - self.replace_ts < 1800:
            return False
        libre = hardware.free_vram_mib()
        if libre is None or libre >= 600:
            return False
        with moteur_a_soi(False) as pris:
            if not pris:
                return False
            self.replace_ts = time.time()
            warn(f"Réponse à {tps:.0f} tok/s au lieu d'environ {attendu:.0f}, carte graphique pleine : le modèle est replacé.")
            actif = (self.info.get("model") or {}).get("id")
            self.shutdown()
            self.info["status"] = "ready" if providers.is_remote(actif) else "loading"
            self.launch(mid, False)
            if actif and actif != mid and providers.is_remote(actif):
                self.launch(actif, False)
        return True

    @staticmethod
    def _slots(state: dict, entry: dict, plan: dict) -> int:
        """Nombre de réponses que le moteur local sert en parallèle (--parallel N). Réglage forcé : « parallel » dans
        config.json ; sinon l'optimiseur décide selon la mémoire graphique libre mesurée maintenant (modèle précédent déjà
        déchargé) et le contexte, qui reste entier pour chaque réponse. Par défaut : 1."""
        forced = state.get("parallel")
        if isinstance(forced, int) and not isinstance(forced, bool) and forced >= 1:
            return min(forced, 8)
        if plan.get("mode") != "gpu" or state["engine"].get("backend") == "cpu" or plan.get("unifiedMemory"):
            return 1
        try:
            from . import hardware
            from .optimizer import parallel_slots
            gpu = next((g for g in (state.get("hardware") or {}).get("gpus", []) if not g.get("integrated")), None)
            free = None
            if gpu and gpu.get("vendor") == "nvidia":
                mib = hardware.free_vram_mib()
                free = mib * 1024 * 1024 if mib else None
            return parallel_slots(as_candidate(entry), plan, gpu, free)
        except Exception:  # noqa: BLE001 - jamais bloquant : un seul emplacement
            return 1

    def slots(self) -> int:
        """Emplacements du moteur local actuellement chargé."""
        return int((((self.local or {}).get("plan")) or {}).get("parallel") or 1)

    def loaded_local(self) -> str | None:
        """Modèle chargé dans le moteur local (même quand le modèle actif est distant)."""
        if not (self.proc and self.proc.poll() is None):
            return None
        return ((self.local or {}).get("model") or {}).get("id")

    def shutdown(self):
        stop(self.proc); self.proc = None; self.local = None
        self.info["status"] = "stopped"

    def ctx_for(self, mid: str | None) -> dict | None:
        """Contexte d'exécution pour un modèle précis, sans rien changer pour les autres : modèle distant (aucun chargement),
        ou modèle local à condition qu'il soit celui chargé dans le moteur. None si ce n'est pas possible maintenant."""
        st = config.load()
        if providers.is_remote(mid):
            srv, m = providers.lookup(st, mid)
            if not srv:
                return None
            e = providers.entry(srv, m)
            return {"port": st["server"]["enginePort"], "ctx": e.get("ctx") or providers.DEFAULT_CTX, "vision": bool(e.get("vision")),
                    "model": providers.hint(e["upstream"]), "id": e["id"], "remote": e["provider"], "upstream": e["upstream"],
                    "providerName": e.get("providerName")}
        if not mid or mid != self.loaded_local():
            return None
        loc = self.local or {}
        e = loc.get("model") or {}
        return {"port": st["server"]["enginePort"], "ctx": (loc.get("plan") or {}).get("ctx", 8192), "vision": bool(e.get("mmproj")), "model": e.get("id")}

    def ctx(self) -> dict:
        """Contexte d'exécution transmis à l'agent : où joindre le modèle actif (voir providers.request). Aucun secret ici."""
        st = config.load()
        e = self.info["model"] or {}
        if e.get("remote"):
            return {"port": st["server"]["enginePort"], "ctx": e.get("ctx") or providers.DEFAULT_CTX, "vision": bool(e.get("vision")),
                    "model": providers.hint(e["upstream"]), "id": e["id"], "remote": e["provider"], "upstream": e["upstream"],
                    "providerName": e.get("providerName")}
        return {"port": st["server"]["enginePort"], "ctx": (self.info["plan"] or {}).get("ctx", 8192), "vision": bool(e.get("mmproj")), "model": e.get("id")}


RT = Runtime()


@contextlib.contextmanager
def moteur_a_soi(attendre: bool = True):
    """Moteur local réservé le temps de le recharger ou de l'arrêter : les réponses en cours finissent d'abord (attendre=True),
    ou rien n'est fait (attendre=False, la valeur rendue est alors fausse). Une réponse n'est jamais coupée par un chargement."""
    mot = taches.TACHES.moteur
    pris = mot.reserver_ou_attendre() if attendre else mot.reserver()
    if attendre and not pris:
        raise RuntimeError("Le moteur local sert encore des réponses : réessaie dans un instant.")
    try:
        yield pris
    finally:
        if pris:
            mot.rendre(True)


@contextlib.contextmanager
def carte_libre(besoin_mib: int = 10300):
    """Un travail lourd (création de vidéo) a besoin de la carte graphique. Si le modèle de discussion l'occupe, il finit ses
    réponses, rend la carte, et revient tout seul après ; les demandes arrivées entre-temps attendent leur tour."""
    from . import hardware, images
    mid, libre = RT.loaded_local(), hardware.free_vram_mib()
    if not mid or libre is None or libre >= besoin_mib:
        yield
        return
    with moteur_a_soi(True):
        actif = (RT.info.get("model") or {}).get("id")
        RT.shutdown()
        RT.info["status"] = "ready" if providers.is_remote(actif) else "loading"
        try:
            yield
        finally:
            images.arreter()   # la mémoire graphique est rendue avant le retour du modèle
            RT.launch(mid, False)
            if actif and actif != mid and providers.is_remote(actif):
                RT.launch(actif, False)


def _charger(mid: str, remember: bool = True, attendre: bool = True) -> bool | None:
    """Charge un modèle sans couper personne. None : moteur occupé, rien n'a été fait."""
    if providers.is_remote(mid) or mid == RT.loaded_local():
        return RT.launch(mid, remember)
    with moteur_a_soi(attendre) as pris:
        return RT.launch(mid, remember) if pris else None
JOBS: dict[str, dict] = {}
taches.TACHES.moteur.capacite = RT.slots  # file d'attente du moteur local : autant d'emplacements que --parallel


def _stop_user_tasks(uid: str) -> None:
    """Compte désactivé (administration ou SCIM) : ses réponses en cours sont arrêtées tout de suite."""
    for t in taches.TACHES.actives(uid):
        try:
            loop = t.task.get_loop() if t.task else None
            if loop is None:
                continue
            try:
                same = asyncio.get_running_loop() is loop
            except RuntimeError:
                same = False
            if same:
                taches.TACHES.arreter(t)
            else:
                loop.call_soon_threadsafe(taches.TACHES.arreter, t)
        except Exception:  # noqa: BLE001 - jamais bloquant pour la désactivation
            pass


auth.DISABLE_HOOKS.append(_stop_user_tasks)


def job(kind: str, label: str, fn) -> dict:
    """Tâche longue (téléchargement, optimisation…) suivie par l'interface."""
    j = {"id": uuid.uuid4().hex[:8], "kind": kind, "label": label, "status": "running", "done": 0, "total": 0, "speed": 0, "file": "", "error": None, "started": time.time()}
    j["labelCode"], j["labelVars"] = errors.classify(label)  # traduction du libellé par l'interface
    JOBS[j["id"]] = j

    def progress(p):
        j.update(done=p["done"], total=p["total"], speed=p["speed"], file=p["label"])

    def target():
        try:
            fn(progress, j)
            j["status"] = "done"
        except Exception as e:  # noqa: BLE001
            j.update(status="error", error=str(e))
    threading.Thread(target=target, daemon=True).start()
    return j


# ── Application ───────────────────────────────────────────────────────────────
app = FastAPI(title="Seydam AI", docs_url=None, redoc_url=None)
from . import ide as _ide  # éditeur de code intégré et « Ouvrir dans… »
app.include_router(_ide.router)
from . import depot  # noqa: E402
app.include_router(depot.router)  # Git jusqu'à la demande de fusion, consignes et actions du dossier
auth_web.install(app)  # comptes, sessions, CSRF, rôles et en-têtes de sécurité (voir auth.py / auth_web.py)
from . import plugins, savoirs_web  # noqa: E402
app.include_router(plugins.router)  # plugins de la communauté, validés par l'équipe
app.include_router(savoirs_web.router)  # connaissances, compétences, kits installables
from . import atelier_web  # noqa: E402
app.include_router(atelier_web.router)  # Atelier guidé / libre : mode par dossier, commandes « / », complétion « @ »
from . import design_web, documents_web  # noqa: E402
app.include_router(documents_web.router)  # documents Word et Markdown ouverts à côté de la conversation
app.include_router(design_web.router)  # espace Design du Studio (toile, IA, design ↔ code)
from . import voice_web  # noqa: E402
app.include_router(voice_web.router)  # mode vocal : voix neuronales, tours de parole, apprentissage des langues
from . import hub_web  # noqa: E402
app.include_router(hub_web.router)  # explorateur Hugging Face, veille des modèles, désinstallation, mise à jour du moteur
from . import modeles_locaux  # noqa: E402
app.include_router(modeles_locaux.router)  # modèles déjà présents sur l'ordinateur
from . import gouvernance_web  # noqa: E402
app.include_router(gouvernance_web.router)  # gouvernance de la donnée, pilotage (consommation, coûts, quotas), conseiller de modèles
from . import recherche_web, sentinelle_web  # noqa: E402
from . import direct  # noqa: E402
from . import navigateur, navigateur_web  # noqa: E402
app.include_router(navigateur_web.router)  # navigateur intégré (Atelier et Studio)
from . import android, android_web  # noqa: E402
app.include_router(android_web.router)  # téléphone Android en option (Studio)
from . import cours, cours_web, examen  # noqa: E402
app.include_router(cours_web.router)  # apprendre dans une discussion : plan, leçons, exercices
from . import labo, labo_web  # noqa: E402
app.include_router(labo_web.router)  # laboratoire : code et langages scientifiques en bac à sable
from . import images, images_web  # noqa: E402
app.include_router(images_web.router)  # création et retouche d'images
from . import video, video_web  # noqa: E402
app.include_router(video_web.router)  # montage vidéo
from . import assistant, fichiers_ui  # noqa: E402
app.include_router(assistant.router)  # assistant vocal
from . import connecteurs, connecteurs_web, projets, projets_web  # noqa: E402
app.include_router(projets_web.router)  # liste, entretien et documentation des projets du Studio
app.include_router(connecteurs_web.router)  # comptes reliés par chaque personne (Atlassian, Notion…)
from . import progres, progres_web  # noqa: E402
app.include_router(progres_web.router)  # progrès : apprendre de ses erreurs, sous contrôle
from . import avis_web  # noqa: E402
app.include_router(avis_web.router)  # cloche des notifications, veille
from . import maj  # noqa: E402
app.include_router(maj.router)  # mises à jour de Seydam
from . import comparaison  # noqa: E402
app.include_router(comparaison.router)  # comparer deux modèles avant d'en changer
from . import editeur  # noqa: E402
app.include_router(editeur.router)  # mode éditeur : préparer, tester et proposer une évolution de Seydam

app.include_router(direct.router)  # synchronisation entre appareils, « Continuer sur un autre appareil »

app.include_router(recherche_web.router)  # Réglages → Recherche web : moteur, clé, sources directes
app.include_router(dehors.router)  # accès hors de chez soi : raccourci pour les Freebox
app.include_router(tunnel.router)  # accès hors de chez soi : cas général
app.include_router(machines.router)  # prêter son moteur à un autre Seydam, emprunter le sien
app.include_router(sentinelle_web.router)  # Sentinelle : diagnostic de la machine (lecture seule, rapports « secret »)


@app.get("/")
def index(req: Request):
    return fichiers_ui.servir(req, UI / "index.html", "no-store")


@app.get("/api/terminal/shells")
def terminal_shells(refresh: bool = False):
    from . import terminal
    if refresh:
        terminal.shells(refresh=True)
    return {"shells": terminal.public()}


@app.websocket("/api/terminal/ws")
async def terminal_ws(ws: WebSocket, shell: str = "", path: str = "", cols: int = 100, rows: int = 24):
    """Terminal du système hôte. Réservé à l'interface de Seydam elle-même : hôte local et même origine
    (sinon n'importe quelle page web ouverte dans le navigateur pourrait s'y connecter)."""
    import uuid
    from . import terminal
    host = ws.headers.get("host", "")
    origin = ws.headers.get("origin", "")
    if origin not in (f"http://{host}", f"https://{host}") or not auth.can(auth_web.current(), "atelier.use"):
        await ws.close(code=1008)
        return
    cwd = Path(path).expanduser() if path else Path.home()
    if not cwd.is_dir():
        cwd = Path.home()
    await ws.accept()
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    sid = uuid.uuid4().hex[:10]
    try:
        sess = terminal.Session(sid, shell, str(cwd), cols, rows,
                                on_data=lambda d: loop.call_soon_threadsafe(q.put_nowait, d),
                                on_exit=lambda: loop.call_soon_threadsafe(q.put_nowait, None))
    except Exception as e:  # noqa: BLE001
        await ws.send_text(json.dumps({"t": "err", "d": f"Impossible de lancer le terminal : {e}"}))
        await ws.close()
        return
    terminal.SESSIONS[sid] = sess

    async def pump_out():
        while True:
            d = await q.get()
            if d is None:
                await ws.send_text(json.dumps({"t": "exit"}))
                return
            # regroupe les morceaux déjà arrivés : moins de messages, affichage plus fluide
            while not q.empty() and len(d) < 65536:
                n = q.get_nowait()
                if n is None:
                    q.put_nowait(None)
                    break
                d += n
            await ws.send_text(json.dumps({"t": "o", "d": d}))

    out = asyncio.create_task(pump_out())
    try:
        while True:
            m = json.loads(await ws.receive_text())
            if m.get("t") == "i":
                await asyncio.to_thread(sess.write, str(m.get("d", "")))
            elif m.get("t") == "r":
                sess.resize(m.get("cols", 100), m.get("rows", 24))
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        out.cancel()
        await asyncio.to_thread(sess.close)
        terminal.SESSIONS.pop(sid, None)


@app.get("/favicon.ico")
def favicon():
    return FileResponse(UI / "brand" / "seydam.ico", headers={"Cache-Control": "max-age=86400"})


@app.get("/ui/{folder}/{name}")
def ui_asset(folder: str, name: str, req: Request):
    """Ressources de l'interface rangées dans un sous-dossier : charte (brand), polices locales (fonts), traductions (locales),
    affichage des documents Word (docx) et des présentations (pptx)."""
    if folder not in ("brand", "fonts", "locales", "docx", "pptx"):
        raise HTTPException(404)
    f = (UI / folder / name).resolve()
    if f.parent != (UI / folder).resolve() or not f.is_file():
        raise HTTPException(404)
    # traductions : revalidées à chaque chargement, pour qu'une mise à jour soit vue tout de suite
    return fichiers_ui.servir(req, f, "no-cache" if folder == "locales" else "max-age=86400")


@app.get("/ui/licence.txt")
def licence(req: Request):
    return fichiers_ui.servir(req, UI.parents[1] / "LICENSE")


@app.get("/ui/{name}")
def ui_file(name: str, req: Request):
    f = (UI / name).resolve()
    if f.parent != UI.resolve() or not f.exists():
        raise HTTPException(404)
    return fichiers_ui.servir(req, f)


def _model_card(st: dict, x: dict) -> dict:
    """Résumé d'un modèle installé pour le sélecteur : vitesse mesurée (ou estimée), contexte, forces."""
    p = st["plans"].get(x["id"]) or {}
    cat = by_id(x["id"]) if x.get("catalog") else None
    tps = (p.get("measured") or {}).get("tg") or (p.get("estimates") or {}).get("tps")
    from .models import _files_of, _managed
    return {"id": x["id"], "name": x["name"], "quant": x["quant"], "fileBytes": x["fileBytes"], "vision": bool(x.get("mmproj")),
            "tuned": bool(p.get("tuned")), "tps": round(tps, 1) if tps else None, "ctx": p.get("ctx"), "measured": bool(p.get("measured")),
            "tags": (cat or {}).get("tags", []), "thinking": bool(router.reasoning_kwargs(x["id"], True)),
            "roles": sorted(router.roles(x)), "source": x.get("source") or ("catalog" if x.get("catalog") else "local"), "repo": x.get("repo") or (cat or {}).get("repo"),
            "license": x.get("license") or (cat or {}).get("license"),
            "external": not any(_managed(f) for f in _files_of(x))}  # fichier importé : la désinstallation ne le supprime pas


# ── Modèle par utilisateur ────────────────────────────────────────────────────
# Chaque compte (ou son équipe) choisit son modèle ; changer de modèle ne touche plus les autres. Le moteur local ne tient
# qu'un modèle à la fois : deux comptes qui veulent deux modèles locaux différents passent à tour de rôle (file d'attente
# du moteur, voir _reponse) ; les modèles distants n'ont pas cette contrainte.
def allowed_models(st: dict, u: dict | None = None, d: dict | None = None) -> list[dict]:
    """Modèles (installés et distants) permis au compte : rôle, équipes, permission api_externes.use."""
    u = u or auth_web.current()
    d = d or auth.load()
    return [m for m in providers.all_models(st) if iam.model_allowed(u, d, m)]


def instance_model(st: dict) -> str | None:
    """Modèle par défaut de l'instance (Réglages → Modèles) : ne change pas quand un compte charge son propre modèle."""
    from . import autopick
    return autopick.startup_model(st) or (RT.info["model"] or {}).get("id")


def _chooser(u: dict, d: dict) -> dict:
    """Le compte tel que le lit iam.model_choice (« Cet ordinateur », sans compte : préférences locales)."""
    return {**u, "models": (d.get("localPrefs") or {}).get("models") or {}} if u.get("implicit") else d["users"].get(u["id"], u)


def user_model(st: dict, u: dict | None = None, d: dict | None = None) -> str | None:
    """Modèle de base d'un compte : son choix, sinon celui de son équipe, sinon celui de l'instance ; toujours parmi
    les modèles qui lui sont permis (sinon le modèle local chargé s'il est permis, sinon le premier permis)."""
    u = u or auth_web.current()
    d = d or auth.load()
    ok = {m["id"] for m in allowed_models(st, u, d)}
    ch = iam.model_choice(_chooser(u, d), d)
    for mid in ((ch["default"] or {}).get("id"), instance_model(st), RT.loaded_local()):
        if mid and mid in ok:
            return mid
    return next(iter(m["id"] for m in allowed_models(st, u, d)), None)


def user_preferred(st: dict, u: dict | None = None, d: dict | None = None) -> dict:
    """Choix par rôle pour le routeur : ceux de l'instance, remplacés par ceux du compte ou de son équipe."""
    from . import autopick
    u = u or auth_web.current()
    d = d or auth.load()
    ok = {m["id"] for m in allowed_models(st, u, d)}
    out = {r: c for r, c in autopick.preferred(st).items() if c["id"] in ok}
    for r, c in (iam.model_choice(_chooser(u, d), d)["roles"] or {}).items():
        if c.get("id") in ok:
            out[r] = {"id": c["id"], "manual": True}
    return out


def _modele_code(st: dict, u: dict | None = None, d: dict | None = None) -> str | None:
    """Modèle choisi à la main pour l'Atelier et le Studio (None : le même que partout, ou le choix automatique)."""
    c = user_preferred(st, u, d).get("code") or {}
    return c["id"] if c.get("manual") else None


def _set_user_default(u: dict, mid: str | None) -> None:
    """Enregistre le modèle par défaut personnel du compte (« Cet ordinateur » sans compte : préférences locales)."""
    with auth._LOCK:
        d = auth.load()
        box = d.setdefault("localPrefs", {}) if u.get("implicit") else (d["users"].get(u["id"]) or {})
        m = box.setdefault("models", {})
        if mid:
            m["default"] = {"id": mid, "manual": True}
        else:
            m.pop("default", None)
        auth.save(d)


def _card(st: dict, mid: str | None) -> dict | None:
    m = next((x for x in providers.all_models(st) if x["id"] == mid), None)
    return m and {"id": m["id"], "name": m["name"], "quant": m["quant"], "fileBytes": m["fileBytes"], "vision": bool(m.get("mmproj") or m.get("vision")),
                  "remote": bool(m.get("remote")), "provider": m.get("providerName")}


@app.get("/api/status")
def status():
    st = config.load()
    hw, eng, i = st.get("hardware") or {}, st.get("engine") or {}, RT.info
    p, m = i["plan"] or {}, i["model"] or {}
    me, d = auth_web.current(), auth.load()
    mine = user_model(st, me, d)
    loaded = RT.loaded_local()
    if mine and mine != m.get("id"):  # le compte a son propre modèle : on montre le sien, pas celui des autres
        if providers.is_remote(mine) or mine == loaded:
            i = {**i, "status": "ready", "error": None, "notice": None}
        p = (st["plans"].get(mine) or {}) if not providers.is_remote(mine) else {}
        if mine == loaded:
            p = {**p, **((RT.local or {}).get("plan") or {})}
    mcard = _card(st, mine) if mine and mine != m.get("id") else (m and {"id": m["id"], "name": m["name"], "quant": m["quant"], "fileBytes": m["fileBytes"],
                                                                        "vision": bool(m.get("mmproj") or m.get("vision")),
                                                                        "remote": bool(m.get("remote")), "provider": m.get("providerName")})
    ok_ids = {x["id"] for x in allowed_models(st, me, d)}
    return {
        "systeme": sys.platform,  # système du serveur, connu même avant la mesure du matériel
        "autresAppareils": direct.nombre_autres(),
        "sentinelleAlertes": sentinelle_web.surveillance.nombre() if auth_web.can("sentinelle.use") and fonctions.active("sentinelle", st) else 0,
        "projets": str(studio.dossier_projets()),
        "fonctions": fonctions.etat(st),
        "status": i["status"], "error": i["error"], "loadMs": i["loadMs"], "notice": i.get("notice"), "noticeCode": errors.classify(i.get("notice"))[0], "unifiedMemory": bool(i.get("unifiedMemory")), "version": __import__("seydam").__version__,
        "model": mcard, "loaded": loaded, "instanceModel": instance_model(st),
        "myChoice": iam.model_choice(_chooser(me, d), d),
        "plan": p and {**{k: p.get(k) for k in ("ctx", "ngl", "nCpuMoe", "mode", "threads", "ubatch", "kvType", "tuned", "measured", "estimates",
                                                "loadMode", "loadS", "parallel")},
                       "loadProbe": p.get("loadProbe") and {k: p["loadProbe"].get(k) for k in ("mode", "why", "date", "direct", "buffered", "mmap", "where")},
                       "loadModeRefused": [x.get("mode") for x in p.get("loadModeRefused") or []]},
        "labo": labo.langues_pretes() if fonctions.active("labo", st) else [],
        "allure": allure.de(st, {"model": loaded})["niveau"] if loaded else None,
        "engine": {**{k: eng.get(k) for k in ("build", "backend", "cuda")}, "wsl": bool(eng.get("wsl"))},
        "hardware": hw and {"cpu": hw["cpu"]["name"], "cores": hw["cpu"]["physicalCores"], "ram": hw["ram"]["total"], "ramBW": hw["ram"].get("bandwidthGBs"),
                            "gpus": [{"name": g["name"], "vram": g["vram"], "integrated": g["integrated"], "bw": g.get("bandwidthGBs")} for g in hw["gpus"]],
                            "os": hw["os"]["name"]},
        "models": [_model_card(st, x) for x in st["models"] if x["id"] in ok_ids] + [providers.card(st, x) for x in providers.entries(st) if x["id"] in ok_ids],
        "modelCode": (lambda x: x and _card(st, x))(_modele_code(st, me, d)),   # choisi pour l'Atelier et le Studio
        "autoModel": st.get("autoModel", True),
        "choice": __import__("seydam.autopick", fromlist=["x"]).public(st),
        "kits": st["kits"], "kitPreset": st["kitPreset"], "capabilities": st["kits"], "capabilityPreset": st["kitPreset"], "goal": st["goal"],
        "knowledgePackages": len(__import__("seydam.knowledge", fromlist=["x"]).enabled_packages()),
        "voice": {"installed": st["voice"].get("installed", False), "autoRead": st["voice"].get("autoRead", False), "lang": st["voice"].get("lang") or "fr",
                  **voice_web.status_extra()},
        "web": st.get("web", {}), "embedder": embedder.installed(),
        # où partent réellement les conversations (mention « 100 % local » honnête) ; adresses jamais exposées
        "egress": providers.egress(st),
        "learn": learn.stats(store.count()), "docs": docs.counts(), "folders": st["docs"]["folders"],
        "jobs": [j for j in JOBS.values() if j["status"] == "running" or time.time() - j["started"] < 30],
        **auth_web.status_extra(),
    }


@app.post("/api/model")
async def switch_model(req: Request):
    """Choix personnel du modèle (permission modeles.choose) : enregistré pour ce compte seulement. Un modèle distant est
    seulement testé (rien n'est chargé) ; un modèle local est chargé tout de suite si le moteur est libre, sinon au
    prochain message (à son tour dans la file d'attente du moteur)."""
    mid = (await req.json()).get("id")
    st = config.load()
    me = auth_web.current()
    if not any(m["id"] == mid for m in providers.all_models(st)):
        raise HTTPException(404, "modèle non installé")
    if not any(m["id"] == mid for m in allowed_models(st, me)):
        raise HTTPException(403, "Ce modèle n'est pas autorisé pour ton compte.")
    solo = len(auth.active_users()) <= 1  # une seule personne : son choix reste aussi le modèle de l'instance (comme avant)
    if providers.is_remote(mid):
        ok, err = await asyncio.to_thread(providers.reachable, st, providers.split(mid)[0])
        if not ok:
            return {"ok": False, "error": err}
        if solo:
            await asyncio.to_thread(RT.launch, mid, True)
    elif mid != RT.loaded_local():
        if _loaded_conflict(mid):  # recharger le moteur couperait les réponses en cours : chargé à son tour, au prochain message
            _set_user_default(me, mid)
            return {"ok": True, "queued": True, "error": None}
        fait = await asyncio.to_thread(_charger, mid, solo, False)
        if fait is None:  # une réponse vient de commencer : chargé à son tour, au prochain message
            _set_user_default(me, mid)
            return {"ok": True, "queued": True, "error": None}
        if not fait:
            return {"ok": False, "error": RT.last_error or RT.info["error"]}
    elif solo:
        await asyncio.to_thread(RT.launch, mid, True)
    _set_user_default(me, mid)
    auth.audit("modele_choisi", None if me.get("implicit") else me["id"], auth_web.CLIENT.get(), model=mid)
    return {"ok": True, "error": None}


@app.get("/api/me/models")
def my_models():
    """Choix de modèle du compte : personnel, hérité de l'équipe, de l'instance ; modèles permis."""
    st, me, d = config.load(), auth_web.current(), auth.load()
    return {"choice": iam.model_choice(_chooser(me, d), d), "effective": user_model(st, me, d), "instance": instance_model(st),
            "allowed": [m["id"] for m in allowed_models(st, me, d)], "preferred": user_preferred(st, me, d)}


@app.put("/api/me/models")
async def my_models_set(req: Request):
    """{"default": id|null, "code": id|null, ...} : choix personnels par rôle (null : hérité de l'équipe ou de l'instance)."""
    b = await req.json()
    st, me = config.load(), auth_web.current()
    ok = {m["id"] for m in allowed_models(st, me)}
    for slot, mid in (b or {}).items():
        if mid and mid not in ok:
            raise HTTPException(403, "Ce modèle n'est pas autorisé pour ton compte.")
    try:
        with auth._LOCK:
            d = auth.load()
            box = d.setdefault("localPrefs", {}) if me.get("implicit") else d["users"][me["id"]]
            cur = iam.clean_model_choice(box.get("models") or {"roles": {}})
            new = iam.clean_model_choice({k: v for k, v in b.items()})
            for slot in b:
                if slot == "default":
                    cur.pop("default", None)
                    if new.get("default"):
                        cur["default"] = new["default"]
                else:
                    cur["roles"].pop(slot, None)
                    if slot in new["roles"]:
                        cur["roles"][slot] = new["roles"][slot]
            box["models"] = cur
            auth.save(d)
    except iam.IamError as e:
        raise HTTPException(e.status, str(e)) from e
    return my_models()


@app.post("/api/choice")
async def set_choice(req: Request):
    """Impose le modèle par défaut ou celui d'un rôle ({"slot": "default"|"general"|"code"|"reasoning"|"vision", "id": id ou null}).
    null rend le choix à l'automatique. Un choix manuel n'est jamais remplacé par le choix automatique."""
    from . import autopick
    b = await req.json()
    st = config.load()
    try:
        autopick.set_manual(st, b.get("slot") or "default", b.get("id"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    config.save(st)
    return autopick.public(st)


def _route_kw(st: dict) -> dict:
    """Mesures et choix par rôle transmis au routeur."""
    from . import autopick
    rsp, rld = providers.route_extra(st)  # modèles distants : vitesse mesurée côté client, aucun chargement
    return {"speeds": {**{k: (p.get("measured") or {}).get("tg") or (p.get("estimates") or {}).get("tps", 0) for k, p in st["plans"].items()}, **rsp},
            "load_s": {**{k: p.get("loadS") for k, p in st["plans"].items()}, **rld}, "preferred": autopick.preferred(st),
            "voice": voice_web.session_open()}  # conversation vocale ouverte : aucun rechargement de modèle


def _prewarm_role(meta: dict | None) -> None:
    """Studio : charge à l'avance le modèle de l'étape en cours (ouverture du projet, étape validée), pendant que l'utilisateur lit."""
    try:
        st = config.load()
        if not meta or not st.get("autoModel", True) or RT.info["status"] == "loading":
            return
        role = "code" if meta.get("mode") == "libre" else next((r for i, n, r, g in studio.STEPS if i == meta.get("step")), None)
        cur = (RT.info["model"] or {}).get("id")
        to, _ = router.choose("", False, providers.auto_models(st, cur), cur, want=role, **_route_kw(st))
        if to and not _loaded_conflict(to):  # jamais pendant que des réponses utilisent le modèle chargé
            threading.Thread(target=_charger, args=(to, True, False), daemon=True).start()
    except Exception:  # noqa: BLE001 - le préchargement ne doit jamais gêner l'ouverture du projet
        pass


@app.post("/api/prewarm")
async def prewarm(req: Request):
    """Commence à charger le modèle qui servira au prochain message (image jointe, étape du Studio) pendant que l'utilisateur écrit."""
    b = await req.json()
    st = config.load()
    if RT.info["status"] == "loading" or not st.get("autoModel", True):
        return {"switch": None}
    cur = (RT.info["model"] or {}).get("id")
    to, why = router.choose(b.get("text") or "", bool(b.get("image")), providers.auto_models(st, cur), cur, want=b.get("role"), **_route_kw(st))
    if to and _loaded_conflict(to):  # des réponses utilisent le modèle chargé : pas de préchargement d'un autre
        to, why = None, ""
    if to:
        threading.Thread(target=_charger, args=(to, True, False), daemon=True).start()
    return {"switch": to, "why": why}


@app.get("/api/catalog")
def catalog():
    st = config.load()
    hw = st["hardware"]
    out = []
    for m in CATALOG:
        p = make_plan(hw, goal=st["goal"], model_id=m["id"]) if hw else {"error": "matériel inconnu"}
        out.append({"id": m["id"], "name": m["name"], "tags": m.get("tags", []), "vision": bool(m.get("vision")), "license": m.get("license"),
                    "installed": any(x["id"] == m["id"] for x in st["models"]),
                    "fit": None if p.get("error") else {"quant": p["quant"], "ctx": p["ctx"], "tps": p["estimates"]["tps"], "mode": p["mode"], "fileGB": round(p["fileBytes"] / 1e9, 1)}})
    return out


@app.post("/api/models/install")
async def install_model(req: Request):
    mid = (await req.json()).get("id")
    m = by_id(mid)
    if not m:
        raise HTTPException(404)
    st = config.load()
    p = make_plan(st["hardware"], goal=st["goal"], model_id=mid)
    if p.get("error"):
        raise HTTPException(400, p["error"])

    def work(progress, j):
        s = config.load()
        j["total"] = download_size(mid, p["quant"])
        e = pull_model(s, mid, p["quant"], progress)
        config.save(s)
        from .__main__ import tune_installed
        tune_installed(s, e, no_tune=True)  # plan enregistré, mesure du disque, choix du modèle par défaut et des rôles
        j["label"] = f"{m['name']} installé"
    return job("model", f"Téléchargement de {m['name']} {p['quant']}", work)


@app.post("/api/tune")
async def tune(req: Request):
    mid = (await req.json()).get("id") or config.load()["active"]

    def work(progress, j):
        from .__main__ import tune_installed
        with moteur_a_soi():
            RT.shutdown()
            s = config.load()
            e = next(x for x in s["models"] if x["id"] == mid)
            tune_installed(s, e)
            RT.launch(mid)
    return job("tune", "Optimisation mesurée (rechargements successifs)", work)


# ── Fournisseurs de modèles (serveurs compatibles OpenAI, API externes) : administrateurs seulement ───────────
def _prov(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except providers.ProviderError as e:
        raise HTTPException(400, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


def _prov_save(st: dict) -> dict:
    from . import autopick
    autopick.apply(st)  # les modèles distants entrent (ou sortent) du choix automatique
    config.save(st)
    return providers.public(st)


@app.get("/api/providers")
def providers_list():
    return providers.public(config.load())


@app.post("/api/providers")
async def providers_add(req: Request):
    """{name, url, kind: server|external, apiKey?} : enregistre, teste (liste des modèles), puis mesure en arrière-plan."""
    b = await req.json()
    st = config.load()
    srv = _prov(providers.add, st, b.get("name") or "", b.get("url") or "", b.get("kind") or "server", b.get("apiKey"))
    config.save(st)
    auth.audit("fournisseur_ajoute", auth_web.current()["id"], None, provider=srv["id"], kind=srv["kind"], url=srv["url"])
    r = await asyncio.to_thread(_prov, providers.test, srv["id"])
    if r["ok"]:
        threading.Thread(target=providers.measure_some, args=(srv["id"],), daemon=True).start()
    return {"id": srv["id"], "test": r, **providers.public(config.load())}


@app.put("/api/providers/policy")
async def providers_policy(req: Request):
    b = await req.json()
    st = config.load()
    providers.set_policy(st, bool(b.get("allowExternal")))
    auth.audit("fournisseurs_politique", auth_web.current()["id"], None, allowExternal=bool(b.get("allowExternal")))
    return _prov_save(st)


@app.put("/api/providers/{pid}")
async def providers_update(pid: str, req: Request):
    """{name?, url?, enabled?, autoPick?, timeout?, apiKey?} ; apiKey « •••• » garde la clé, chaîne vide la retire.
    autoPick : le choix automatique peut retenir les modèles de ce serveur (désactivé par défaut)."""
    b = await req.json()
    st = config.load()
    _prov(providers.update, st, pid, **{k: b[k] for k in ("name", "url", "enabled", "autoPick", "timeout", "apiKey") if k in b})
    if "autoPick" in b:
        auth.audit("fournisseur_choix_auto", auth_web.current()["id"], None, provider=pid, autoPick=bool(b["autoPick"]))
    return _prov_save(st)


@app.put("/api/providers/{pid}/models")
async def providers_model(pid: str, req: Request):
    """{model, enabled?, roles?, ctx?}"""
    b = await req.json()
    st = config.load()
    _prov(providers.set_model, st, pid, str(b.get("model") or ""), **{k: b[k] for k in ("enabled", "roles", "ctx") if k in b})
    return _prov_save(st)


@app.post("/api/providers/{pid}/test")
async def providers_test(pid: str):
    r = await asyncio.to_thread(_prov, providers.test, pid)
    return {"test": r, **providers.public(config.load())}


@app.post("/api/providers/{pid}/measure")
async def providers_measure(pid: str, req: Request):
    """Courte mesure de vitesse d'un modèle distant (délai avant le premier mot, tok/s), faite d'ici : aucun GPU local."""
    model = str((await req.json()).get("model") or "")
    r = await asyncio.to_thread(_prov, providers.measure, pid, model)
    return {"measure": r, **providers.public(config.load())}


@app.delete("/api/providers/{pid}")
def providers_remove(pid: str):
    st = config.load()
    if not providers.server(st, pid):
        raise HTTPException(404, "Fournisseur introuvable.")
    providers.remove(st, pid)
    auth.audit("fournisseur_retire", auth_web.current()["id"], None, provider=pid)
    return _prov_save(st)


# ── Mode agent (dossier de travail) ──────────────────────────────────────────
# ── Outils connectés (MCP, API OpenAPI) : lecture pour tous les comptes, modification par les administrateurs ──
def _mcp_call(fn, *a, **kw):
    from . import mcp
    try:
        return fn(*a, **kw)
    except mcp.MCPError as e:
        raise HTTPException(400, str(e))


@app.get("/api/mcp")
def mcp_list():
    from . import mcp
    return mcp.public_view()


@app.post("/api/mcp/source")
async def mcp_save(req: Request):
    """Ajoute ou modifie une source : {kind: mcp|openapi, name, entry: {command,args,env | url,type,headers | spec,baseUrl,headers}}."""
    auth_web.require("outils.admin")  # modification des outils connectés (voir auth_web.RULES)
    from . import mcp
    b = await req.json()
    name = await asyncio.to_thread(_mcp_call, mcp.save_server, b.get("name") or "", b.get("entry") or {}, b.get("kind") or "mcp")
    return {"name": name, **mcp.public_view()}


@app.post("/api/mcp/import")
async def mcp_import(req: Request):
    auth_web.require("outils.admin")  # modification des outils connectés (voir auth_web.RULES)
    from . import mcp
    added = await asyncio.to_thread(_mcp_call, mcp.import_config, (await req.json()).get("text") or "")
    return {"added": added, **mcp.public_view()}


@app.post("/api/mcp/update")
async def mcp_update(req: Request):
    """{kind, name, disabled?, approval?, tool?, enabled?}"""
    auth_web.require("outils.admin")  # modification des outils connectés (voir auth_web.RULES)
    from . import mcp
    b = await req.json()
    ch = {k: b[k] for k in ("disabled", "approval", "tool", "enabled") if k in b}
    await asyncio.to_thread(_mcp_call, mcp.update_server, b.get("name") or "", b.get("kind") or "mcp", **ch)
    return mcp.public_view()


@app.post("/api/mcp/test")
async def mcp_test(req: Request):
    """Connecte la source et liste ses outils."""
    auth_web.require("outils.admin")  # modification des outils connectés (voir auth_web.RULES)
    from . import mcp
    b = await req.json()
    tools = await asyncio.to_thread(_mcp_call, mcp.MANAGER.refresh, b.get("kind") or "mcp", b.get("name") or "")
    return {"count": len(tools), **mcp.public_view()}


@app.post("/api/mcp/remove")
async def mcp_remove(req: Request):
    auth_web.require("outils.admin")  # modification des outils connectés (voir auth_web.RULES)
    from . import mcp
    b = await req.json()
    await asyncio.to_thread(_mcp_call, mcp.remove_server, b.get("name") or "", b.get("kind") or "mcp")
    return mcp.public_view()


@app.post("/api/approve")
async def approve(req: Request):
    b = await req.json()
    if not agent.resolve_approval(str(b.get("id")), bool(b.get("ok")), bool(b.get("always"))):
        raise HTTPException(404, "demande expirée")
    return {"ok": True}


@app.post("/api/workspace/check")
async def workspace_check(req: Request):
    from . import workspace
    try:
        b = await req.json()
        p = workspace.validate_root(b.get("path", ""))
        ouverts = workspace.autres_dossiers(p, [x for x in b.get("autres") or [] if isinstance(x, str) and Path(x).is_dir()])   # un dossier disparu est oublié
        if b.get("ajouter"):        # ouvrir un dossier de plus
            n = workspace.validate_root(b["ajouter"])
            if any(n == r or r in n.parents for r in [p, *ouverts.values()]):
                raise workspace.WorkspaceError("Ce dossier est déjà ouvert, ou contenu dans un dossier ouvert.")
            if len(ouverts) >= workspace.AUTRES_MAX:
                raise workspace.WorkspaceError("Trop de dossiers ouverts : ferme-en un d'abord.")
            ouverts = workspace.autres_dossiers(p, [*map(str, ouverts.values()), str(n)])
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e))
    entries = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:12]
    return {"path": str(p), "name": p.name, "autres": [{"path": str(d), "name": k} for k, d in ouverts.items()], "preview": [x.name + ("/" if x.is_dir() else "") for x in entries]}


@app.post("/api/workspace/pick")
async def workspace_pick(req: Request):
    from . import workspace
    auth_web.require_local("Cette fenêtre s'ouvrirait sur l'ordinateur de Seydam. Choisis le dossier dans la liste.")
    initial = (await req.json()).get("initial")
    path = await asyncio.to_thread(workspace.pick_folder, initial)
    if not path:
        return {"path": None}
    try:
        p = workspace.validate_root(path)
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e))
    return {"path": str(p), "name": p.name}


@app.post("/api/workspace/dossiers")
async def workspace_folders(req: Request):
    """Explorateur de dossiers dans le navigateur (téléphone, autre poste) : noms des sous-dossiers seulement."""
    from . import workspace
    path = (await req.json()).get("path")
    try:
        return await asyncio.to_thread(workspace.explorer, path)
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e))


# ── Profil de la machine ──────────────────────────────────────────────────────
@app.get("/api/profile")
def machine_profile():
    return profile.build(config.load())


# ── Studio ────────────────────────────────────────────────────────────────────
def _project(b: dict) -> tuple:
    try:
        root = workspace.validate_root(b.get("path") or "")
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    meta = studio.load(root)
    if not meta:
        raise HTTPException(404, "Ce dossier n'est pas un projet du Studio.")
    auth_web.check_project(root)  # partage : lecture seule ou édition ; exécuter et modifier exigent l'accès hôte
    return root, meta


def _studio_state(root, meta) -> dict:
    s = studio.state(root, meta)
    _prewarm_role(meta)
    s["designs"] = design_web.a_des_designs(root)
    s["estimate"] = profile.project_time(config.load(), len([t for t in s["tasks"] if not t["done"] and t["priority"] != "plus tard"])) if s["tasks"] else None
    return s


def _studio_call(fn, *a):
    try:
        return fn(*a)
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/studio/create")
async def studio_create(req: Request):
    b = await req.json()
    try:
        if not b.get("path") and b.get("mode") == "libre":      # conversation libre : le dossier est facultatif
            d, nom = await asyncio.to_thread(studio.dossier_neuf, b.get("idea") or "")
            b |= {"path": str(d), "name": b.get("name") or nom}
        meta = await asyncio.to_thread(studio.create, b.get("path") or "", b.get("name") or "", b.get("type") or "autre", b.get("level") or "debutant", b.get("idea") or "",
                                   b.get("mode") or "projet")
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    root = workspace.validate_root(b["path"])
    if auth_web.owner_id():
        auth.set_project(str(root), owner=auth_web.owner_id())
    projets.noter(auth_web.owner_id(), root, ouvert=time.time())
    return _studio_state(root, meta)


@app.post("/api/studio/open")
async def studio_open(req: Request):
    b = await req.json()
    try:
        root = workspace.validate_root(b.get("path") or "")
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    meta = studio.load(root)
    auth_web.check_project(root, write=False) if meta else auth_web.require_host()
    if not meta:
        return {"path": str(root), "name": root.name, "project": None,
                "empty": not any(not x.name.startswith(".") for x in root.iterdir())}
    projets.noter(auth_web.owner_id(), root, ouvert=time.time(), archive=False)
    return await asyncio.to_thread(_studio_state, root, meta)


@app.post("/api/studio/validate")
async def studio_validate(req: Request):
    b = await req.json()
    root, meta = _project(b)
    meta = await asyncio.to_thread(_studio_call, studio.validate_step, root, meta, b.get("step"))
    return await asyncio.to_thread(_studio_state, root, meta)


@app.post("/api/studio/back")
async def studio_back(req: Request):
    b = await req.json()
    root, meta = _project(b)
    meta = await asyncio.to_thread(_studio_call, studio.go_back, root, meta, b.get("step"))
    return await asyncio.to_thread(_studio_state, root, meta)


@app.post("/api/studio/meta")
async def studio_meta(req: Request):
    b = await req.json()
    root, meta = _project(b)
    meta = await asyncio.to_thread(studio.update_meta, root, meta, b.get("fields") or {})
    return await asyncio.to_thread(_studio_state, root, meta)


@app.post("/api/studio/tree")
async def studio_tree(req: Request):
    b = await req.json()
    root, _ = _project(b)
    return {"files": await asyncio.to_thread(studio.tree, root)}


@app.post("/api/studio/file")
async def studio_file(req: Request):
    """Lecture (content absent) ou enregistrement (content présent) d'un fichier depuis l'éditeur."""
    b = await req.json()
    root, meta = _project(b)
    ws = workspace.Workspace(str(root), "studio-" + meta["id"])
    try:
        p = ws.resolve(b.get("file") or "", must_exist=b.get("content") is None)
        if b.get("content") is None:
            if p.stat().st_size > 2_000_000:
                raise workspace.WorkspaceError("Fichier trop gros pour l'éditeur (plus de 2 Mo).")
            return {"file": ws.rel(p), "content": ws._read_text(p)}
        auth_web.check_project(root, write=True)
        if ".seydam" in Path(ws.rel(p)).parts or ".git" in Path(ws.rel(p)).parts:
            raise workspace.WorkspaceError("Dossier géré par Seydam.")
        _, ev = await asyncio.to_thread(ws.t_write_file, ws.rel(p), b["content"])  # l'utilisateur édite : sauvegarde et annulation comme pour Seydam
        return {"file": ws.rel(p), "saved": True, "change": ev.get("change")}
    except (workspace.WorkspaceError, OSError) as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/studio/checkpoint")
async def studio_checkpoint(req: Request):
    b = await req.json()
    root, _ = _project(b)
    cid = await asyncio.to_thread(studio.checkpoint, root, (b.get("message") or "Point de restauration manuel")[:120])
    return {"id": cid, "checkpoints": await asyncio.to_thread(studio.checkpoints, root)}


@app.post("/api/studio/restore")
async def studio_restore(req: Request):
    b = await req.json()
    root, meta = _project(b)
    msg = await asyncio.to_thread(_studio_call, studio.restore, root, b.get("id") or "")
    return {"message": msg, **(await asyncio.to_thread(_studio_state, root, studio.load(root)))}


@app.post("/api/studio/run")
async def studio_run(req: Request):
    b = await req.json()
    root, meta = _project(b)
    return await asyncio.to_thread(_studio_call, studio.run, root, meta, b.get("command"))


@app.post("/api/studio/stop")
async def studio_stop(req: Request):
    b = await req.json()
    _, meta = _project(b)
    return {"stopped": studio.stop(meta["id"])}


@app.post("/api/studio/output")
async def studio_output(req: Request):
    b = await req.json()
    _, meta = _project(b)
    return studio.run_output(meta["id"])


@app.post("/api/studio/mockup")
async def studio_mockup(req: Request):
    b = await req.json()
    root, meta = _project(b)
    return {"url": studio.mockup_url(meta, root, b.get("file") or "maquettes/index.html")}


@app.post("/api/workspace/undo")
async def workspace_undo(req: Request):
    from . import workspace
    b = await req.json()
    c = store.get(b.get("conversationId") or "")
    if c:
        auth_web.conv_access(c, "edit")
    if not c or not (c.get("workspace") or {}).get("path"):
        raise HTTPException(404, "conversation sans dossier de travail")
    ch = workspace.find_change(c["id"], str(b.get("changeId")))
    if not ch:
        raise HTTPException(404, "modification introuvable")
    try:
        msg = await asyncio.to_thread(workspace.undo_change, workspace.racines(c["workspace"]), ch)
    except (workspace.WorkspaceError, OSError) as e:
        raise HTTPException(400, str(e))
    for m in c["messages"]:
        for x in m.get("changes") or []:
            if x.get("id") == ch["id"]:
                x["undone"] = True
    store.save(c)
    return {"ok": True, "message": msg}


@app.get("/api/jobs")
def jobs():
    return list(JOBS.values())


@app.put("/api/kits")
@app.put("/api/capabilities")  # nouveau nom ; /api/kits reste pour la compatibilité
async def set_kits(req: Request):
    b = await req.json()
    st = config.load()
    if b.get("preset") in PRESETS:
        st["kits"], st["kitPreset"] = dict(PRESETS[b["preset"]]), b["preset"]
    else:
        st["kits"] = {k: bool((b.get("kits") or st["kits"]).get(k, False)) for k in config.DEFAULT_KITS}
        st["kitPreset"] = next((n for n, v in PRESETS.items() if v == st["kits"]), "personnalise")
    config.save(st)
    return {"kits": st["kits"], "kitPreset": st["kitPreset"]}


@app.put("/api/fonctions")
async def set_fonctions(req: Request):
    """{fonction: active ?} pour toute l'instance (chacun masque pour lui avec /api/auth/prefs → masquees)."""
    auth_web.require("reglages.admin")
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "demande invalide")
    return {"fonctions": await asyncio.to_thread(fonctions.modifier, b)}


@app.put("/api/settings")
async def set_settings(req: Request):
    b = await req.json()
    st = config.load()
    if b.get("goal") in ("speed", "balanced", "quality"):
        st["goal"] = b["goal"]
    if "searxng" in b:
        st["web"] = {**st.get("web", {}), "searxng": (b["searxng"] or "").strip() or None}
    if "autoRead" in b:
        st["voice"]["autoRead"] = bool(b["autoRead"])
    if "autoModel" in b:
        st["autoModel"] = bool(b["autoModel"])
    if b.get("voiceLang") in ("fr", "en", "es", "de", "it", "pt", "ar", "bm", "auto"):
        st["voice"]["lang"] = b["voiceLang"]
    config.save(st)
    return {"ok": True}


# ── Conversations ─────────────────────────────────────────────────────────────
@app.get("/api/conversations")
def conversations(q: str = ""):
    me = auth_web.current()
    out = []
    for c in store.listing(q):
        lvl = auth.access(c, me)
        if lvl:
            out.append({**c, "shared": lvl != "owner", "level": lvl})
    return out


@app.get("/api/conversations/{cid}")
async def conversation(cid: str):
    c = auth_web.conv_access(store.get(cid), "read")
    t = taches.TACHES.of_conv(cid)  # réponse en cours : l'interface s'y rattache
    return {**c, "access": auth.access(c, auth_web.current()), "liveTask": t.public() if t else None}


@app.delete("/api/conversations/{cid}")
async def delete_conversation(cid: str):
    if store.get(cid):
        auth_web.conv_access(store.get(cid), "owner")
    _supprimer_conv(cid)
    return {"ok": True}


@app.post("/api/conversations/supprimer")
async def delete_conversations(req: Request):
    """Plusieurs conversations d'un coup. Celles des autres comptes ne sont jamais touchées, même partagées."""
    ids = (await req.json()).get("ids")
    if not isinstance(ids, list) or not ids or len(ids) > 5000 or not all(isinstance(i, str) for i in ids):
        raise HTTPException(400, "Choisis au moins une conversation.")
    me, faites = auth_web.current(), []
    for cid in dict.fromkeys(ids):
        c = store.get(cid)
        if c and auth.access(c, me) == "owner":
            _supprimer_conv(cid)
            faites.append(cid)
        await asyncio.sleep(0)   # une longue liste ne bloque pas les réponses en cours
    return {"supprimees": faites, "gardees": len(set(ids)) - len(faites)}


def _supprimer_conv(cid: str) -> None:
    t = taches.TACHES.of_conv(cid)
    if t:  # conversation supprimée : sa réponse en cours s'arrête
        taches.TACHES.arreter(t)
    store.delete(cid)
    cours.supprimer(cid)
    examen.supprimer(cid)   # les notions acquises restent au profil


@app.patch("/api/conversations/{cid}")
async def rename_conversation(cid: str, req: Request):
    c = auth_web.conv_access(store.get(cid), "edit")
    c["title"] = ((await req.json()).get("title") or c["title"])[:80]
    store.save(c)
    return {"ok": True}


@app.post("/api/upload")
async def upload(file: UploadFile):
    data = await file.read()
    if len(data) > 50e6:
        raise HTTPException(413, "Fichier trop volumineux (50 Mo max).")
    name = re.sub(r'[<>:"|?*\\/]', "_", Path(file.filename or "fichier").name)
    ext = Path(name).suffix.lower()
    kind = "image" if ext in IMAGE_EXT else "data" if ext in DATA_EXT else "doc"
    if kind == "doc" and docs.read_bytes(name, data) is None:
        raise HTTPException(415, "Format non pris en charge, ou fichier abîmé (formats lus : PDF, Word, Excel, PowerPoint, OpenDocument, RTF, texte et code).")
    if kind == "data" and ext not in (".csv", ".tsv"):
        from . import office
        if office.read(name, data) is None:
            raise HTTPException(415, "Classeur illisible (fichier abîmé ou protégé par un mot de passe).")
    aid = uuid.uuid4().hex[:12]
    d = agent.UPLOADS() / aid
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)
    return {"id": aid, "name": name, "kind": kind, "size": len(data)}


@app.get("/api/uploads/{aid}/{name}")
def get_upload(aid: str, name: str):
    f = (agent.UPLOADS() / aid / name).resolve()
    if not re.fullmatch(r"[a-f0-9]{12}", aid) or agent.UPLOADS().resolve() not in f.parents or not f.exists():
        raise HTTPException(404)
    inline = f.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf", ".txt", ".csv")
    return FileResponse(f, filename=None if inline else f.name)


def _sse(ev: dict) -> bytes:
    if ev.get("type") in ("error", "notice") and "code" not in ev:  # message connu : code stable, traduit par l'interface
        code, vs = errors.classify(ev.get("error") if ev["type"] == "error" else ev.get("text"))
        if code:
            ev = {**ev, "code": code, **({"vars": vs} if vs else {})}
    return f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode()


FALLBACK_TRIES = 3  # modèles essayés au plus quand un serveur distant tombe (un chargement local peut prendre du temps)


def _fallback_sync(failed: str, allowed: set | None = None, instance: bool = True) -> tuple[str | None, str]:
    """Serveur distant injoignable : bascule sur un autre modèle disponible (voir providers.fallback_order).
    instance=False : repli pour une réponse d'un compte, parmi ses modèles permis (`allowed`), sans changer le modèle
    de l'instance ni celui des autres comptes (un modèle distant est seulement testé)."""
    st = config.load()
    loaded = ((RT.local or {}).get("model") or {}).get("id")
    names = {m["id"]: m["name"] for m in providers.all_models(st)}
    cands = [m for m in providers.fallback_order(st, failed, loaded) if (allowed is None or m in allowed) and not _loaded_conflict(m)]
    for mid in cands[:FALLBACK_TRIES]:
        if instance:
            ok = _charger(mid, True, False)
        elif providers.is_remote(mid):
            ok = providers.reachable(st, providers.split(mid)[0])[0]
        else:
            ok = _charger(mid, False, False)
        if ok:
            return mid, names.get(mid, mid)
    return None, ""


async def _agent_events(c: dict, st: dict, rt: dict, settings: dict):
    """agent.run, avec repli : si le serveur distant du modèle actif ne répond pas avant le premier mot (ou vient d'échouer),
    on passe sur un autre modèle disponible et on relance une fois. `rt` est mis à jour sur place."""
    for attempt in (0, 1):
        retry, produced, err_ev, outils = False, False, None, False
        machine = bool(rt.get("remote")) and bool((providers.server(config.load(), rt["remote"]) or {}).get("machine"))
        seul = bool(rt.get("remote") and providers.is_down(rt.get("id") or ""))  # ce modèle est saturé, pas tout le serveur
        down = rt.get("remote") and attempt == 0 and (providers.is_down(rt["remote"]) or providers.is_down(rt.get("id") or ""))
        if down:  # échec il y a quelques secondes : inutile d'attendre un nouveau délai de connexion
            retry, err_ev = True, {"type": "error", "error": down, "unreachable": True}
        else:
            gen = agent.run(c, st, rt, settings)
            replie = attempt == 1 and not rt.get("remote")  # repli sur le moteur local : sa place compte comme une autre
            try:
                with taches.TACHES.moteur.compter() if replie else contextlib.nullcontext():
                    async for ev in gen:
                        t = ev["type"]
                        if t == "error" and ev.get("unreachable") and rt.get("remote") and attempt == 0 and (not produced or (machine and not outils)):
                            retry, err_ev = True, ev
                            if produced:  # machine reliée éteinte en pleine réponse : une autre la reprend depuis le début
                                yield {"type": "replace", "text": ""}
                            break
                        if t in ("delta", "reasoning", "tool_start", "tool_end"):
                            produced = True
                            outils = outils or t == "tool_start"
                        yield ev
            finally:
                await gen.aclose()
        if not retry:
            return
        yield {"type": "tool_start", "name": "switch_model", "args": {"id": rt.get("id")}}
        me = auth_web.current()
        st_now = config.load()
        label = (rt.get("gouv") or {}).get("label") or gouvernance.etiquette_conversation(c)
        allowed = {m["id"] for m in allowed_models(st_now, me) if gouvernance.modele_permis(st_now, label, m["id"])}
        to, name = await asyncio.to_thread(_fallback_sync, rt.get("id") or "", allowed, False)
        if not to:
            yield {"type": "tool_end", "name": "switch_model", "summary": "aucun autre modèle disponible"}
            yield {k: v for k, v in err_ev.items() if k not in ("unreachable", "sature")}
            return
        yield {"type": "tool_end", "name": "switch_model", "summary": f"{name} (repli : " + ("modèle indisponible" if seul or (err_ev or {}).get("sature") else "serveur distant injoignable") + ")"}
        d = auth.load()
        if not (seul or err_ev.get("sature")) and (iam.model_choice(_chooser(me, d), d)["default"] or {}).get("id") == rt.get("id"):
            _set_user_default(me, to)  # son modèle est en panne : le repli devient son choix (il peut y revenir à tout moment)
        yield {"type": "model", "id": to}
        g = rt.get("gouv")
        rt.clear(); rt.update(RT.ctx_for(to) or RT.ctx())
        if g:
            rt["gouv"] = g


SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
SAVE_EVERY_S = 1.5  # enregistrement de la réponse en cours, au plus toutes les 1,5 s pendant l'écriture


def _loaded_conflict(to: str | None) -> bool:
    """Vrai si passer sur `to` rechargerait le moteur local alors que des réponses l'utilisent ou attendent leur tour."""
    return bool(to) and not providers.is_remote(to) and to != RT.loaded_local() and taches.TACHES.moteur.occupe()


def _persist(cid: str, msg: dict, tid: str | None, final: bool, interrupted: bool = False, arretee: bool = False) -> bool:
    """Enregistre la réponse dans la conversation relue sur le disque (un renommage, une note ou une annulation faits
    pendant la réponse ne sont pas écrasés). La version en cours porte l'identifiant de sa tâche (`partial`) : elle est
    remplacée à chaque enregistrement, et marquée interrompue si le serveur s'arrête avant la fin."""
    fresh = store.get(cid)
    if fresh is None:  # conversation supprimée pendant la réponse
        return False
    msgs = [m for m in fresh["messages"] if not (tid and m.get("partial") == tid)]
    m = dict(msg)
    if tid and not final:
        m["partial"] = tid
    if interrupted:
        m["interrupted"] = True
    if arretee:  # arrêt demandé, ou réponse coupée malgré les reprises : dit sous la réponse, avec « Continuer »
        m["coupee"] = True
    if m["content"] or m["tools"] or (not final and m.get("reasoning")):
        msgs.append(m)
    fresh["messages"] = msgs
    store.save(fresh, annoncer=final)  # les autres appareils suivent la réponse par son flux, pas par ses enregistrements
    return True


def _recover_interrupted() -> int:
    """Au démarrage : une réponse restée « en cours » (serveur arrêté brutalement) est gardée et marquée interrompue.
    Aucune tâche fantôme : les tâches ne vivent que dans le serveur qui les a lancées."""
    n = 0
    if not P.conversations.exists():
        return 0
    for f in P.conversations.glob("*.json"):
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        hit = [m for m in c.get("messages") or [] if m.get("partial") and not m.get("interrupted")]
        if hit:
            for m in hit:
                m["interrupted"] = True
            store.save(c, touch=False)
            n += 1
    return n


_FOND: set = set()   # travaux lancés après une réponse, gardés jusqu'à leur fin


async def _reponse(c: dict, st: dict, settings: dict, switch_to: str | None, why: str, studio_ctx: tuple, first: bool, t,
                   base: str | None = None):
    """Une réponse complète, en événements : choix du modèle, place dans la file du moteur local, agent, enregistrement
    au fil de l'eau, point de restauration du Studio, titre. `t` : la tâche (None : mode vocal, lié à sa connexion).
    `base` : modèle du compte (son choix, celui de son équipe ou de l'instance) ; `switch_to` : modèle proposé par le
    routeur pour ce message. Un modèle distant ne change rien pour les autres ; un modèle local différent de celui chargé
    attend que le moteur soit libre (temps partagé, dans l'ordre d'arrivée), puis il est chargé pour cette réponse."""
    sroot, smeta, tasks_before = studio_ctx
    mot = taches.TACHES.moteur
    tid = t.id if t else None
    stats: dict = {}
    slot = None  # "excl" pendant un changement de modèle local, "part" ensuite
    busy = auth_web.busy_enter()
    ACTIVE["n"] += 1
    names = {m["id"]: m["name"] for m in providers.all_models(st)}
    base = base or (RT.info["model"] or {}).get("id")
    try:
        yield {"type": "conversation", "id": c["id"], "title": c["title"]}
        if t:
            yield {"type": "task", "id": t.id}
        target = switch_to or base
        local_swap = lambda m: bool(m) and not providers.is_remote(m) and m != RT.loaded_local()  # noqa: E731
        # gouvernance : l'étiquette de la conversation décide jusqu'où ses données peuvent aller. Modèle non permis :
        # le routeur prend un modèle permis (local, ou serveur de l'entreprise), sinon refus clair.
        gcfg = gouvernance.charger()
        glabel = gouvernance.etiquette_conversation(c, gcfg)
        forced = False
        if not gouvernance.modele_permis(st, glabel, target, gcfg):
            ok_ids = {m["id"] for m in allowed_models(st)}
            alt = gouvernance.alternative(st, glabel, target, ok_ids, RT.loaded_local(), gcfg)
            if not alt:
                dest = gouvernance.destination_modele(st, target)
                srv = providers.server(st, providers.split(target)[0]) if providers.is_remote(target) else None
                yield {"type": "error", "error": gouvernance.message_refus(glabel, dest, (srv or {}).get("name") or names.get(target, target))}
                return
            switch_to, target, forced = alt, alt, True
            why = f"règle de gouvernance : données « {glabel} »"
        # machine prévue occupée : la demande part vers une machine reliée, aussi capable, qui a une place maintenant
        der = next((m for m in reversed(c["messages"]) if m.get("role") == "user"), {})
        ailleurs = machines.repartir(st, target, RT.loaded_local(), {m["id"] for m in allowed_models(st)}, glabel,
                                     any(a.get("kind") == "image" for a in der.get("attachments") or []))
        if ailleurs:
            switch_to, target, why = ailleurs, ailleurs, "l'autre machine est occupée"
        if switch_to and switch_to != base and local_swap(switch_to) and mot.occupe() and not forced:
            # suggestion du routeur : on n'impose ni attente ni rechargement aux autres réponses en cours
            yield {"type": "tool_start", "name": "switch_model", "args": {"id": switch_to}}
            yield {"type": "tool_end", "name": "switch_model", "summary": f"{names.get(switch_to, switch_to)} : modèle actuel conservé (une autre réponse l'utilise)"}
            target, switch_to = base, None
        waited = False
        if local_swap(target):
            if t:
                waited = mot.occupe()
                await mot.prendre(t, exclusive=True); slot = "excl"  # à son tour : le moteur entier, le temps de charger
            elif mot.occupe():  # mode vocal : aucune attente ; repli explicite sur le modèle chargé s'il est permis
                loaded = RT.loaded_local()
                if loaded and any(m["id"] == loaded for m in allowed_models(st)):
                    yield {"type": "tool_start", "name": "switch_model", "args": {"id": target}}
                    yield {"type": "tool_end", "name": "switch_model", "summary": f"{names.get(loaded, loaded)} (repli : le moteur local sert une autre réponse)"}
                    target = loaded
                else:
                    yield {"type": "error", "error": "Le moteur local sert une autre réponse avec un autre modèle : réessaie dans un instant."}
                    return
        if local_swap(target) or (switch_to and target == switch_to):
            name = names.get(target, target)
            yield {"type": "tool_start", "name": "switch_model", "args": {"id": target}}
            ok = await asyncio.to_thread(RT.launch, target, False) if local_swap(target) else True
            label = why or ("en attente du moteur local, qui servait un autre modèle" if waited else "ton modèle")
            yield {"type": "tool_end", "name": "switch_model", "summary": f"{name} ({label})" if ok else "échec, modèle actuel conservé"}
            if not ok:
                if target != base and base and (providers.is_remote(base) or base == RT.loaded_local()) and not forced:
                    target = base
                else:
                    yield {"type": "model", "id": None}
                    yield {"type": "error", "error": RT.info["error"] or "Le modèle n'a pas pu démarrer."}
                    return
            yield {"type": "model", "id": target}
        if t is not None and not providers.is_remote(target):  # moteur local : une place parmi ses emplacements, sinon la file d'attente
            if slot == "excl":
                mot.degrader()
            else:
                await mot.prendre(t)
                if RT.loaded_local() != target:  # un autre compte a changé le modèle pendant l'attente : rechargement, à son tour
                    mot.rendre()
                    await mot.prendre(t, exclusive=True)
                    if RT.loaded_local() != target and not await asyncio.to_thread(RT.launch, target, False):
                        mot.rendre(True)
                        yield {"type": "error", "error": RT.info["error"] or "Le modèle n'est pas prêt."}
                        return
                    mot.degrader()
            slot = "part"
        elif slot == "excl":
            mot.rendre(True); slot = None
        rt = RT.ctx_for(target)
        if rt is None:
            yield {"type": "error", "error": RT.info["error"] or "Le modèle n'est pas prêt."}
            return
        src = ("tache" if c.get("task") else "vocal" if settings.get("voice") else "studio" if smeta else
               "atelier" if (c.get("workspace") or {}).get("path") else "recherche" if settings.get("deep") else "discussion")
        gouvernance.attacher(rt, glabel, c.get("owner"), src, c["id"])
        neuf = lambda: {"role": "assistant", "content": "", "reasoning": "", "kits": [], "sources": [], "charts": [], "tools": [], "outputs": [], "changes": [], "ts": time.time()}  # noqa: E731
        msg = neuf()
        # toujours posé ici, jamais repris de ce qu'envoie le navigateur
        settings = {**settings, "courrier": (lambda: _courrier_direct(c["id"], t.uid)) if t else None}
        coupee = False
        saved = 0.0  # premier enregistrement dès le premier événement, puis au plus toutes les SAVE_EVERY_S
        try:
            async for ev in _agent_events(c, st, rt, settings):
                k = ev["type"]
                if k == "message":  # la réponse se poursuit sous le message écrit pendant le travail
                    _persist(c["id"], msg, tid, final=True)
                    user = {"role": "user", "content": ev["content"], "attachments": ev["attachments"], "ts": time.time()}
                    fresh = store.get(c["id"])
                    if fresh:
                        fresh["messages"].append(user)
                        store.save(fresh)
                    c["messages"] += ([msg] if msg["content"] or msg["tools"] else []) + [user]  # si un autre modèle prend le relais
                    msg = neuf()
                    yield ev
                    yield {"type": "attente", "liste": courrier.liste(c["id"])}
                    continue
                if k == "skill":
                    msg["skill"] = ev["skill"]
                elif k == "delta":
                    msg["content"] += ev["text"]
                elif k == "reasoning":
                    msg["reasoning"] += ev["text"]
                elif k == "replace":
                    msg["content"] = ev["text"]
                elif k == "round":
                    if msg["content"] and not msg["content"].endswith("\n\n"):
                        msg["content"] += "\n\n"
                elif k == "kits":
                    msg["kits"] = ev["kits"]
                elif k == "sources":
                    msg["sources"] = ev["sources"]
                elif k == "tool_end":
                    msg["tools"].append({x: ev.get(x) for x in ("name", "summary", "code", "language", "stdout", "stderr", "command", "exitCode", "refused", "cours", "exercice", "notes", "vue")}
                                        | ({"equipe": ev["equipe"]} if ev.get("equipe") else {}))
                    if ev.get("change"):
                        msg["changes"].append(ev["change"])
                    msg["changes"] += ev.get("changes") or []
                    if ev.get("plan"):  # mode libre : dernière version de la liste de tâches
                        msg["plan"] = ev["plan"]
                    msg["charts"] += ev.get("charts") or []
                    msg["outputs"] += ev.get("outputs") or []
                    msg["sources"] = msg["sources"] + [s for s in ev.get("sources") or [] if s["n"] not in {x["n"] for x in msg["sources"]}]
                elif k == "error":
                    coupee = True
                elif k == "done":
                    coupee = bool(ev.get("coupee"))
                    tm = ev.get("timings") or {}
                    msg["stats"] = {"tps": round(tm.get("predicted_per_second") or 0, 1), "tokens": tm.get("predicted_n"), "pps": round(tm.get("prompt_per_second") or 0)}
                    stats = msg["stats"] if not providers.is_remote(target) else {}
                    msg["kits"], msg["sources"] = ev["kits"], ev["sources"] or msg["sources"]
                    if ev.get("verif"):
                        msg["verif"] = ev["verif"]
                yield ev
                # tâche : la réponse en cours est enregistrée au fil de l'eau (rien n'est perdu si le serveur s'arrête)
                if t and (msg["content"] or msg["tools"] or msg["reasoning"]) and (k in ("tool_end", "approval", "round") or time.time() - saved > SAVE_EVERY_S):
                    _persist(c["id"], msg, tid, final=False); saved = time.time()
        except (httpx.HTTPError, OSError, providers.ProviderError) as e:
            coupee = True
            yield {"type": "error", "error": f"Moteur injoignable : {providers.redact(e)}"}
        finally:  # même arrêtée par l'utilisateur, la réponse partielle est gardée
            _persist(c["id"], msg, tid, final=True, interrupted=bool(t and t.shutdown),
                     arretee=bool(msg["content"]) and (coupee or bool(t and t.stopping and not t.shutdown)))
        if smeta:  # une tâche du plan vient d'être cochée : point de restauration
            done = [x for x in studio.parse_tasks(sroot) if x["done"] and x["id"] not in tasks_before]
            if done:
                cp = await asyncio.to_thread(studio.checkpoint, sroot, "Tâche terminée : " + " ; ".join(f"{x['id']} · {x['title']}" for x in done))
                yield {"type": "studio_tasks", "done": [x["id"] for x in done], "checkpoint": cp}
        if first and msg["content"] and not c.get("sentinelle"):  # Sentinelle : le titre daté est gardé
            title = await agent.make_title(rt, c["messages"][0]["content"], msg["content"])
            if title:
                fresh = store.get(c["id"])
                if fresh and fresh["title"] == c["title"]:  # renommée à la main pendant la réponse : ce nom est gardé
                    fresh["title"] = title; store.save(fresh)
                    c["title"] = title
                    if t:
                        t.title = title
                    yield {"type": "title", "id": c["id"], "title": title}
    finally:
        if slot:
            mot.rendre(slot == "excl")
            if stats.get("tps"):
                _FOND.add(f := asyncio.create_task(asyncio.to_thread(RT.replacer, stats["tps"], stats.get("tokens") or 0)))
                f.add_done_callback(_FOND.discard)
        auth_web.busy_exit(busy)
        ACTIVE["n"] -= 1; ACTIVE["last"] = time.time()


def _courrier_direct(cid: str, uid: str) -> list[dict]:
    """Messages en attente transmissibles entre deux étapes, retirés de la file dans l'ordre d'arrivée."""
    pris = []
    while (m := courrier.premier(cid, uid)) and courrier.direct(m):
        pris.append(courrier.retirer(cid, m["id"]))
    return pris


async def _enchainer(t, tour: SimpleNamespace, b: dict, me: dict):
    """La réponse demandée, puis celles des messages écrits entre-temps et pas encore lus, dans la même tâche."""
    while True:
        if tour.quota.get("etat") == "alerte":  # seuil d'alerte du quota franchi : prévenir, sans bloquer
            yield {"type": "notice", "text": tour.quota["message"], "level": "warn"}
        echec = False
        async for ev in _reponse(tour.c, tour.st, tour.settings, tour.switch_to, tour.why, tour.studio, tour.first, t, tour.base):
            echec = echec or ev["type"] == "error"
            yield ev
        m = courrier.premier(tour.c["id"], me["id"]) if t and not echec else None
        if not m:
            return
        try:
            c = auth_web.conv_access(store.get(tour.c["id"]), "edit")
            tour = await _preparer({**b, "content": m["content"], "attachments": m.get("attachments") or [], "regenerate": False}, me, c,
                                   user_model(config.load(), me), attente=m["id"])
        except HTTPException as e:  # quota atteint, dossier disparu… : le message reste en attente, rien n'est perdu
            yield {"type": "notice", "text": str(e.detail), "level": "warn"}
            return
        yield {"type": "message", "id": m["id"], "content": m["content"], "attachments": m.get("attachments") or []}
        yield {"type": "attente", "liste": courrier.liste(tour.c["id"])}


async def _notee(t, tour: SimpleNamespace, b: dict, me: dict, noter: bool = True):
    """La réponse, notée sur le disque tant qu'elle n'est pas finie : un arrêt de Seydam ne la fait pas perdre."""
    if noter and tour.kind == "chat":
        await asyncio.to_thread(reprise.noter, tour.c["id"], me["id"], b.get("settings"))
    try:
        async with contextlib.aclosing(_enchainer(t, tour, b, me)) as suite:
            async for ev in suite:
                yield ev
    finally:
        if not t.shutdown:
            reprise.oublier(tour.c["id"])


async def _reprendre(cid: str, note: dict) -> bool:
    """Relance la réponse perdue à l'arrêt, avec les droits du compte tels qu'ils sont maintenant."""
    st = config.load()
    c = store.get(cid)
    if not reprise.possible(c):
        return False
    users = auth.load()["users"]
    me = auth.get_user(note.get("uid")) if users else dict(auth.LOCAL)
    if not me or me.get("disabled"):
        return False
    auth_web.CURRENT.set(me)
    base = user_model(st, me)
    if not base or providers.is_remote(base):   # jamais de demande à un service distant sans la personne
        return False
    c = auth_web.conv_access(c, "edit")
    b = {"conversationId": cid, "content": "", "attachments": [], "regenerate": True, "settings": note.get("settings") or {}}
    if c["messages"][-1]["role"] == "user":   # arrêt avant le moindre mot : la question est reposée telle quelle
        q = c["messages"].pop()
        b.update(content=q.get("content") or "", attachments=q.get("attachments") or [], regenerate=False)
    tour = await _preparer(b, me, c, base)
    if tour.switch_to and providers.is_remote(tour.switch_to):
        tour.switch_to, tour.why = None, ""
    t = taches.TACHES.lancer(cid, me["id"], tour.kind, tour.c["title"], lambda t: _notee(t, tour, b, me, noter=False))
    t.depart = len(tour.c["messages"])
    return True


async def _suivre(t, start: int = 0):
    """Flux SSE d'une tâche depuis l'index `start` : quitter ce flux (onglet fermé) ne l'arrête pas."""
    async for _i, ev in t.follow(start):
        yield _sse(ev)


def _task_view(t, me: dict) -> dict | None:
    """Tâche visible seulement par qui a accès à sa conversation."""
    c = store.get(t.cid)
    if not c or not auth.access(c, me):
        return None
    return {**t.public(), "title": c.get("title") or t.title, "workspace": bool((c.get("workspace") or {}).get("path")), "studio": c.get("studio")}


@app.get("/api/tasks")
async def tasks_list():
    """Réponses en cours, en attente ou finies depuis peu (indicateurs de la liste des conversations, notifications)."""
    me = auth_web.current()
    return [v for v in (_task_view(t, me) for t in taches.TACHES.listing()) if v]


def _task_for(tid: str, need: str):
    t = taches.TACHES.get(tid)
    if not t:
        raise HTTPException(404, "Tâche introuvable ou terminée depuis longtemps.")
    auth_web.conv_access(store.get(t.cid), need)
    return t


@app.get("/api/tasks/{tid}/events")
async def task_events(tid: str, req: Request):
    """Rattachement : rejoue les événements de la tâche depuis l'index `from` (0 : depuis le début), puis la suite en direct."""
    t = _task_for(tid, "read")
    try:
        start = max(0, int(req.query_params.get("from") or 0))
    except ValueError:
        start = 0
    return StreamingResponse(_suivre(t, start), media_type="text/event-stream", headers={**SSE_HEADERS, "X-Task-Id": t.id})


@app.post("/api/tasks/{tid}/stop")
async def task_stop(tid: str):
    """Arrêt explicite (bouton Stop) : seul moyen d'annuler une réponse ; la partie déjà écrite est gardée."""
    t = _task_for(tid, "edit")
    return {"ok": taches.TACHES.arreter(t), "status": t.status}


@app.post("/api/chat")
async def chat(req: Request):
    b = await req.json()
    me = auth_web.current()
    base = user_model(config.load(), me)
    # modèle local pas encore chargé : il le sera à son tour (le chargement en cours, au démarrage, est attendu) ;
    # refus seulement si rien n'est utilisable, ou si ce modèle vient d'échouer à démarrer
    if not base or (not providers.is_remote(base) and RT.info["status"] == "error" and base == (RT.info["model"] or {}).get("id")):
        raise HTTPException(503, "Le modèle n'est pas prêt.")
    voice = bool((b.get("settings") or {}).get("voice"))  # mode vocal : lié à sa connexion, hors file d'attente
    c = auth_web.conv_access(store.get(b["conversationId"]), "edit") if b.get("conversationId") and store.get(b["conversationId"]) else None
    if not voice:
        try:
            taches.TACHES.check(c and c["id"], me["id"])
        except taches.Refus as e:
            raise HTTPException(e.code, str(e)) from e
    tour = await _preparer(b, me, c, base)
    if voice:  # conversation vocale : la couper (l'utilisateur reprend la parole) arrête la réponse, comme avant
        async def direct():
            async for ev in _enchainer(None, tour, b, me):
                yield _sse(ev)
        return StreamingResponse(direct(), media_type="text/event-stream", headers=SSE_HEADERS)
    try:
        t = taches.TACHES.lancer(tour.c["id"], me["id"], tour.kind, tour.c["title"], lambda t: _notee(t, tour, b, me))
    except taches.Refus as e:
        raise HTTPException(e.code, str(e)) from e
    t.depart = len(tour.c["messages"])
    return StreamingResponse(_suivre(t), media_type="text/event-stream", headers={**SSE_HEADERS, "X-Task-Id": t.id})


@app.post("/api/conversations/{cid}/attente")
async def attente_ajouter(cid: str, req: Request):
    """Écrire pendant que Seydam travaille : lu à la prochaine étape, ou juste après la réponse (voir courrier.py)."""
    b = await req.json()
    c = auth_web.conv_access(store.get(cid), "edit")
    t = taches.TACHES.of_conv(cid)
    if not t or t.stopping:
        raise HTTPException(409, "La réponse est terminée : envoie ton message normalement.")
    if t.uid != auth_web.current()["id"]:  # la tâche agit avec les droits et les dossiers de qui l'a lancée
        raise HTTPException(403, "Seule la personne qui a lancé cette réponse peut lui écrire pendant qu'elle travaille.")
    try:
        file = courrier.ajouter(c["id"], t.uid, b.get("content"), b.get("attachments"))
    except courrier.Plein as e:
        raise HTTPException(400, str(e)) from e
    t.push({"type": "attente", "liste": file})
    return {"attente": file}


@app.delete("/api/conversations/{cid}/attente/{mid}")
async def attente_retirer(cid: str, mid: str):
    """Retire un message pas encore lu et le renvoie (pour le modifier, ou l'envoyer après un arrêt)."""
    auth_web.conv_access(store.get(cid), "edit")
    m = next((x for x in courrier.liste(cid) if x["id"] == mid), None)
    if not m or m.get("uid") != auth_web.current()["id"]:
        raise HTTPException(404, "Ce message a déjà été lu.")
    courrier.retirer(cid, mid)
    file, t = courrier.liste(cid), taches.TACHES.of_conv(cid)
    if t:
        t.push({"type": "attente", "liste": file})
    return {"message": m, "attente": file}


async def _preparer(b: dict, me: dict, c: dict | None, base: str | None, attente: str | None = None) -> SimpleNamespace:
    """Un message prêt pour sa réponse : contrôles, enregistrement, étape du Studio, choix du modèle, compétence.
    `attente` : message écrit pendant la réponse précédente, retiré de la file au moment où il rejoint la conversation."""
    if examen.occupe(auth_web.owner_id()):
        raise HTTPException(409, "Tu passes un examen : Seydam répondra de nouveau quand il sera terminé.")
    ap = (b.get("settings") or {}).get("learn")
    if isinstance(ap, dict):   # leçon de langue pratiquée en conversation : son contenu vient du cours, jamais de la page
        ap["lecon"] = cours_web.pour_pratique(ap.get("cours"))
    # pilotage : quota de jetons ou budget atteint → refus clair (avant d'écrire quoi que ce soit)
    try:
        quota = pilotage.exiger(auth_web.owner_id())
    except pilotage.QuotaDepasse as e:
        raise HTTPException(429, str(e)) from e
    # gouvernance : étiquette choisie à l'envoi (nouvelle conversation, ou conversation encore sans étiquette)
    lab = (b.get("settings") or {}).get("label")
    if lab is not None and lab not in gouvernance.LABELS:
        raise HTTPException(400, "Étiquette inconnue : public, interne, confidentiel ou secret.")
    if lab and not gouvernance.peut_poser(me, lab, c):
        raise HTTPException(403, "Étiquette plus basse que celle imposée à ton équipe : demande à un responsable de la gouvernance.")
    if c is not None and c.get("sentinelle"):  # analyse d'un rapport Sentinelle : réservée à sentinelle.use
        auth_web.require("sentinelle.use")
    if c is None:
        c = store.new((b.get("content") or "Nouvelle conversation").strip()[:60] or "Nouvelle conversation", owner=auth_web.owner_id())
    if lab and (not c.get("label") or gouvernance.RANK[lab] > gouvernance.RANK[c["label"]]):  # monter : toujours permis
        c["label"] = lab
    w = (b.get("settings") or {}).get("workspace")
    if (w or {}).get("path"):  # Atelier et Studio agissent sur la machine hôte
        auth_web.require("studio.use" if (b.get("settings") or {}).get("studio") else "atelier.use")
        if not fonctions.active("studio" if (b.get("settings") or {}).get("studio") else "atelier"):
            raise HTTPException(403, fonctions.ARRET)
        try:
            dossiers = workspace.racines(w)
        except workspace.WorkspaceError as e:
            raise HTTPException(400, str(e)) from e
        for d in dossiers:
            if studio.load(d):
                auth_web.check_project(d, write=True)
    if w is not None:  # le dossier de travail est mémorisé avec la conversation
        c["workspace"] = w if w.get("path") else None
    if attente:
        courrier.oter(c, attente)
    else:
        courrier.mettre_de_cote(c)
    if b.get("regenerate") and c["messages"] and c["messages"][-1]["role"] == "assistant":
        cours.oublier_exercices(c["id"], [t["exercice"] for t in c["messages"].pop().get("tools") or [] if t.get("exercice")])
    else:
        c["messages"].append({"role": "user", "content": b.get("content") or "", "attachments": b.get("attachments") or [], "ts": time.time()})
        if (n := (b.get("settings") or {}).get("lecon")) and cours.ouvrir(c["id"], str(n)):
            c["messages"][-1]["lecon"] = str(n)   # l'écran retrouve ainsi la leçon dans la conversation
        if (b.get("settings") or {}).get("exercice"):
            c["messages"][-1]["exercice"] = True
    store.save(c)
    st = config.load()
    first = len(c["messages"]) == 1
    # Studio : le rôle du modèle suit l'étape (raisonnement pour les specs et le plan, code pour la construction)
    sroot, smeta, studio_role, tasks_before = None, None, None, set()
    if (b.get("settings") or {}).get("studio") and (c.get("workspace") or {}).get("path"):
        try:
            sroot = workspace.validate_root(c["workspace"]["path"]); smeta = studio.load(sroot)
        except workspace.WorkspaceError:
            smeta = None
        if smeta:
            c["studio"] = smeta["id"]; store.save(c)
            smeta.setdefault("turns", {})[smeta["step"]] = smeta.get("turns", {}).get(smeta["step"], 0) + 1  # messages de l'utilisateur par étape
            studio.save(sroot, smeta)
            studio_role = "code" if smeta.get("mode") == "libre" else next(r for i, n, r, g in studio.STEPS if i == smeta["step"])
            tasks_before = {t["id"] for t in studio.parse_tasks(sroot) if t["done"]}
    if smeta or (c.get("workspace") or {}).get("path"):   # Atelier, Studio : le modèle que la personne y a choisi
        base = _modele_code(st, me) or base
    # Choix automatique du modèle (image → vision, code → spécialiste, raisonnement difficile → modèle qui réfléchit)
    last = c["messages"][-1] if c["messages"][-1]["role"] == "user" else next((m for m in reversed(c["messages"]) if m["role"] == "user"), {})
    switch_to, why = (None, "")
    if (b.get("settings") or {}).get("autoModel", st.get("autoModel", True)):
        has_img = any(a.get("kind") == "image" for a in last.get("attachments") or [])
        cur = base  # le modèle du compte ; modèles distants : seulement ceux permis au choix automatique (ou choisis à la main)
        ok_ids = {m["id"] for m in allowed_models(st, me)}
        switch_to, why = router.choose(last.get("content", ""), has_img, [m for m in providers.auto_models(st, cur) if m["id"] in ok_ids], cur,
                                       want=studio_role, **{**_route_kw(st), "preferred": user_preferred(st, me),
                                                            "voice": bool((b.get("settings") or {}).get("voice")) or voice_web.session_open()})
    if switch_to and scheduler.SCHED.running:  # une tâche programmée utilise le moteur : on garde le modèle chargé
        switch_to, why = None, ""
    # Compétence : « @nom » dans le message, sinon choix automatique si une compétence est clairement pertinente
    settings = dict(b.get("settings") or {})
    settings.pop("skill", None)  # jamais fournie par le navigateur : résolue ici, avec les droits du compte
    if last.get("content") and not (c.get("workspace") or {}).get("path") and not c.get("sentinelle"):
        from . import skills
        sk, _ = await asyncio.to_thread(skills.find_mention, last["content"], me)
        auto = False
        if not sk and settings.get("autoSkill", True) and not settings.get("voice"):
            sk, _score = await asyncio.to_thread(skills.auto_pick, last["content"], me)
            auto = bool(sk)
        if sk:
            settings.update(skill=sk, skillAuto=auto)

    kind = "studio" if smeta else "atelier" if (c.get("workspace") or {}).get("path") else "deep" if settings.get("deep") else "chat"

    return SimpleNamespace(c=c, st=st, settings=settings, switch_to=switch_to, why=why, studio=(sroot, smeta, tasks_before),
                           first=first, quota=quota, kind=kind, base=base)


# ── Apprentissage ─────────────────────────────────────────────────────────────
@app.post("/api/feedback")
async def feedback(req: Request):
    b = await req.json()
    c = auth_web.conv_access(store.get(b["conversationId"]), "edit")
    i = int(b["index"])
    if i < 0 or i >= len(c["messages"]) or c["messages"][i]["role"] != "assistant":
        raise HTTPException(404)
    q = next((m["content"] for m in reversed(c["messages"][:i]) if m["role"] == "user"), "")
    m = c["messages"][i]
    m["feedback"] = {"rating": b.get("rating"), "correction": b.get("correction")}
    store.save(c)
    await asyncio.to_thread(learn.record, c["id"], i, q, agent.strip_think(m["content"]), b.get("rating"), b.get("correction"),
                            (m.get("skill") or {}).get("id"), auth_web.owner_id())
    return learn.stats(store.count())


@app.get("/api/learn/export")
def learn_export(kind: str = "dpo"):
    return PlainTextResponse(learn.export(kind), headers={"Content-Disposition": f'attachment; filename="seydam-{kind}.jsonl"'})


# ── Documents ─────────────────────────────────────────────────────────────────
@app.get("/api/docs")
def docs_status():
    st = config.load()
    return {**docs.counts(), "folders": st["docs"]["folders"], "vaults": docs.obsidian_vaults(), "embedder": embedder.installed()}


@app.put("/api/docs/folders")
async def docs_folders(req: Request):
    folders = [f.strip() for f in (await req.json()).get("folders", []) if f.strip()]
    bad = [f for f in folders if not Path(f).is_dir()]
    if bad:
        raise HTTPException(400, "Dossier introuvable : " + ", ".join(bad))
    st = config.load()
    st["docs"]["folders"] = folders
    config.save(st)
    from . import knowledge
    threading.Thread(target=docs.reindex, args=(knowledge.index_folders(folders),), daemon=True).start()
    return {"ok": True}


@app.post("/api/docs/reindex")
def docs_reindex():
    from . import knowledge
    threading.Thread(target=docs.reindex, args=(knowledge.index_folders(config.load()["docs"]["folders"]),), daemon=True).start()
    return {"ok": True}


@app.post("/api/docs/upload")
async def docs_upload(file: UploadFile):
    data = await file.read()
    r = await asyncio.to_thread(docs.add_upload, file.filename or "document", data)
    if not r["ok"]:
        raise HTTPException(415, r["error"])
    return r


@app.post("/api/embedder/install")
def embedder_install():
    return job("embedder", "Modèle d'embeddings (330 Mo)", lambda progress, j: embedder.install_embedder(progress))


# ── Ce que Seydam sait ────────────────────────────────────────────────────────
@app.get("/api/conscience")
def conscience_etat():
    from . import conscience
    conscience.oublier()
    c = [{k: x[k] for k in ("id", "etat")} for x in conscience.capacites()]
    # la description de la machine : à qui l'administre ou s'en sert directement
    return {"capacites": c, "autour": conscience.autour() if auth_web.can("atelier.use") or auth_web.can("reglages.admin") else None, "entourage": conscience.entourage()}


# ── Mémoire ───────────────────────────────────────────────────────────────────
@app.get("/api/memory")
def memory_list():
    return memory.all_items(owner=auth_web.owner_id())


@app.post("/api/memory")
async def memory_add(req: Request):
    t = ((await req.json()).get("text") or "").strip()
    if not t:
        raise HTTPException(400)
    return await asyncio.to_thread(memory.add, t, "manuel", auth_web.owner_id())


@app.delete("/api/memory")
def memory_clear():
    return {"ok": True, "effaces": memory.clear(auth_web.owner_id())}


@app.delete("/api/memory/{mid}")
def memory_delete(mid: str):
    memory.delete(mid, owner=auth_web.owner_id())
    return {"ok": True}


# ── Voix ──────────────────────────────────────────────────────────────────────
@app.post("/api/voice/install")
def voice_install():
    return job("voice", "Dictée locale (whisper.cpp)", lambda progress, j: voice.install(progress))


@app.post("/api/voice/transcribe")
async def voice_transcribe(req: Request):
    wav = await req.body()
    lang = req.query_params.get("lang")
    lang = lang if lang in ("fr", "en", "es", "de", "it", "pt", "ar", "bm", "auto") else None
    try:
        return {"text": await asyncio.to_thread(voice.transcribe, wav, lang)}
    except (RuntimeError, httpx.HTTPError) as e:
        raise HTTPException(503, str(e)) from e


# ── Tâches programmées ────────────────────────────────────────────────────────
ACTIVE = {"n": 0, "last": 0.0}  # réponses en cours pour l'utilisateur, et fin de la dernière


def _sched_busy() -> bool:
    return ACTIVE["n"] > 0 or RT.info["status"] == "loading"


def _sched_apply(msg: dict, ev: dict) -> None:
    t = ev["type"]
    if t == "delta":
        msg["content"] += ev["text"]
    elif t == "replace":
        msg["content"] = ev["text"]
    elif t == "round" and msg["content"] and not msg["content"].endswith("\n\n"):
        msg["content"] += "\n\n"
    elif t == "sources":
        msg["sources"] = ev["sources"]
    elif t == "tool_end":
        msg["tools"].append({k: ev.get(k) for k in ("name", "summary", "code", "language", "stdout", "stderr", "command", "exitCode", "refused", "cours", "exercice", "notes", "vue")})
        if ev.get("change"):
            msg["changes"].append(ev["change"])
        msg["charts"] += ev.get("charts") or []
        msg["outputs"] += ev.get("outputs") or []
    elif t == "done":
        tm = ev.get("timings") or {}
        msg["stats"] = {"tps": round(tm.get("predicted_per_second") or 0, 1), "tokens": tm.get("predicted_n"), "pps": round(tm.get("prompt_per_second") or 0)}
        if ev.get("verif"):
            msg["verif"], msg["sources"] = ev["verif"], ev.get("sources") or msg["sources"]


async def _run_scheduled(task: dict) -> dict:
    """Exécute une tâche comme une conversation « [Tâche] nom — date », sans personne pour approuver."""
    st = config.load()
    if RT.info["status"] != "ready":
        return {"status": scheduler.STATUS_FAIL, "error": "le modèle n'est pas prêt : " + (RT.info["error"] or RT.info["status"])}
    if task.get("mode") == "atelier" and not fonctions.active("atelier"):
        return {"status": scheduler.STATUS_FAIL, "error": fonctions.ARRET}
    if task.get("owner") or auth.load()["users"]:   # les droits du compte au moment où la tâche s'exécute, pas à sa création
        qui = auth.get_user(task.get("owner") or auth.legacy_owner())
        if not qui or qui.get("disabled"):
            return {"status": scheduler.STATUS_FAIL, "error": "Le compte qui a programmé cette tâche n'existe plus ou est désactivé."}
        if task.get("mode") == "atelier" and (not auth.can(qui, "atelier.use") or _dossier_refuse(task.get("workspace"), task.get("policy"), qui)):
            return {"status": scheduler.STATUS_FAIL, "error": "Le compte qui a programmé cette tâche n'a plus accès à ce dossier."}
    cur = (RT.info["model"] or {}).get("id")
    want = cur
    if task.get("model") and task["model"] != "auto" and any(m["id"] == task["model"] for m in providers.all_models(st)):
        want = task["model"]
    elif st.get("autoModel", True):
        want = router.choose(task["prompt"], False, providers.auto_models(st, cur), cur, **_route_kw(st))[0] or cur
    note = None
    if want != cur and voice_web.session_open():  # conversation vocale en cours : aucun rechargement
        want, note = cur, "modèle actuel conservé (conversation vocale en cours)"
    if want != cur:
        heavy = not providers.is_remote(want) and ((st["plans"].get(want) or {}).get("loadS") or 99) > router.quick_load_s(_route_kw(st)["load_s"])
        if heavy and time.time() - ACTIVE["last"] < 600:  # l'utilisateur est actif : pas de long changement de modèle
            want, note = cur, "modèle actuel conservé (utilisateur actif)"
        elif not await asyncio.to_thread(_charger, want, False):  # le modèle par défaut de l'instance ne change pas
            return {"status": scheduler.STATUS_FAIL, "error": "changement de modèle impossible : " + (RT.info["error"] or "?")}
    # pilotage : quota du propriétaire ; gouvernance : étiquette de la tâche (ou défaut de son équipe, ou du dossier)
    try:
        pilotage.exiger(task.get("owner"))
    except pilotage.QuotaDepasse as e:
        return {"status": scheduler.STATUS_FAIL, "error": str(e)}
    glabel = gouvernance.plus_stricte(task.get("label") if task.get("label") in gouvernance.LABELS else None,
                                      gouvernance.defaut_utilisateur(task.get("owner")),
                                      gouvernance.etiquette_espace(task.get("workspace")) if task.get("mode") == "atelier" else None)
    if not gouvernance.modele_permis(st, glabel, want):
        alt = gouvernance.alternative(st, glabel, want, None, RT.loaded_local())
        if not alt:
            srv = providers.server(st, providers.split(want)[0]) if providers.is_remote(want) else None
            return {"status": scheduler.STATUS_FAIL, "error": gouvernance.message_refus(glabel, gouvernance.destination_modele(st, want),
                                                                                         (srv or {}).get("name") or want)}
        if alt != RT.loaded_local() and not providers.is_remote(alt) and not await asyncio.to_thread(_charger, alt, False):
            return {"status": scheduler.STATUS_FAIL, "error": "changement de modèle impossible : " + (RT.info["error"] or "?")}
        want, note = alt, f"règle de gouvernance : données « {glabel} »"
    c = store.new(f"[Tâche] {task['name']} — {time.strftime('%d/%m/%Y %H:%M')}")
    c["label"] = glabel
    c["task"], c["owner"] = task["id"], task.get("owner")
    if task.get("mode") == "atelier" and task.get("workspace"):
        c["workspace"] = {"path": task["workspace"], "policy": task.get("policy", "readonly")}
    c["messages"].append({"role": "user", "content": task["prompt"], "attachments": [], "ts": time.time()})
    store.save(c)
    st2 = {**st, "kits": {**st["kits"], "web": bool(task.get("web")) and st["kits"].get("web", False)}}
    settings = {"thinking": True, "unattended": True, "workspace": c.get("workspace") or {"path": None}}
    msg = {"role": "assistant", "content": "", "reasoning": "", "kits": [], "sources": [], "charts": [], "tools": [], "outputs": [], "changes": [], "ts": time.time()}
    err = None
    rt = RT.ctx_for(want) or RT.ctx()
    gouvernance.attacher(rt, glabel, task.get("owner"), "tache", c["id"])
    try:
        with contextlib.nullcontext() if rt.get("remote") else taches.TACHES.moteur.compter():
            async for ev in _agent_events(c, st2, rt, settings):
                if ev["type"] == "error":
                    err = ev["error"]
                _sched_apply(msg, ev)
    except (httpx.HTTPError, OSError, providers.ProviderError) as e:
        err = f"moteur injoignable : {providers.redact(e)}"
    finally:
        if msg["content"] or msg["tools"] or err:
            if err:
                msg["content"] += f"\n\n**Erreur :** {err}"
            c["messages"].append(msg); store.save(c)
    text = agent.strip_think(msg["content"]).strip()
    ok = bool(text) and not err
    return {"status": scheduler.STATUS_OK if ok else scheduler.STATUS_FAIL, "convId": c["id"], "excerpt": (note + " — " if note else "") + text[:400],
            "error": err or (None if text else "réponse vide"), "model": want}


def _sched_err(e: Exception):
    raise HTTPException(400, str(e))


def _tache_a_moi(owner: str | None) -> bool:
    """Chacun ses tâches ; celles d'avant les comptes (sans propriétaire) vont à qui administre l'instance."""
    u = auth_web.current()
    return bool(u.get("implicit")) or (owner == u["id"] if owner else auth.can(u, "reglages.admin"))


def _tache(tid: str) -> dict:
    t = scheduler.get(tid)
    if not t or not _tache_a_moi(t.get("owner")):
        raise HTTPException(404, "tâche introuvable")
    return t


def _tache_permise(b: dict, avant: dict | None = None) -> dict:
    """Une tâche de l'Atelier agit sur la machine hôte sans personne devant l'écran : même droit que l'Atelier, et le dossier d'une
    autre personne suit ses partages."""
    d = {**(avant or {}), **{k: v for k, v in (b if isinstance(b, dict) else {}).items() if v is not None}}
    if d.get("mode") == "atelier":
        auth_web.require("atelier.use")
        if pourquoi := _dossier_refuse(d.get("workspace"), d.get("policy"), auth_web.current()):
            raise HTTPException(403, pourquoi)
    return b


def _dossier_refuse(dossier, policy, u: dict) -> str | None:
    try:
        root = str(workspace.validate_root(str(dossier or "")))
    except workspace.WorkspaceError:
        return None   # dit par la validation de la tâche
    if not auth.project_entry(root):
        return None
    droit = auth.project_access(root, u)
    if not droit:
        return "Ce projet n'est pas partagé avec toi."
    return "Lecture seule : ce projet est partagé avec toi en lecture, ou ton compte n'a pas accès à la machine hôte." if droit == "read" and policy in ("edits", "all") else None


@app.get("/api/schedule")
def schedule_list():
    return {"tasks": [scheduler.public(t) for t in scheduler.load_all() if _tache_a_moi(t.get("owner"))], "state": scheduler.SCHED.state(), "now": time.time()}


@app.post("/api/schedule/preview")
async def schedule_preview(req: Request):
    try:
        s = scheduler.normalize((await req.json()).get("schedule"))
        return {"schedule": s, "description": scheduler.describe(s), "next": scheduler.upcoming(s, 5)}
    except scheduler.ScheduleError as e:
        _sched_err(e)


@app.get("/api/schedule/feed")
def schedule_feed(after: int = 0):
    return {"seq": scheduler.SCHED.seq, "items": [x for x in scheduler.SCHED.feed if x["seq"] > after and _tache_a_moi(x.get("owner"))], "state": scheduler.SCHED.state()}


@app.post("/api/schedule")
async def schedule_create(req: Request):
    try:
        t = await asyncio.to_thread(scheduler.create, _tache_permise(await req.json()), auth_web.owner_id())
    except scheduler.ScheduleError as e:
        _sched_err(e)
    scheduler.SCHED.poke()
    return scheduler.public(t)


@app.put("/api/schedule/{tid}")
async def schedule_update(tid: str, req: Request):
    avant = _tache(tid)
    try:
        t = await asyncio.to_thread(scheduler.update, tid, _tache_permise(await req.json(), avant))
    except scheduler.ScheduleError as e:
        _sched_err(e)
    if t is None:
        raise HTTPException(404, "tâche introuvable")
    scheduler.SCHED.poke()
    return scheduler.public(t)


@app.delete("/api/schedule/{tid}")
def schedule_delete(tid: str):
    _tache(tid)
    if not scheduler.delete(tid):
        raise HTTPException(404, "tâche introuvable")
    return {"ok": True}


@app.post("/api/schedule/{tid}/run")
async def schedule_run(tid: str):
    _tache_permise({}, _tache(tid))
    if scheduler.SCHED.queue is None:
        raise HTTPException(503, "planificateur arrêté")
    queued = await scheduler.SCHED.enqueue(tid, "manuelle")
    return {"queued": queued, "state": scheduler.SCHED.state()}


@app.get("/api/schedule/{tid}/history")
def schedule_history(tid: str):
    t = _tache(tid)
    return {"history": t.get("history") or []}


async def _sched_start():
    from . import modelwatch
    scheduler.SCHED.add_system("model-watch", "Veille des modèles", lambda now: modelwatch.due(now), hub_web.watch_job)
    scheduler.SCHED.add_system("progres-veille", "Veille de sécurité", progres.veille_due, progres.lancer_veille)
    # rétention (gouvernance) : purge quotidienne, seulement si un administrateur a réglé une durée ; jamais une
    # conversation dont une réponse est en cours
    scheduler.SCHED.add_system("retention", "Rétention des données", gouvernance.purge_due,
                               lambda: gouvernance.purger(busy=lambda cid: bool(taches.TACHES.of_conv(cid))))
    # conseiller de modèles : le matériel a-t-il changé depuis la dernière fois ? (en arrière-plan, sans rien installer)
    from . import conseiller
    threading.Thread(target=lambda: conseiller.detecter(config.load()), daemon=True).start()
    await scheduler.SCHED.start(_run_scheduled, _sched_busy)


async def _sched_stop():
    await scheduler.SCHED.stop()


async def _taches_start():
    n = await asyncio.to_thread(_recover_interrupted)
    if n:
        warn(f"{n} réponse(s) interrompue(s) par l'arrêt précédent de Seydam : gardées et marquées interrompues.")
    for cid, note in (await asyncio.to_thread(reprise.prendre)).items():
        try:
            if await asyncio.create_task(_reprendre(cid, note)):   # tâche à part : le compte posé ne déborde pas sur la suite
                info("Réponse interrompue par l'arrêt : reprise.")
        except (HTTPException, taches.Refus) as e:   # quota atteint, accès retiré… : « Continuer » reste proposé
            warn(f"Réponse non reprise : {getattr(e, 'detail', e)}")


async def _taches_stop():
    await taches.TACHES.fermer()  # réponses en cours : enregistrées et marquées interrompues


app.router.on_startup.append(_taches_start)
app.router.on_startup.append(_sched_start)
app.router.on_shutdown.append(_taches_stop)
app.router.on_shutdown.append(_sched_stop)


# ── API compatible OpenAI (relais vers llama-server ou vers le fournisseur du modèle demandé) ─────────────
@app.api_route("/v1/{path:path}", methods=["GET", "POST"])
async def openai_proxy(path: str, req: Request):
    st = config.load()
    port = st["server"]["enginePort"]
    raw = await req.body()
    if req.method == "GET" and path.strip("/") == "models":  # modèle local chargé + modèles distants utilisables
        data = []
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                data = (await c.get(f"http://127.0.0.1:{port}/v1/models")).json().get("data") or []
        except (httpx.HTTPError, ValueError, AttributeError):
            pass
        data += [{"id": e["id"], "object": "model", "owned_by": e["providerName"], "created": 0} for e in providers.entries(st)]
        return {"object": "list", "data": data}
    url, headers, content = f"http://127.0.0.1:{port}/v1/{path}", {}, raw
    target, mid, t0 = None, None, time.time()
    if req.method == "POST":
        uid = auth_web.owner_id()
        try:  # pilotage : quota du compte (clé d'API comprise)
            pilotage.exiger(uid)
        except pilotage.QuotaDepasse as e:
            return JSONResponse({"error": {"message": str(e), "type": "quota_exceeded"}}, 429)
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = None
        mid = body.get("model") if isinstance(body, dict) else None
        if providers.is_remote(mid):  # « model »: "@serveur/modèle" → relayé au serveur distant, avec sa clé
            srv, m = providers.lookup(st, mid)
            if not srv:
                return JSONResponse({"error": {"message": "modèle inconnu ou fournisseur désactivé", "type": "invalid_request_error"}}, 404)
            # gouvernance : étiquette de l'appel (en-tête X-Seydam-Etiquette, sinon défaut de l'équipe du compte)
            lab = (req.headers.get("x-seydam-etiquette") or "").strip().lower() or None
            if lab and (lab not in gouvernance.LABELS or not gouvernance.peut_poser(auth_web.current(), lab)):
                return JSONResponse({"error": {"message": "Étiquette inconnue ou plus basse que celle imposée à ton équipe.",
                                               "type": "governance"}}, 403)
            target = gouvernance.attacher({"remote": srv["id"], "upstream": m["id"], "id": mid}, gouvernance.plus_stricte(lab, gouvernance.defaut_utilisateur(uid)),
                                          uid, "relais")
            try:
                url, headers, body = providers.request(target, body, path, state=st)
            except gouvernance.Refus as e:
                return JSONResponse({"error": {"message": str(e), "type": "governance"}}, 403)
            content = json.dumps(body).encode()
        else:
            target = {"port": port, "id": mid, "gouv": {"uid": uid, "source": "relais"}}
    client = httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10), **providers.reseau(target))
    up = client.build_request(req.method, url, content=content,
                              headers={"Content-Type": req.headers.get("content-type", "application/json"), **headers})
    try:
        r = await client.send(up, stream=True)
    except httpx.HTTPError:
        await client.aclose()
        return JSONResponse({"error": "moteur indisponible"}, 503)

    ctype = r.headers.get("content-type") or ""
    if target is None or r.status_code >= 400 or not path.strip("/").endswith("completions"):
        async def body():
            try:
                async for chunk in r.aiter_raw():
                    yield chunk
            finally:
                await r.aclose(); await client.aclose()
        return StreamingResponse(body(), status_code=r.status_code, media_type=ctype or None)
    relai = _Relai(target, st, t0)
    if "text/event-stream" not in ctype:  # réponse complète : ré-injection et consommation
        try:
            data = await r.aread()
        finally:
            await r.aclose(); await client.aclose()
        return Response(relai.complet(data), status_code=r.status_code, media_type=ctype or None)

    async def flux():
        try:
            async for chunk in r.aiter_bytes():
                out = relai.morceau(chunk)
                if out:
                    yield out
            out = relai.fin()
            if out:
                yield out
        finally:
            await r.aclose(); await client.aclose()
            await asyncio.to_thread(relai.noter)
    return StreamingResponse(flux(), status_code=r.status_code, media_type=ctype)


class _Relai:
    """Réponse du relais /v1 : jetons de masquage remplacés par les valeurs d'origine (même coupés entre deux événements
    du flux), jetons consommés notés (pilotage) et complétés dans le journal des envois. Les événements SSE sont relus un
    par un ; ceux qui ne se lisent pas en JSON passent tels quels."""

    def __init__(self, target: dict, st: dict, t0: float):
        import codecs
        self.target, self.st, self.t0 = target, st, t0
        self.table = gouvernance.table(target)
        self.dec = codecs.getincrementaldecoder("utf-8")()
        self.buf, self.rein, self.usage, self.timings, self.n, self.first = "", {}, None, None, 0, None

    def _r(self, key, json_echappe=False):
        if key not in self.rein:
            self.rein[key] = masquage.Reinjecteur(self.table, json_echappe)
        return self.rein[key]

    def _choix(self, j: dict) -> None:
        if j.get("usage"):
            self.usage = j["usage"]
        if j.get("timings"):
            self.timings = j["timings"]
        for ch in j.get("choices") or []:
            i = ch.get("index", 0)
            for part in ("delta", "message"):
                d = ch.get(part)
                if not isinstance(d, dict):
                    continue
                for f in ("content", "reasoning_content", "reasoning"):
                    if isinstance(d.get(f), str) and d[f]:
                        self.n += 1
                        self.first = self.first or time.time()
                        d[f] = self._r((i, f))(d[f]) if part == "delta" else masquage.reinjecter(d[f], self.table)
                for tc in d.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    if isinstance(fn.get("arguments"), str):
                        k = (i, "tool", tc["index"] if tc.get("index") is not None else tc.get("id") or 0)
                        fn["arguments"] = self._r(k, True)(fn["arguments"]) if part == "delta" else masquage.reinjecter(fn["arguments"], self.table, True)
            if isinstance(ch.get("text"), str):  # /v1/completions
                ch["text"] = self._r((i, "text"))(ch["text"])

    def _evt(self, line: str) -> str:
        if not line.startswith("data:"):
            return line
        data = line[5:].strip()
        if not data or data == "[DONE]":
            return (self._reste() + line) if data == "[DONE]" else line
        try:
            j = json.loads(data)
        except ValueError:
            return line
        self._choix(j)
        if not (self.table and len(self.table)):  # rien de masqué : l'événement passe tel quel (seule la consommation est lue)
            return line
        return "data: " + json.dumps(j, ensure_ascii=False)

    def _reste(self) -> str:
        """Fins de jetons retenues : un dernier événement avant [DONE]."""
        out = []
        for k, rj in self.rein.items():
            t = rj.fin()
            if t and k[1] != "tool":
                out.append("data: " + json.dumps({"object": "chat.completion.chunk", "choices": [{"index": k[0], "delta": {k[1]: t}}]},
                                                 ensure_ascii=False) + "\n\n")
        return "".join(out)

    def morceau(self, chunk: bytes) -> bytes:
        self.buf += self.dec.decode(chunk)
        if "\n" not in self.buf:
            return b""
        lines, self.buf = self.buf.rsplit("\n", 1)
        return ("\n".join(self._evt(x.rstrip("\r")) for x in lines.split("\n")) + "\n").encode()

    def fin(self) -> bytes:
        tail = self.buf + self.dec.decode(b"", final=True)
        self.buf = ""
        out = self._evt(tail) if tail else ""
        return (out + self._reste()).encode()

    def complet(self, data: bytes) -> bytes:
        try:
            j = json.loads(data)
        except ValueError:
            return data
        if isinstance(j, dict):
            self._choix(j)
        self.noter()
        return json.dumps(j, ensure_ascii=False).encode() if self.table and len(self.table) else data

    def noter(self) -> None:
        """Consommation de l'appel (jamais le contenu)."""
        try:
            if self.target.get("remote"):
                gouvernance.completer(self.target, self.usage)
            u, tm = self.usage or {}, self.timings or {}
            ti = int(u.get("prompt_tokens") or tm.get("prompt_n") or 0)
            to = int(u.get("completion_tokens") or tm.get("predicted_n") or self.n)
            if not (ti or to):
                return
            g = self.target.get("gouv") or {}
            mid = self.target.get("id")
            remote = self.target.get("remote")
            ms = (time.time() - self.t0) * 1000
            pilotage.enregistrer(g.get("uid"), mid or "local", remote or "local",
                                 gouvernance.destination_modele(self.st, mid) if remote else "local", ti, to, ms,
                                 (self.first - self.t0) * 1000 if self.first else None, "relais", tm.get("predicted_ms") or ms)
        except Exception:  # noqa: BLE001 - jamais bloquant
            pass


def _startup_launch(mid: str | None) -> None:
    """Modèle du démarrage ; si c'est un modèle distant injoignable, repli sur un autre modèle disponible."""
    if not RT.launch(mid) and providers.is_remote(mid):
        to, name = _fallback_sync(mid, instance=True)
        if to:
            warn(f"Repli au démarrage : {name}")


def listen_plan(st: dict, host: str | None = None, proxy: bool | None = None) -> dict:
    """Où et comment écouter. Par défaut : 127.0.0.1 seulement (cet ordinateur). Exposé au réseau (autre adresse, ou derrière
    un proxy inverse qui termine le HTTPS) : comptes obligatoires, et refus de démarrer sans compte administrateur."""
    host = host or st["server"].get("host") or "127.0.0.1"
    proxy = bool(st["server"].get("proxy")) if proxy is None else bool(proxy)
    exposed = proxy or not auth.is_loopback(host)
    if exposed and auth.needs_setup():
        raise RuntimeError("Accès réseau refusé : crée d'abord le compte administrateur (en local, Réglages → Compte, ou seydam compte --admin <nom>).")
    return {"host": host, "proxy": proxy, "exposed": exposed, "tls": exposed and not proxy}


class _Serveur(uvicorn.Server):
    async def startup(self, sockets=None) -> None:
        await self._demarrer(sockets)
        if self.started:
            tunnel.brancher(asyncio.get_running_loop())

    async def _demarrer(self, sockets) -> None:
        if not self.config.is_ssl:
            return await super().startup(sockets)
        nomlocal.brancher(self.config.ssl)
        # HTTPS : la même adresse sans « https:// » est renvoyée vers la bonne (voir ecoute.py)
        boucle, d_origine = asyncio.get_running_loop(), asyncio.get_running_loop().create_server

        async def creer(fabrique, host=None, port=None, *, ssl=None, backlog=2048, **k):
            return ecoute.serveur_mixte(fabrique, ssl, ecoute.prise_exclusive(host, port, backlog))
        boucle.create_server = creer
        try:
            await super().startup(sockets)
        finally:
            boucle.create_server = d_origine

    async def shutdown(self, sockets=None) -> None:
        direct.fermer_tout()  # les pages ouvertes ne retiennent pas l'arrêt
        await asyncio.to_thread(tunnel.arreter)
        await super().shutdown(sockets)


def _ecouter(**reglages) -> None:
    """Sert l'application jusqu'à l'arrêt demandé (Ctrl+C)."""
    srv = _Serveur(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=3, **reglages))
    maj.brancher(srv)
    try:
        srv.run()
    except KeyboardInterrupt:
        pass
    if not srv.started:  # port déjà pris, certificat illisible… : la raison est déjà affichée
        sys.exit(3)


def serve(port: int | None = None, open_browser: bool = True, host: str | None = None, proxy: bool | None = None) -> None:
    st = config.load()
    plan = listen_plan(st, host, proxy)  # avant tout : jamais exposé au réseau sans compte administrateur
    if not (st.get("engine") and st["models"]) and not providers.entries(st):
        raise RuntimeError("Rien d'installé. Lance d'abord : seydam setup (ou ajoute un serveur de modèles : seydam fournisseurs --help)")
    port = port or st["server"]["port"]
    host = plan["host"]
    deja = ecoute.occupant(port)
    if deja and deja.startswith("seydam"):
        adresse = f"{deja.split()[1]}://localhost:{port}"
        print(f"\n  {bold('Seydam AI')} tourne déjà → {cyan(adresse)}\n")
        if open_browser:
            import webbrowser
            webbrowser.open(adresse)
        return
    if deja:
        raise RuntimeError(f"Le port {port} est déjà utilisé par un autre programme. Ferme-le, ou lance : seydam serve --port {port + 1}")
    auth.LISTEN.update(host=host, proxy=plan["proxy"])
    navigateur.PORTS_SEYDAM.add(port)
    ssl, extra = {}, {}
    if plan["tls"]:  # ouvert au réseau : comptes obligatoires et HTTPS uniquement
        cert, key = auth_web.ensure_cert()
        ssl = {"ssl_certfile": cert, "ssl_keyfile": key}
        print(f"\n  {bold('Seydam AI')} (réseau, HTTPS) → " + ", ".join(cyan(f"https://{a}:{port}") for a in ["localhost", *auth_web.local_addresses()]))
        if auth_web.cert_is_self_signed():
            warn("Certificat auto-signé : chaque navigateur demandera de l'accepter. En entreprise, dépose un vrai certificat "
                 f"({P.home / 'tls' / 'cert.pem'} et key.pem) ou place Seydam derrière un proxy inverse HTTPS (seydam serve --proxy). "
                 "Voir docs/fournisseurs-et-serveur.md.")
        print("  Connexion obligatoire.\n")
    elif plan["proxy"]:
        # proxy inverse (nginx, Caddy, Traefik…) qui termine le HTTPS : adresse du client et schéma lus dans X-Forwarded-*
        extra = {"proxy_headers": True, "forwarded_allow_ips": st["server"].get("trustedProxies") or "127.0.0.1"}
        print(f"\n  {bold('Seydam AI')} (derrière un proxy inverse) → {cyan(f'http://{host}:{port}')}   connexion obligatoire")
        if not auth.is_loopback(host):
            warn("Le trafic entre le proxy et Seydam n'est pas chiffré : réserve ce lien à un réseau privé, ou garde --host 127.0.0.1.")
        print("  Le proxy doit servir Seydam en HTTPS et transmettre X-Forwarded-For et X-Forwarded-Proto.\n")
    else:
        print(f"\n  {bold('Seydam AI')} → {cyan(f'http://127.0.0.1:{port}')}   (API OpenAI : http://127.0.0.1:{port}/v1)\n")
    from . import autopick
    try:  # règles du choix automatique mises à jour entre deux versions : on le recalcule (les choix manuels restent)
        providers.restaurer(st)
        autopick.apply(st)
        config.save(st)
    except Exception:  # noqa: BLE001
        pass
    threading.Thread(target=_startup_launch, args=(autopick.startup_model(st),), daemon=True).start()
    from . import mcp
    threading.Thread(target=mcp.MANAGER.prechauffer, daemon=True).start()  # outils connectés prêts avant le premier message
    from . import knowledge as _savoirs
    threading.Thread(target=_savoirs.indexer_manquants, daemon=True).start()  # recherche plein texte des encyclopédies
    voice_web.warm_import()  # voix neuronales prêtes avant la première conversation vocale
    machines.veiller()  # machines reliées : seulement s'il y en a
    sentinelle_web.demarrer()  # relectures régulières, seulement si la surveillance a été activée
    if st["docs"]["folders"] or P.library.exists():
        from . import knowledge
        threading.Thread(target=docs.reindex, args=(knowledge.index_folders(st["docs"]["folders"]),), daemon=True).start()
    if open_browser:
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{port}" if not ssl else f"https://localhost:{port}")).start()
    try:
        _ecouter(host=host, port=port, **ssl, **extra)
    finally:
        RT.shutdown(); embedder.stop(); voice.stop(); studio.stop_all(); navigateur.fermer_tout(); android.arreter(); editeur.arreter(); images.arreter(); video.arreter_tout()
        from .kits import onnx_proc, voix_gpu; voix_gpu.arreter(); onnx_proc.arreter()
        from . import terminal; terminal.close_all()
        from . import mcp; mcp.MANAGER.close_all(); connecteurs.fermer()
