"""seydam — ligne de commande de Seydam AI."""
from __future__ import annotations

import os
import sys

if __name__ == "__main__" and sys.argv[1:2] in ([], ["serve"]) and "SEYDAM_RELAIS" not in os.environ:
    # avant tout autre import : ce processus reste ouvert pendant une mise à jour, il ne doit retenir aucun fichier (voir relais.py)
    from .relais import tenir
    sys.exit(tenir(sys.argv[1:]))

import argparse
import json

from . import config
from .catalog import CATALOG, by_id
from .optimizer import GOALS, make_plan
from .util import bold, cyan, dim, fmt_bytes, green, info, red, step, warn

HELP = """
Seydam AI — assistant local, LLM open source optimisés pour ta machine

  seydam setup              détecte le matériel, installe le moteur et le meilleur modèle, l'optimise
  seydam serve              lance l'interface (http://127.0.0.1:8090) et l'API compatible OpenAI (/v1)
  seydam detect             matériel détecté
  seydam plan               plan optimal, sans rien installer
  seydam models             catalogue, avec ce qui tient sur cette machine
  seydam pull <id>          télécharge un modèle du catalogue
  seydam import <f.gguf>    ajoute un modèle GGUF local (--mmproj pour la vision)
  seydam use <id>|auto      modèle par défaut imposé (auto : choix automatique) ; --role code|… pour un rôle
  seydam tune [id]          refait l'optimisation mesurée (dont la mesure du disque)
  seydam bench [taches]     banc d'essai de fiabilité (--model a,b pour choisir les modèles)
  seydam serve --lan        ouvre l'accès au réseau local (HTTPS et connexion obligatoires)
  seydam serve --host ADR   adresse d'écoute (0.0.0.0 : tout le réseau ; HTTPS et comptes obligatoires)
  seydam serve --proxy      derrière un proxy inverse HTTPS de l'entreprise (comptes obligatoires)
  seydam compte [nom]       liste les comptes, ou crée un lien de réinitialisation pour [nom]
  seydam compte --admin NOM crée le compte administrateur (serveur sans navigateur)
  seydam fournisseurs [URL] serveurs de modèles distants : liste, ou ajoute un serveur compatible OpenAI
                            (--nom, --cle-env VARIABLE, --externe ; --retirer ID ; --externes oui|non ;
                            --choix-auto ID=oui|non : le choix automatique peut-il retenir ses modèles)
  seydam code [dossier]     assistant de code dans le terminal (-p "consigne" : mode non interactif ; --help)
  seydam engine [mode]      moteur utilisé et pourquoi ; mode auto|native|wsl (Windows : WSL seulement en secours)
  seydam migrate [action]   modèles rangés dans WSL : copy (copier sur Windows), move (déplacer) ou keep (garder)
"""


def hardware(state: dict, fresh: bool = True) -> dict:
    from .hardware import detect
    if fresh or not state.get("hardware"):
        step("Détection du matériel")
        state["hardware"] = detect()
        config.save(state)
    return state["hardware"]


def print_hw(hw: dict) -> None:
    f = hw["cpu"]["features"]
    feats = " ".join(k.upper() for k, v in f.items() if v)
    info(f"{bold('Système')}  {hw['os']['name']} ({hw['os']['arch']})")
    info(f"{bold('CPU')}      {hw['cpu']['name']} — {hw['cpu']['physicalCores']} cœurs / {hw['cpu']['logicalCores']} threads"
         + (" (hybride P/E)" if hw["cpu"].get("hybrid") else "") + f" {dim(feats)}")
    info(f"{bold('RAM')}      {fmt_bytes(hw['ram']['total'])}" + (f" @ {hw['ram']['speedMTs']} MT/s" if hw["ram"]["speedMTs"] else "")
         + f" — ~{hw['ram']['bandwidthGBs']} Go/s")
    for g in hw["gpus"]:
        info(f"{bold('GPU')}      {g['name']} — {fmt_bytes(g['vram'])}" + (" (intégré)" if g["integrated"] else "")
             + (f" · CC {g['computeCap']}" if g.get("computeCap") else "") + (f" · CUDA {g['cudaVersion']}" if g.get("cudaVersion") else "")
             + f" · ~{g['bandwidthGBs']} Go/s")
    info(f"{bold('Disque')}   {fmt_bytes(hw['disk']['free'])} libres")


def print_profile(state: dict) -> None:
    """« Ta machine » en langage courant : ce que l'ordinateur sait faire, et en combien de temps."""
    from .profile import build
    p = build(state)
    mark = {"ok": green("●"), "slow": "\033[33m●\033[0m", "no": red("●"), "unknown": dim("●")}
    print(f"\n  {bold('Ta machine')} : palier {bold(p['tierName'])} — {p['tierText']}")
    for w in p["works"]:
        print(f"    {mark.get(w['verdict'], '●')} {w['label']:<42} {w['time']}")
    tools = [t["name"] for t in p["toolchains"] if t["available"]]
    print(dim(f"    Outils de développement installés : {', '.join(tools) or 'aucun'} · détail dans Studio et Réglages → Ta machine"))


def print_plan(p: dict) -> None:
    if p.get("error"):
        warn(p["error"]); return
    print()
    info(f"{bold('Modèle')}   {cyan(p['model']['name'])} · {p['quant']} · {fmt_bytes(p['fileBytes'])}" + (" · vision" if p["model"].get("vision") else ""))
    info(f"{bold('Réglages')} contexte {p['ctx']} · couches GPU {'toutes' if p['ngl'] == 999 else p['ngl']}"
         + (f" · experts sur CPU {p['nCpuMoe']}" if p["nCpuMoe"] else "")
         + f" · threads {p['threads']}/{p['threadsBatch']} · ubatch {p['ubatch']} · KV {p['kvType']} · flash-attn")
    e = p["estimates"]
    info(f"{bold('Estimé')}   ~{e['tps']} tok/s · VRAM {fmt_bytes(e['vram'])} · RAM {fmt_bytes(e['ram'])}")
    for r in p["reasons"]:
        info(dim("· " + r))
    if p.get("alternatives"):
        print(); info(bold("Alternatives"))
        for a in p["alternatives"]:
            info(f"{' ' if a['ok'] else dim('×')} {a['name']:<26} {a['quant']:<7} ctx {a['ctx']:>5}  ~{a['tps']:>5} tok/s  {a['fileGB']} Go  {dim(a['mode'])}")


def engine_hw(state: dict) -> dict:
    """Si le moteur installé est le build CPU (repli), on ignore le GPU."""
    hw = state["hardware"]
    return {**hw, "gpus": []} if (state.get("engine") or {}).get("backend") == "cpu" else hw


def tune_installed(state: dict, entry: dict, no_tune: bool = False, ctx: int | None = None) -> dict:
    from .autotune import autotune
    from .models import as_candidate
    from . import wsl
    if wsl.ensure_engine(state):  # Smart App Control : moteur Linux de WSL
        config.save(state)
    from . import autopick, loadmode
    cand = as_candidate(entry)
    prev = state["plans"].get(entry["id"]) or {}
    plan = make_plan(engine_hw(state), goal=state["goal"], models=[cand], ctx=ctx)
    if plan.get("error"):
        raise RuntimeError(plan["error"])
    plan.pop("alternatives", None)
    for k in ("loadS", "loadModeRefused"):  # dernier chargement mesuré et modes de lecture déjà refusés : gardés
        if prev.get(k):
            plan[k] = prev[k]
    # mode de chargement mesuré sur ce disque (lecture directe, mmap ou lecture simple), avant les essais de l'autotune
    try:
        if loadmode.ensure(plan, state["engine"], entry["path"], entry.get("fileBytes"), force=True):
            info(dim("Lecture du disque : " + plan["loadProbe"]["why"]))
    except Exception as e:  # noqa: BLE001
        warn(f"Mesure du disque impossible ({e}) : réglage par défaut du moteur.")
    if no_tune:
        state["plans"][entry["id"]] = plan
    else:
        step(f"Optimisation mesurée de {entry['name']} (quelques chargements successifs)")
        t = autotune(state["engine"], plan, entry["path"], layers=cand["layers"])
        if not t["measured"]:
            warn(f"Mesure impossible : {t.get('error')}. Plan théorique conservé.")
            state["plans"][entry["id"]] = plan
        else:
            state["plans"][entry["id"]] = {**t["plan"], "measured": t["measured"]}
    ch = autopick.apply(state)  # modèle par défaut et modèle de chaque rôle (les choix manuels restent)
    if ch.get("default"):
        info(dim(f"Modèle par défaut : {ch['default']['name']} — {ch['default']['why']}"))
    config.save(state)
    return state["plans"][entry["id"]]


def setup(state: dict, a) -> None:
    from .engine import resolve_engine, setup_engine
    from .kits.embedder import install_embedder
    from .models import pull_model
    print(bold("\n  Seydam AI — installation optimisée\n"))
    hw = hardware(state)
    print_hw(hw)
    state["goal"] = a.goal
    plan = make_plan(hw, goal=a.goal, model_id=a.model, quant=a.quant, ctx=a.ctx)
    print_plan(plan)
    if plan.get("error"):
        sys.exit(1)
    spec = None if a.engine_dir or state.get("engine") else resolve_engine(hw, plan["backend"])
    eng_bytes = sum(x["size"] for x in spec["assets"]) if spec else 0
    print()
    info("À télécharger : " + (f"llama.cpp {spec['build']} {spec['backend']} ({fmt_bytes(eng_bytes)}) + " if spec else "")
         + f"{plan['model']['name']} {plan['quant']} ({fmt_bytes(plan['fileBytes'])}) + embeddings documents (330 Mo)")
    info(f"Destination   : {config.HOME}")
    if hw["disk"]["free"] and eng_bytes * 2 + plan["fileBytes"] > hw["disk"]["free"]:
        raise RuntimeError("Espace disque insuffisant.")
    if not a.yes and sys.stdin.isatty() and input("\n  Continuer ? [O/n] ").strip().lower().startswith("n"):
        info("Annulé."); return

    if not state.get("engine") or a.engine_dir:
        state["engine"] = setup_engine(hw, plan["backend"], a.engine_dir, mode=state.get("engineMode") or "auto")
        config.save(state)
    info(f"Moteur prêt : {state['engine']['server']}" + (" (WSL)" if state["engine"].get("wsl") else ""))
    if state["engine"].get("fallback"):
        warn(state["engine"]["fallback"]["message"])
    if state["engine"].get("devices"):
        info(dim("Périphériques vus par le moteur : " + " ; ".join(state["engine"]["devices"])))
    target = plan
    if state["engine"]["backend"] == "cpu" and plan["backend"] != "cpu":
        target = make_plan(engine_hw(state), goal=a.goal, quant=a.quant, ctx=a.ctx)
        warn(f"Moteur CPU uniquement : modèle ajusté → {target['model']['name']} {target['quant']}")
    step(f"Téléchargement de {target['model']['name']} {target['quant']}")
    entry = pull_model(state, target["model"]["id"], target["quant"])
    state["active"] = entry["id"]; config.save(state)
    step("Modèle d'embeddings pour les documents")
    install_embedder()
    final = tune_installed(state, entry, a.no_tune, a.ctx)
    print_profile(state)
    print(f"\n  {green('✔ Installation terminée.')} " + (f"Vitesse mesurée : {bold(str(round(final['measured']['tg'], 1)) + ' tok/s')}" if final.get("measured") else ""))
    print(f"  Lance {cyan('seydam serve')} puis ouvre http://127.0.0.1:{state['server']['port']}\n")


def describe_engine(state: dict) -> None:
    from . import platforms
    eng = state.get("engine") or {}
    plat = platforms.current()
    info(f"{bold('Plateforme')} {plat['os']} {plat['arch']} · mode {state.get('engineMode') or 'auto'}")
    if not eng:
        info("Aucun moteur installé : lance seydam setup."); return
    where = "WSL (" + eng["wsl"]["distro"] + ")" if eng.get("wsl") else "système" if eng.get("system") else "natif"
    info(f"{bold('Moteur')}     llama.cpp {eng.get('build')} · {eng.get('backend')}" + (f" CUDA {eng['cuda']}" if eng.get("cuda") else "") + f" · {where}")
    if eng.get("fallback"):
        warn(eng["fallback"]["message"])
    elif eng.get("choice") == "wsl":
        info(dim("WSL choisi par l'utilisateur (seydam engine auto pour revenir au moteur natif)."))


def engine_cmd(state: dict, a) -> None:
    """seydam engine [auto|native|wsl] : affiche le moteur, ou change de mode et installe le moteur correspondant."""
    from . import platforms
    from .engine import MODES, switch_mode
    if not a.arg:
        describe_engine(state); return
    if a.arg not in MODES:
        raise RuntimeError("Mode inconnu : auto, native ou wsl.")
    if a.arg == "wsl" and platforms.os_name() != platforms.WINDOWS:
        raise RuntimeError("Le moteur WSL n'existe que sous Windows.")
    hardware(state)
    changed = switch_mode(state, a.arg)
    config.save(state)
    describe_engine(state)
    if not changed:
        return
    if not state["engine"].get("wsl"):
        migrate_cmd(state, None, a.yes)
    info(dim("Moteur changé : lance seydam tune pour mesurer à nouveau les réglages."))


def migrate_cmd(state: dict, action: str | None, yes: bool = False) -> None:
    from . import migrate
    st = migrate.status(state)
    if not st["models"]:
        info("Aucun modèle rangé dans WSL : rien à migrer."); return
    info(f"{len(st['models'])} modèle(s) rangé(s) dans WSL ({fmt_bytes(sum(c['bytes'] for c in st['models']))}) :")
    for c in st["models"]:
        info(dim(f"· {c['name']} — {fmt_bytes(c['bytes'])}" + ("" if c["reachable"] else " (inaccessible : WSL arrêté ?)")))
    if not action:
        if not st["native"]:
            info(dim("Le moteur actuel est dans WSL : ces modèles y sont déjà au bon endroit.")); return
        if yes or not sys.stdin.isatty():
            info("Le moteur natif sait les lire où ils sont. Pour les copier sur le disque Windows : seydam migrate copy "
                 "(move : déplacer, keep : garder)."); return
        r = input(f"\n  Copier vers {st['dest']} ? [c]opier (garder l'original) / [d]éplacer / [g]arder dans WSL : ").strip().lower()
        action = {"c": "copy", "d": "move", "g": "keep"}.get(r[:1])
        if not action:
            info("Rien n'a été modifié."); return
    if action not in ("copy", "move", "keep"):
        raise RuntimeError("Action inconnue : copy, move ou keep.")
    r = migrate.run(state, action)
    config.save(state)
    if action == "keep":
        info("Les modèles restent dans WSL ; la question ne sera plus posée.")
    else:
        info(green(f"{len(r['copied'])} fichier(s) copié(s) sur le disque Windows") + (f", {len(r['removed'])} original(aux) retiré(s)" if r["removed"] else ""))
    for e in r.get("errors") or []:
        warn(f"{e['id']} : {e['error']}")


def providers_cmd(state: dict, a) -> None:
    """seydam fournisseurs [URL] : liste les serveurs de modèles distants, en ajoute un, en retire un, règle les API externes
    et le choix automatique (--choix-auto ID=oui|non ; avec une URL : --choix-auto oui pour le serveur ajouté)."""
    import getpass
    import os
    from . import providers
    if a.externes:
        if a.externes not in ("oui", "non"):
            raise RuntimeError("--externes oui ou non.")
        providers.set_policy(state, a.externes == "oui"); config.save(state)
        info(f"API externes : {'autorisées' if a.externes == 'oui' else 'refusées'}")
    auto_new = None  # --choix-auto oui|non avec une URL : s'applique au serveur ajouté
    if a.choix_auto:
        pid, sep, val = a.choix_auto.rpartition("=") if "=" in a.choix_auto else ("", "", a.choix_auto)
        if val not in ("oui", "non") or (not sep and not a.arg):
            raise RuntimeError("--choix-auto ID=oui|non (ou --choix-auto oui|non avec l'adresse d'un serveur à ajouter).")
        if sep:
            try:
                providers.update(state, pid, autoPick=val == "oui")
            except providers.ProviderError as e:
                raise RuntimeError(str(e)) from e
            from . import autopick
            autopick.apply(state); config.save(state)
            info(f"Choix automatique pour {pid} : {'activé' if val == 'oui' else 'désactivé (ses modèles restent choisissables à la main)'}")
        else:
            auto_new = val == "oui"
    if a.retirer:
        if not providers.server(state, a.retirer):
            raise RuntimeError("Fournisseur introuvable.")
        providers.remove(state, a.retirer)
        from . import autopick
        autopick.apply(state); config.save(state)
        info(f"Fournisseur retiré : {a.retirer}")
    if a.arg:
        if a.cle_env:
            key = os.environ.get(a.cle_env) or ""
            if not key:
                raise RuntimeError(f"Variable d'environnement vide : {a.cle_env}")
        elif sys.stdin.isatty() and not a.yes:
            key = getpass.getpass("  Clé d'API (laisser vide s'il n'y en a pas) : ").strip()
        else:
            key = ""
        try:
            srv = providers.add(state, a.nom or "", a.arg, "external" if a.externe else "server", key or None)
        except providers.ProviderError as e:
            raise RuntimeError(str(e)) from e
        if auto_new is not None:
            srv["autoPick"] = auto_new
        config.save(state)
        step(f"Test de {srv['name']} ({srv['url']})")
        r = providers.test(srv["id"])
        if not r["ok"]:
            warn(r["error"] + " — fournisseur enregistré quand même ; corrige-le dans Réglages → Fournisseurs de modèles.")
        else:
            info(green(f"{len(r['models'])} modèle(s) : ") + ", ".join(r["models"][:12]))
            if srv["kind"] != "external":
                step("Mesure de vitesse (requête courte)")
                providers.measure_some(srv["id"])
        state.clear(); state.update(config.load())
    p = providers.conf(state)
    if not (a.arg or a.retirer or a.externes or a.choix_auto):
        info(f"{bold('API externes')} {'autorisées' if p['allowExternal'] else 'refusées (seydam fournisseurs --externes oui pour les autoriser)'}")
        if not p["servers"]:
            info("Aucun serveur distant. Exemple : seydam fournisseurs http://serveur-gpu:8000/v1 --nom GPU --cle-env CLE_GPU")
    for s in p["servers"]:
        stt = s.get("status") or {}
        tag = green("ok") if stt.get("state") == "ok" else red("erreur") if stt.get("state") == "error" else dim("non testé")
        info(f"{bold(s['id']):<20} {s['name']} · {'API externe' if s['kind'] == 'external' else 'serveur'} · {s['url']} · {tag}"
             + ("" if providers.usable(state, s) else dim(" (inutilisé)")) + (f" · clé {providers.MASK}" if providers.api_key(s["id"]) else "")
             + (" · choix auto" if providers.auto_ok(s) else dim(" · choix manuel seulement")))
        for m in s.get("models") or []:
            ms = (s.get("measured") or {}).get(m["id"]) or {}
            info(dim(f"    {providers.rid(s['id'], m['id'])}" + ("" if m.get("enabled", True) else " (désactivé)")
                     + (f" · {ms['tps']} tok/s, 1er mot {ms['ttft']} s" if ms.get("tps") else "")))


def main(argv=None) -> None:
    args = sys.argv[1:] if argv is None else list(argv)
    if not args and config.load().get("models"):  # double-clic, ou « seydam » seul : on ouvre Seydam (l'aide : seydam help)
        args = ["serve"]
    if args[:1] == ["code"]:  # Seydam Code : ses propres options (voir seydam/codeterm.py)
        from .codeterm import main as code_main
        sys.exit(code_main(args[1:]))
    ap = argparse.ArgumentParser(prog="seydam", description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", default="help")
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--goal", default="balanced", choices=list(GOALS))
    ap.add_argument("--model"); ap.add_argument("--quant"); ap.add_argument("--ctx", type=int)
    ap.add_argument("--engine-dir"); ap.add_argument("--mmproj")
    ap.add_argument("-y", "--yes", action="store_true"); ap.add_argument("--no-tune", action="store_true")
    ap.add_argument("--port", type=int); ap.add_argument("--json", action="store_true")
    ap.add_argument("--role", choices=["general", "code", "reasoning", "vision"], help="use : impose le modèle d'un rôle")
    ap.add_argument("--lan", action="store_true", help="écoute sur le réseau local (HTTPS)")
    ap.add_argument("--no-browser", action="store_true", help="serve : ne pas ouvrir le navigateur (démarrage automatique)")
    ap.add_argument("--host", help="serve : adresse d'écoute (défaut 127.0.0.1 ; 0.0.0.0 = tout le réseau, HTTPS et comptes obligatoires)")
    ap.add_argument("--proxy", action="store_true", help="serve : derrière un proxy inverse HTTPS (comptes obligatoires)")
    ap.add_argument("--admin", metavar="NOM", help="compte : crée le compte administrateur (mot de passe demandé, ou SEYDAM_ADMIN_PASSWORD)")
    ap.add_argument("--nom", help="fournisseurs : nom affiché du serveur ajouté")
    ap.add_argument("--cle-env", metavar="VARIABLE", help="fournisseurs : lit la clé d'API dans cette variable d'environnement")
    ap.add_argument("--externe", action="store_true", help="fournisseurs : API externe (hors de l'entreprise, HTTPS obligatoire)")
    ap.add_argument("--retirer", metavar="ID", help="fournisseurs : retire ce serveur et sa clé")
    ap.add_argument("--externes", metavar="oui|non", help="fournisseurs : autorise ou refuse les API externes")
    ap.add_argument("--choix-auto", metavar="ID=oui|non", help="fournisseurs : le choix automatique peut-il retenir les modèles de ce serveur (non par défaut)")
    a = ap.parse_args(args)
    state = config.load()
    try:
        if a.cmd == "detect":
            hw = hardware(state)
            print(json.dumps(hw, indent=2, ensure_ascii=False)) if a.json else print_hw(hw)
        elif a.cmd == "plan":
            hw = hardware(state)
            p = make_plan(hw, goal=a.goal, model_id=a.model, quant=a.quant, ctx=a.ctx)
            if a.json:
                print(json.dumps(p, indent=2, ensure_ascii=False))
            else:
                print_hw(hw); print_plan(p)
        elif a.cmd == "models":
            hw = hardware(state, fresh=False)
            for m in CATALOG:
                p = make_plan(hw, goal=a.goal, model_id=m["id"])
                inst = green("installé") if any(x["id"] == m["id"] for x in state["models"]) else ""
                fit = red("ne tient pas") if p.get("error") else f"{p['quant']:<7} ctx {p['ctx']:>5} ~{p['estimates']['tps']:>5} tok/s {dim(p['mode'])}"
                info(f"{m['id']:<18} {m['name']:<26} {fit} {inst}")
        elif a.cmd == "setup":
            setup(state, a)
        elif a.cmd == "serve":
            from .server import serve
            serve(port=a.port, host=a.host or ("0.0.0.0" if a.lan else None), proxy=True if a.proxy else None, open_browser=not a.no_browser)
            from . import maj
            if maj.code_sortie():
                sys.exit(maj.code_sortie())
        elif a.cmd in ("fournisseurs", "providers"):
            providers_cmd(state, a)
        elif a.cmd == "compte":
            # secours en local (accès au disque = propriétaire de la machine) : lister les comptes, réinitialiser un mot de passe
            from . import auth
            if a.admin:  # serveur sans navigateur : premier compte administrateur depuis la console de la machine
                import getpass
                import os
                if not auth.needs_setup():
                    raise RuntimeError("Le compte administrateur existe déjà.")
                pw = os.environ.get("SEYDAM_ADMIN_PASSWORD") or getpass.getpass("  Mot de passe : ")
                if not os.environ.get("SEYDAM_ADMIN_PASSWORD") and getpass.getpass("  Confirme le mot de passe : ") != pw:
                    raise RuntimeError("Les deux mots de passe diffèrent.")
                try:
                    u = auth.create_user(a.admin, pw, "admin", ip="console")
                except auth.AuthError as e:
                    raise RuntimeError(str(e)) from e
                info(green(f"Compte administrateur créé : {u['name']}"))
            elif not a.arg:
                for u in auth.users():
                    info(f"{u['name']:<20} {auth.role_label(u['role']):<15} {'désactivé' if u.get('disabled') else ''}")
                if not auth.users():
                    info("Aucun compte : le premier se crée dans l'interface (Réglages → Compte).")
            else:
                u = auth.by_name(a.arg)
                if not u:
                    raise RuntimeError("Compte inconnu.")
                i = auth.create_invite(u["id"], u["role"], 24, reset_uid=u["id"])
                port = a.port or state["server"]["port"]
                info(f"Lien de réinitialisation (24 h, usage unique) : http://localhost:{port}/login#invite={i['token']}")
        elif a.cmd == "pull":
            from .models import pull_model
            if not by_id(a.arg or ""):
                raise RuntimeError("Modèle inconnu. Voir : seydam models")
            if not state.get("engine"):
                raise RuntimeError("Lance d'abord : seydam setup")
            p = make_plan(engine_hw(state), goal=a.goal, model_id=a.arg, quant=a.quant)
            if p.get("error"):
                raise RuntimeError(p["error"])
            step(f"Téléchargement de {p['model']['name']} {p['quant']} ({fmt_bytes(p['fileBytes'])})")
            e = pull_model(state, a.arg, p["quant"]); config.save(state)
            tune_installed(state, e, a.no_tune)
        elif a.cmd == "import":
            from . import modeles_locaux
            d = modeles_locaux.decrire(a.arg, a.mmproj)
            if d["raison"]:
                raise RuntimeError(f"Ce fichier ne peut pas servir de modèle ({d['raison']}).")
            e = modeles_locaux.ajouter(state, d); config.save(state)
            info(f"Importé : {e['name']} ({e['quant']}, {e['meta']['layers']} couches, {e['meta']['ctxMax']} tokens max)")
            if state.get("engine"):
                tune_installed(state, e, a.no_tune)
        elif a.cmd == "use":
            from . import autopick
            slot = a.role or "default"
            if a.arg != "auto" and not any(m["id"] == a.arg for m in state["models"]):
                raise RuntimeError("Modèle non installé.")
            try:
                ch = autopick.set_manual(state, slot, None if a.arg == "auto" else a.arg)
            except ValueError as e:
                raise RuntimeError(str(e))
            config.save(state)
            c = ch.get("default") if slot == "default" else ch["roles"].get(slot)
            info(f"{'Modèle par défaut' if slot == 'default' else 'Rôle ' + slot} : {(c or {}).get('name', '—')}"
                 + (dim(f" ({c['why']})") if c else ""))
        elif a.cmd == "bench":
            from . import bench
            md = bench.main(models=a.model.split(",") if a.model else None, task_ids=a.arg.split(",") if a.arg else None,
                            url=f"http://127.0.0.1:{a.port}" if a.port else None)
            info(green(f"Rapport : {md}"))
        elif a.cmd == "engine":
            engine_cmd(state, a)
        elif a.cmd == "migrate":
            migrate_cmd(state, a.arg, a.yes)
        elif a.cmd == "tune":
            e = next((m for m in state["models"] if m["id"] == (a.arg or state["active"])), None)
            if not e or not state.get("engine"):
                raise RuntimeError("Rien à optimiser : lance seydam setup.")
            hardware(state)
            tune_installed(state, e, a.no_tune, a.ctx)
        else:
            print(HELP)
    except KeyboardInterrupt:
        print()
    except Exception as e:  # noqa: BLE001
        print(red(f"\n  ✖ {e}"), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
