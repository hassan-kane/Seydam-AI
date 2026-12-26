"""Faux llama-server (API OpenAI en flux) qui sait déclencher des appels d'outils, pour tester l'agent et l'interface."""
import json
import os
import re
import socket
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

args = sys.argv[1:]
port = int(args[args.index("--port") + 1]) if "--port" in args else 8091

# simule une carte graphique trop petite : échec « out of memory » sauf en débordement mémoire partagée
if os.environ.get("MOCK_OOM_UNLESS_UNIFIED") and os.environ.get("GGML_CUDA_ENABLE_UNIFIED_MEMORY") != "1":
    print("ggml_backend_cuda_buffer_type_alloc_buffer: allocating 9000 MiB on device 0: cudaMalloc failed: out of memory", flush=True)
    sys.exit(1)

# simule un disque ou un système de fichiers qui refuse la lecture directe (O_DIRECT)
if os.environ.get("MOCK_REFUSE_DIO") and "--load-mode" in args and args[args.index("--load-mode") + 1] == "dio":
    print("llama_model_load: error loading model: failed to open model file with O_DIRECT: Invalid argument", flush=True)
    sys.exit(1)


def chunk(w, obj):
    w.write(f"data: {json.dumps(obj)}\n\n".encode()); w.flush()


def design_reply(prompt):
    if "Prépare la liste des écrans" in prompt:
        return json.dumps({"nom": "Fournil", "style": "fond #fbf6ea, texte #1b1a2e, accent #f5a623", "navigation": ["Accueil", "Panier"], "ecrans": [
            {"nom": "Accueil", "contenu": "Les pains du jour", "vers": ["Produit", "Panier"]}, {"nom": "Produit", "contenu": "Un pain en détail", "vers": ["Panier", "Inconnu"]},
            {"nom": "Panier", "contenu": "Les pains choisis", "vers": ["Accueil"]}, {"nom": "accueil", "contenu": "doublon"}]})
    if (m := re.search(r"Tu prépares l'écran « (.*?) »", prompt)):
        return json.dumps({"blocs": [{"type": "entete", "titre": f"Écran {m[1]}", "retour": m[1] != "Accueil"}, {"type": "banniere", "titre": "Tout frais", "texte": "Ce matin", "bouton": "Voir"},
            {"type": "liste", "items": [{"titre": "Pain au levain", "texte": "Farine locale", "valeur": "4,20 €"}, {"titre": "Croissant", "valeur": "1,30 €"}]}, "bruit",
            {"type": "bouton", "texte": "Continuer"}]})
    if (m := re.search(r"Tu dessines l'écran « (.*?) »", prompt)):
        nom, suite = m[1], {"Accueil": "Produit", "Produit": "Panier", "Panier": "Accueil"}[m[1]]
        return json.dumps({"message": "ok", "frames": [{"name": "x", "w": 390, "h": 844, "fill": "#fbf6ea", "children": [
            {"type": "text", "name": "Titre", "x": 24, "y": 60, "w": 342, "text": f"Écran {nom}", "fontSize": 32, "fontWeight": 700},
            {"type": "text", "x": 24, "y": 20, "w": 80, "text": "←", "fontSize": 24, "link": "retour"},
            {"type": "rect", "name": "Bouton", "x": 24, "y": 400, "w": 342, "h": 56, "fill": "#f5a623", "radius": 28},
            {"type": "text", "x": 24, "y": 416, "w": 342, "text": "Continuer", "fontSize": 18, "align": "center", "link": suite},
            {"type": "text", "x": 40, "y": 800, "w": 100, "text": "Accueil", "fontSize": 14}, {"type": "text", "x": 240, "y": 800, "w": 100, "text": "Panier", "fontSize": 14}]}]})
    if "ERREUR DE FORMAT" not in prompt and "cassé" in prompt:
        return "Désolé, voici une idée sans aucun JSON."
    if "logo en svg" in prompt.lower():
        return '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800"><rect width="800" height="800" fill="#fbf6ea"/>' \
               '<circle cx="400" cy="340" r="180" fill="#f5a623"/><text x="400" y="640" font-size="72" font-weight="700" text-anchor="middle" fill="#1b1a2e">Fournil</text></svg>'
    m = re.search(r"```json\n(.*?)\n```", prompt, re.S)
    if m and "Consigne de retouche" in prompt:  # retouche : textes en gras (sélection) ou espacement augmenté (toile)
        data = json.loads(m.group(1))
        for n in data.get("nodes", []):
            if n.get("type") == "text":
                n["fontWeight"] = 700
        for f in data.get("frames", []):
            for n in f["children"]:
                n["y"] = round(n["y"] * 1.1, 2)
        return json.dumps({"message": "Retouche faite.", **data})
    title = re.search(r"Crée un design : (.*)", prompt)
    return json.dumps({"message": "Voici une première proposition.", "frames": [{"name": "Accueil", "w": 1440, "h": 1024, "fill": "#fbf6ea", "children": [
        {"type": "rect", "name": "Bandeau", "x": 0, "y": 0, "w": 1440, "h": 560, "fill": "#f5a623"},
        {"type": "text", "name": "Titre", "x": 120, "y": 160, "w": 760, "text": (title[1] if title else "Design")[:60], "fontSize": 64, "fontWeight": 800},
        {"type": "rect", "name": "Bouton principal", "x": 120, "y": 420, "w": 240, "h": 56, "fill": "#1b1a2e", "radius": 28},
        {"type": "text", "x": 120, "y": 436, "w": 240, "text": "Commander", "fontSize": 18, "fill": "#ffffff", "align": "center"},
        {"type": "image", "x": 900, "y": 100, "w": 420, "h": 360, "alt": "Pains", "radius": 24},
        {"type": "icon", "icon": "wheat", "x": 120, "y": 680, "w": 40, "h": 40}]}]})


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"status":"ok"}')

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        msgs = body["messages"]
        last = msgs[-1]
        if not body.get("stream"):
            prompt = last["content"] if isinstance(last["content"], str) else ""
            # juge des tests de compétence : OUI si la réponse évaluée contient un tableau
            content = ("OUI" if "| a | b |" in prompt else "NON") if "Réponds uniquement OUI ou NON" in prompt else "Titre de test"
            if "learn from its user's corrections" in (msgs[0].get("content") or ""):  # progrès : une habitude tirée des corrections
                content = json.dumps({"progres": [{"titre": "Réponses en trois points", "pourquoi": "Tu as demandé trois points à chaque fois.", "competence": None, "description": "Questions sur les contrats et les baux", "consignes": "Réponds toujours en trois points courts.", "cas": [1, 2]}]})
            if "Réponds par un seul mot : A, B ou EGAL" in prompt:  # essai d'un progrès : la réponse avec compétence est la meilleure
                a_b = prompt.split("Réponse A :", 1)[-1].split("Réponse B :", 1)
                content = "A" if "ompétence" in a_b[0] else "B" if "ompétence" in a_b[-1] else "EGAL"
            if prompt.startswith("Tu prépares UN exercice"):   # cours : un exercice de code, puis un choix
                content = json.dumps({"kind": "choice", "title": "Type", "statement": "Quel est le type de `3.0` ?", "choices": ["int", "float"], "answer": "float"} if "À ne pas refaire" in prompt else
                                     {"kind": "code", "title": "Double", "statement": "Écris `double(n)`.", "language": "python", "starter": "def double(n):\n    pass", "solution": "def double(n):\n    return 2 * n",
                                      "tests": "assert double(2) == 4", "hint": "Utilise `return`."})
            elif prompt.startswith("Tu prépares UNE question d'examen"):   # une question différente à chaque demande
                n = globals()["_EXAMEN"] = globals().get("_EXAMEN", 0) + 1
                content = json.dumps({"kind": "choice", "title": f"Question {n}", "statement": f"Que vaut `float({n})` ?", "choices": [f"'{n}'", f"{n}.0"], "answer": f"{n}.0", "solution": "float rend un nombre à virgule."})
            elif prompt.startswith("Prépare le plan d'un cours"):
                content = json.dumps({"subject": "Python", "level": "debutant", "goal": "", "chapters": [{"title": "Bases", "lessons": ["Afficher", "Variables"]}, {"title": "Suite", "lessons": ["Boucles", "Listes"]}]})
            elif "REPONSE: suivi" in prompt:
                content = "REPONSE: 2"
            elif "voice assistant" in (msgs[0].get("content") or ""):  # assistant vocal : « [assistant] {json} » rend ce JSON
                content = prompt.split("[assistant]", 1)[-1].strip() if "[assistant]" in prompt else '{"dire": "Bonjour.", "action": null}'
            if "moteur de design de Seydam" in (msgs[0].get("content") or "") or "Prépare la liste des écrans" in prompt or "Tu prépares l'écran «" in prompt:  # espace Design : toile JSON, SVG, sortie cassée
                content = design_reply(prompt)
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": content}}], "timings": {"predicted_per_second": 40, "prompt_per_second": 900}}).encode())
            return
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        user = next(m for m in reversed(msgs) if m["role"] == "user")
        text = user["content"] if isinstance(user["content"], str) else user["content"][0]["text"]
        tools = {t["function"]["name"] for t in body.get("tools", [])}
        sysmsg0 = msgs[0].get("content") if msgs[0]["role"] == "system" and isinstance(msgs[0].get("content"), str) else ""
        if last["role"] == "user" and "# Rapport Sentinelle" in sysmsg0:  # Sentinelle : rapport joint à la consigne, outils reçus
            m = re.search(r"Note globale calculée par les règles : (\d+)/100", sysmsg0)
            reply = f"SENTINELLE note={m.group(1) if m else '?'} outils={','.join(sorted(tools)) or 'aucun'}"
            chunk(self.wfile, {"choices": [{"delta": {"content": reply}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
        elif (coupe := next((re.search(r"\[coupe (\w+)\]", str(m.get("content"))) for m in msgs if m["role"] == "user" and "[coupe " in str(m.get("content"))), None)):
            # réponse coupée en route : limite atteinte, suite répétée, connexion perdue, réflexion trop longue
            cas, texte = coupe[1], " ".join(f"mot{i:03d}" for i in range(120))
            faits = "".join(m["content"] or "" for m in msgs if m["role"] == "assistant")
            debut = len(faits)
            relance = msgs[-1]["role"] == "tool" or "encore rien écrit" in str(msgs[-1].get("content"))
            if cas == "vide" and not relance:       # il réfléchit, puis s'arrête sans rien écrire
                chunk(self.wfile, {"choices": [{"delta": {"reasoning_content": "Il faut chercher."}}]})
                chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
            elif cas == "boucle" and not relance:   # appel d'outil qui répète sans fin le même motif
                for k in range(400):
                    morceau = {"index": 0, "function": {"arguments": "ab" * 40}} if k else {"index": 0, "id": "c1", "function": {"name": "run_python", "arguments": '{"code": "'}}
                    chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [morceau]}}]})
                chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "length"}]})
            elif cas in ("vide", "boucle"):
                for m in msgs:                      # le vrai moteur refuse tout échange qui contient un appel au JSON abîmé
                    for tc in m.get("tool_calls") or []:
                        json.loads(tc["function"]["arguments"])
                chunk(self.wfile, {"choices": [{"delta": {"content": texte}}]})
                chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
            elif cas == "pense" and body["max_tokens"] <= 4096:
                chunk(self.wfile, {"choices": [{"delta": {"reasoning_content": "Je réfléchis trop."}}]})
                chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "length"}]})
            else:
                fin = len(texte) if cas == "pense" else debut + (20 if cas == "toujours" else 500)
                if cas == "repete" and debut:
                    debut -= 30
                chunk(self.wfile, {"choices": [{"delta": {"content": texte[debut:fin]}}]})
                if fin < len(texte) and cas == "chute":
                    self.wfile.flush(); self.close_connection = True
                    return
                chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "length" if fin < len(texte) else "stop"}]})
        elif "[outils]" in text:  # suite d'appels d'outils écrite dans le message lui-même : [outils] [["write_file", {...}], …]
            suite, _fin = json.JSONDecoder().raw_decode(text.split("[outils]", 1)[1].strip())
            i = max(k for k, m in enumerate(msgs) if m["role"] == "user")
            n = sum(1 for m in msgs[i:] if m["role"] == "tool")
            if n < len(suite):
                if suite[n][0] == "attendre":
                    time.sleep(suite[n][1]); suite[n] = ["list_files", {}]
                chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": f"o{n}", "function": {"name": suite[n][0], "arguments": json.dumps(suite[n][1])}}]}}]})
                chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
            else:
                recu = last["content"] if last["role"] == "tool" else ""
                chunk(self.wfile, {"choices": [{"delta": {"content": ("Vu : " + recu[:3000]) if "L'équipe a terminé" in recu else "Partie faite."}}]})
                chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
        elif last["role"] == "user" and "envoyé pendant que tu travailles" in text:  # message lu entre deux étapes (courrier.py)
            chunk(self.wfile, {"choices": [{"delta": {"content": "Bien reçu : " + text.split("\n\n")[1]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
        elif last["role"] == "user" and "graphique" in text and "run_python" in tools:
            code = "print('total', 3)\nchart('bar', ['a','b','c'], {'ventes': [1, 2, 3]}, title='Ventes')"
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "run_python", "arguments": json.dumps({"code": code})}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and "crée le fichier" in text.lower() and "write_file" in tools:
            args = {"path": "notes/hello.txt", "content": "Bonjour Seydam\n"}
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "w1", "function": {"name": "write_file", "arguments": json.dumps(args)}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and ("lance la commande" in text.lower() or "installe les dépendances" in text.lower()) and "run_command" in tools:
            cmd = "echo seydam-ok" if "lance la commande" in text.lower() else "pip install requests"
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "r1", "function": {"name": "run_command", "arguments": json.dumps({"command": cmd})}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and "quels outils" in text.lower():  # renvoie le résumé du projet reçu dans le prompt système
            sysmsg = msgs[0]["content"] if msgs[0]["role"] == "system" else ""
            part = sysmsg.split("## Projet", 1)[1][:600] if "## Projet" in sysmsg else "aucun résumé"
            chunk(self.wfile, {"choices": [{"delta": {"content": "Projet :" + part}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
        elif last["role"] == "user" and "excel" in text.lower() and "Classeur «" not in text and "run_python" in tools:
            code = "import pandas as pd\ndf = pd.DataFrame({'mois': ['jan', 'fev'], 'ventes': [10, 20]})\ndf.to_excel('ventes.xlsx', index=False)\n" \
                   "plt.plot(df.mois, df.ventes)\nprint(df.ventes.sum())"
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c3", "function": {"name": "run_python", "arguments": json.dumps({"code": code})}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and "document word" in text.lower() and "create_document" in tools:
            args = {"filename": "note.docx", "title": "Note", "blocks": [{"type": "paragraph", "text": "Contenu de test."}]}
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "d1", "function": {"name": "create_document", "arguments": json.dumps(args)}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and "modifie le document" in text.lower() and "edit_document" in tools:
            ops = [{"op": "replace", "id": 1, "text": "Titre revu"}, {"op": "insert", "after": 1, "blocks": [{"type": "paragraph", "text": "Ajout de **Seydam**."}]}]
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "d2", "function": {"name": "edit_document", "arguments": json.dumps({"ops": ops})}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and "ouvert à côté de la conversation" in text:  # document ouvert : son texte est dans la consigne
            chunk(self.wfile, {"choices": [{"delta": {"content": "J'ai lu : " + " ".join(re.split("Document ouvert «|PDF ouvert «|Présentation ouverte «|Classeur Excel ouvert «", sysmsg0, maxsplit=1)[-1].split())[:300]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
        elif last["role"] == "user" and ("[Document joint" in text or "Classeur «" in text):
            # renvoie ce que le moteur a reçu du document, pour vérifier le chemin des pièces jointes
            seen = text.split("[Document joint", 1)[1] if "[Document joint" in text else text.split("Classeur «", 1)[1]
            reply = "J'ai lu : " + " ".join(seen.split())[:300]
            for i in range(0, len(reply), 20):
                chunk(self.wfile, {"choices": [{"delta": {"content": reply[i:i + 20]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}], "timings": {"predicted_n": 10, "predicted_per_second": 40}})
        elif last["role"] == "user" and "remplace exactement ces lignes" in text:  # éditeur : proposition de correction d'une sélection
            import re as _re
            m = _re.search(r"```(\w*)\n(.*?)\n```", text, _re.S)
            code = (m.group(2) if m else "x = 1").replace("a - b", "a + b")
            reply = f"Le signe était inversé.\n\n```{m.group(1) if m else ''}\n{code}\n```"
            for i in range(0, len(reply), 12):
                chunk(self.wfile, {"choices": [{"delta": {"content": reply[i:i + 12]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
        elif last["role"] == "user" and "outil connecté" in text.lower() and any(t.startswith("mcp__") for t in tools):
            name = sorted(t for t in tools if t.startswith("mcp__") and t.endswith("__echo"))[0]
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "m1", "function": {"name": name, "arguments": json.dumps({"texte": "bonjour"})}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and "retiens" in text.lower() and "remember" in tools:
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c2", "function": {"name": "remember", "arguments": json.dumps({"fact": "L'utilisateur préfère des réponses courtes."})}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and "programme une tâche" in text.lower() and "programmer_tache" in tools:
            args = {"nom": "Point du matin", "consigne": "Résume l'actualité du jour.", "planification": {"type": "daily", "time": "08:00"}}
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "s1", "function": {"name": "programmer_tache", "arguments": json.dumps(args)}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and "encyclopédie" in text.lower() and "search_knowledge" in tools:
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "k1", "function": {"name": "search_knowledge", "arguments": json.dumps({"query": "paracétamol dose adulte"})}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "user" and "cherche la population" in text.lower() and "web_search" in tools:
            chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "w1", "function": {"name": "web_search", "arguments": json.dumps({"query": "Mali", "source": "pays"})}}]}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
        elif last["role"] == "tool" and "Banque mondiale" in str(last["content"]):
            chunk(self.wfile, {"choices": [{"delta": {"content": "Le Mali compte 25 198 821 habitants [1]. Son inflation est de 9,9 % [1]."}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
        elif last["role"] == "user" and "cherche" in text.lower() and "web_search" in tools:
            chunk(self.wfile, {"choices": [{"delta": {"content": '<tool_call>\n{"name": "web_search", "arguments": {"query": "HTTP/3 GOAWAY"}}\n</tool_call>'}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
        elif "plan_taches" in tools and "[libre]" in text:
            # Atelier libre : plan → écriture → vérification → plan terminé → résumé (étape déduite des résultats d'outils reçus)
            i = max(k for k, m in enumerate(msgs) if m["role"] == "user")
            n = sum(1 for m in msgs[i:] if m["role"] == "tool")
            todo = [{"titre": "Écrire calc.py", "etat": "en_cours"}, {"titre": "Vérifier", "etat": "a_faire"}]
            steps = [("plan_taches", {"taches": todo}), ("write_file", {"path": "calc.py", "content": "def add(a, b):\n    return a + b\n"}),
                     ("run_command", {"command": "Get-Content calc.py" if os.name == "nt" else "cat calc.py"}),
                     ("plan_taches", {"taches": [{**t, "etat": "fait"} for t in todo]})]
            if n < len(steps):
                name, a = steps[n]
                chunk(self.wfile, {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": f"l{n}", "function": {"name": name, "arguments": json.dumps(a)}}]}}]})
                chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
            else:
                chunk(self.wfile, {"choices": [{"delta": {"content": "Fait : calc.py créé et vérifié."}}]})
                chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}]})
        elif last["role"] == "user" and "réponse longue" in text.lower():
            # réponse lente (≈ 3 s) : tâches en arrière-plan, file d'attente, arrêt, redémarrage du serveur
            for i in range(40):
                chunk(self.wfile, {"choices": [{"delta": {"content": f"mot{i} "}}]}); time.sleep(0.08)
            chunk(self.wfile, {"choices": [{"delta": {"content": "FIN."}}]})
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}], "timings": {"predicted_n": 41, "predicted_per_second": 12.0}})
        elif last["role"] == "user" and msgs[0]["role"] == "system" and "Conversation orale" in msgs[0]["content"]:
            # mode vocal : réponse orale courte (et notes écrites en mode « Apprendre une langue »)
            if "partenaire de conversation" in msgs[0]["content"]:
                reply = ("Oh, you went to the park yesterday! That sounds nice. What did you do there?\n<note>\n"
                         "ERREUR: I go to the park yesterday => I went to the park yesterday | passé : went\nMOT: park = parc\n</note>")
            elif "English" in msgs[0]["content"].split("vient de parler en")[-1][:40]:
                reply = "Sure! Here is a short spoken answer. I can switch languages whenever you want."
            else:
                reply = "D'accord, je t'écoute. Voici une réponse courte pour tester la voix. Et je peux changer de langue quand tu veux."
            for i in range(0, len(reply), 8):
                chunk(self.wfile, {"choices": [{"delta": {"content": reply[i:i + 8]}}]}); time.sleep(0.02)
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}], "timings": {"prompt_n": 80, "prompt_per_second": 900.0, "predicted_n": 30, "predicted_per_second": 40.0}})
        else:
            had_tool = last["role"] == "tool"
            sys_has_docs = "Passages de la bibliothèque" in text
            skill = re.search(r"Compétence active : « ([^»]+) »", msgs[0]["content"] if msgs[0]["role"] == "system" else "")
            reply = (f"(compétence {skill[1]}) " if skill else "") + ("Voici le résultat de l'outil, avec la source [1]. " if had_tool else "") + \
                    ("D'après tes notes, le type de trame GOAWAY est **0x07** [1]." if sys_has_docs else "Une variable garde une valeur sous un nom, pour la réutiliser plus loin.\n\n```python\nage = 30\nprint(age + 1)\n```\n\n**À retenir** : le nom est à gauche, la valeur à droite. On peut changer la valeur quand on veut, et afficher le résultat avec `print`." if text.startswith("Leçon ") else "Réponse de **test** :\n\n- un\n- deux\n\n| a | b |\n|---|---|\n| 1 | 2 |")
            chunk(self.wfile, {"choices": [{"delta": {"reasoning_content": "Je réfléchis brièvement."}}]})
            for i in range(0, len(reply), 6):
                chunk(self.wfile, {"choices": [{"delta": {"content": reply[i:i + 6]}}]}); time.sleep(0.01)
            chunk(self.wfile, {"choices": [{"delta": {}, "finish_reason": "stop"}], "timings": {"prompt_n": 120, "prompt_per_second": 950.0, "predicted_n": 40, "predicted_per_second": 42.3}})
        self.wfile.write(b"data: [DONE]\n\n")


socket.getfqdn = lambda nom="": nom   # http.server cherche le nom de la machine à l'ouverture : jusqu'à 35 s sur un Mac de CI
if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
