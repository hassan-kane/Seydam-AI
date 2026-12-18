"""« Mot de passe oublié ? » sans ligne de commande.

Principe : la demande se fait dans le navigateur, devant l'ordinateur qui fait tourner Seydam. Seydam affiche un code dans une
fenêtre de cet ordinateur ; le recopier dans la page prouve que la personne est devant l'écran, dans la session du système.
C'est le même niveau de confiance que la commande « seydam compte » (qui a accès à l'ordinateur a accès aux données).

Garde-fous : refusé depuis un autre appareil et derrière un proxy ; une seule demande à la fois ; code valable 5 minutes,
5 essais ; seules des empreintes sont gardées, en mémoire ; la double authentification reste exigée ; les sessions ouvertes du
compte sont fermées ; tout est inscrit au journal d'audit. Le code n'est jamais renvoyé par l'API ni écrit dans un journal."""
from __future__ import annotations

import asyncio
import hmac
import json
import queue
import secrets
import subprocess
import sys
import threading
import time

from fastapi import APIRouter, HTTPException, Request

from . import auth, auth_web

DUREE, DUREE_CHOIX, ESSAIS = 300, 600, 5
METHODE = "mot de passe oublié"
_DEMANDE: dict = {}  # la demande en cours : empreintes du ticket et du code, expiration, essais, code vérifié ?, fenêtre
_LOCK = threading.RLock()
router = APIRouter()

TEXTES = {
    "fr": ("Code de récupération", "Recopie ce code dans la page de connexion de Seydam AI. Il est valable 5 minutes.",
           "Tu n'as rien demandé ? Ferme cette fenêtre et ne donne ce code à personne.", "Fermer"),
    "en": ("Recovery code", "Copy this code into the Seydam AI sign-in page. It is valid for 5 minutes.",
           "You did not ask for this? Close this window and do not give this code to anyone.", "Close"),
    "de": ("Wiederherstellungscode", "Übertrage diesen Code auf die Anmeldeseite von Seydam AI. Er ist 5 Minuten gültig.",
           "Du hast nichts angefordert? Schließe dieses Fenster und gib den Code niemandem.", "Schließen"),
}

# Programme de la fenêtre. Le code arrive par l'entrée standard : en argument, il serait visible dans la liste des processus.
FENETRE = r'''
import json, sys
d = json.loads(sys.stdin.readline())
try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass
import tkinter as t
try:  # sans cela, la barre des tâches de Windows montrerait l'icône de Python
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SeydamGroup.SeydamAI")
except Exception:
    pass
r = t.Tk(); r.title("Seydam AI")
icone = t.PhotoImage(file=d["icone"]); r.iconphoto(True, icone)
logo = icone.subsample(max(1, round(icone.width() / (64 * r.winfo_fpixels("1i") / 96))))
r.resizable(False, False); r.configure(bg="#fbfaf5")
e = r.winfo_fpixels("1i") / 96
px = lambda n: int(n * e)
f = t.Frame(r, bg="#fbfaf5", padx=px(34), pady=px(26)); f.pack()
def texte(s, taille, couleur="#1c1a2e", gras=False, haut=0):
    w = t.Label(f, text=s, bg="#fbfaf5", fg=couleur, font=("TkDefaultFont", taille, "bold" if gras else "normal"), wraplength=px(380), justify="center")
    w.pack(pady=(px(haut), 0))
t.Label(f, image=logo, bg="#fbfaf5").pack()
texte(d["titre"], 14, gras=True, haut=12)
texte(d["code"], 32, couleur="#8a4b00", gras=True, haut=14)
texte(d["aide"], 11, haut=14)
texte(d["alerte"], 10, couleur="#625f70", haut=12)
t.Button(f, text=d["fermer"], command=r.destroy, padx=px(18), pady=px(4)).pack(pady=(px(18), 0))
r.update_idletasks()
r.geometry("+%d+%d" % ((r.winfo_screenwidth() - r.winfo_reqwidth()) // 2, (r.winfo_screenheight() - r.winfo_reqheight()) // 3))
r.attributes("-topmost", True); r.lift()
r.after(d["duree"] * 1000, r.destroy)
r.update(); print("ok", flush=True)
r.mainloop()
'''


def _ouvrir_fenetre(code: str, lang: str):
    """Affiche le code sur l'écran de cet ordinateur. Renvoie le processus, ou None si aucun écran n'est disponible."""
    titre, aide, alerte, fermer = TEXTES.get(lang, TEXTES["fr"])
    try:
        p = subprocess.Popen([sys.executable, "-c", FENETRE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        return None
    recu: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: recu.put(p.stdout.readline()), daemon=True).start()
    try:
        # ASCII seulement : l'encodage de l'entrée standard dépend du système
        p.stdin.write(json.dumps({"code": f"{code[:4]} {code[4:]}", "titre": titre, "aide": aide, "alerte": alerte, "fermer": fermer, "icone": str(auth_web.UI / "brand" / "icone-512.png"),
                                  "duree": DUREE}).encode() + b"\n")
        p.stdin.close()
        if recu.get(timeout=20).strip() == b"ok":
            threading.Thread(target=p.wait, daemon=True).start()  # libère le processus quand la fenêtre est fermée
            return p
    except (OSError, queue.Empty):
        pass
    p.kill()
    return None


def _oublier() -> None:
    """Termine la demande en cours et ferme sa fenêtre."""
    with _LOCK:
        f = _DEMANDE.pop("fenetre", None)
        _DEMANDE.clear()
    if f and f.poll() is None:
        f.kill()


def _devant_l_ordinateur() -> None:
    if auth.LISTEN.get("proxy") or not auth_web.client_local():
        raise HTTPException(403, "La récupération se fait sur l'ordinateur qui fait tourner Seydam.")


def _demande(ticket: str | None) -> dict:
    if not _DEMANDE or _DEMANDE["fin"] < time.time() or not hmac.compare_digest(_DEMANDE["ticket"], auth._h(str(ticket or ""))):
        raise HTTPException(403, "Cette demande a expiré. Demande un nouveau code.")
    return _DEMANDE


def _comptes() -> list[dict]:
    """Comptes qui ont un mot de passe ici : ni désactivés, ni gérés par l'annuaire de l'entreprise."""
    from . import oidc
    return [u for u in auth.users() if u.get("pw") and not u.get("disabled") and oidc.password_login_allowed(u)]


@router.post("/api/auth/oubli")
async def demander(req: Request):
    _devant_l_ordinateur()
    b = await req.json()
    if not _comptes():
        raise HTTPException(400, "Aucun compte de cet ordinateur n'a de mot de passe à récupérer.")
    _oublier()
    code, ticket = f"{secrets.randbelow(10 ** 8):08d}", secrets.token_urlsafe(24)
    f = await asyncio.to_thread(_ouvrir_fenetre, code, str(b.get("lang") or "fr"))
    if not f:
        raise HTTPException(503, "Impossible d'afficher le code : cet ordinateur n'a pas d'écran disponible. Demande à l'administrateur un lien de réinitialisation.")
    _oublier()  # une autre demande a pu arriver pendant l'ouverture : la dernière fenêtre affichée est la bonne
    with _LOCK:
        _DEMANDE.update(ticket=auth._h(ticket), code=auth._h(ticket + code), fin=time.time() + DUREE, essais=0, verifie=False, fenetre=f)
    auth.audit("recuperation_demandee", None, auth_web._ip(req))
    return {"ticket": ticket, "duree": DUREE}


@router.post("/api/auth/oubli/code")
async def verifier(req: Request):
    _devant_l_ordinateur()
    b = await req.json()
    code = "".join(c for c in str(b.get("code") or "") if c.isdigit())
    with _LOCK:
        d = _demande(b.get("ticket"))
        d["essais"] += 1
        bon = hmac.compare_digest(d["code"], auth._h(str(b.get("ticket")) + code))
        if bon:
            d.update(verifie=True, fin=time.time() + DUREE_CHOIX)
        trop = not bon and d["essais"] >= ESSAIS
        f = d.get("fenetre") if bon else None
    if trop:
        _oublier()
    if not bon:
        auth.audit("recuperation_refusee", None, auth_web._ip(req))
        raise HTTPException(*((403, "Cette demande a expiré. Demande un nouveau code.") if trop else (401, "Code incorrect.")))
    if f and f.poll() is None:
        f.kill()
    return {"comptes": [{"id": u["id"], "name": u["name"], "display": u.get("display") or u["name"]} for u in _comptes()]}


@router.post("/api/auth/oubli/mot-de-passe")
@auth_web._body_errors
async def changer(req: Request):
    _devant_l_ordinateur()
    b = await req.json()
    with _LOCK:
        if not _demande(b.get("ticket"))["verifie"]:
            raise HTTPException(403, "Cette demande a expiré. Demande un nouveau code.")
        u = next((u for u in _comptes() if u["id"] == b.get("compte")), None)
        if not u:
            raise HTTPException(404, "Compte introuvable.")
        auth.set_password(u["id"], str(b.get("password") or ""), by=u["id"], ip=auth_web._ip(req))  # refuse un mot de passe trop faible
        _oublier()
    auth.audit("mot_de_passe_recupere", u["id"], auth_web._ip(req), target=u["id"])
    r = auth.login_password(u["name"], b["password"], auth_web._ip(req))  # même chemin qu'une connexion : 2e facteur compris
    if "pending" in r:
        return {"pending": r["pending"], "methods": r["methods"]}
    return auth_web._start_session(req, r["user"], METHODE)
