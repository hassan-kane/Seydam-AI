"""« Mot de passe oublié ? » sans ligne de commande.

Principe : la demande se fait dans le navigateur, devant l'ordinateur qui fait tourner Seydam. Seydam affiche un code dans une
fenêtre de cet ordinateur ; le recopier dans la page prouve que la personne est devant l'écran, dans la session du système.
Sous Windows, si Windows Hello est configuré, le visage, l'empreinte ou le code PIN est exigé avant d'afficher le code : un
ordinateur laissé déverrouillé ne suffit donc pas. Ailleurs, c'est le même niveau de confiance que la commande « seydam compte » (qui a accès à l'ordinateur a accès aux données).

Garde-fous : refusé depuis un autre appareil et derrière un proxy ; une seule demande à la fois ; code valable 5 minutes,
5 essais ; seules des empreintes sont gardées, en mémoire ; la double authentification reste exigée ; les sessions ouvertes du
compte sont fermées ; tout est inscrit au journal d'audit. Le code n'est jamais renvoyé par l'API ni écrit dans un journal."""
from __future__ import annotations

import asyncio
import base64
import hmac
import json
import os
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
_OUVERTURE = threading.Lock()  # une seule vérification et une seule fenêtre à la fois
router = APIRouter()

TEXTES = {
    "fr": ("Code de récupération", "Recopie ce code dans la page de connexion de Seydam AI. Il est valable 5 minutes.",
           "Tu n'as rien demandé ? Ferme cette fenêtre et ne donne ce code à personne.", "Fermer"),
    "en": ("Recovery code", "Copy this code into the Seydam AI sign-in page. It is valid for 5 minutes.",
           "You did not ask for this? Close this window and do not give this code to anyone.", "Close"),
    "de": ("Wiederherstellungscode", "Übertrage diesen Code auf die Anmeldeseite von Seydam AI. Er ist 5 Minuten gültig.",
           "Du hast nichts angefordert? Schließe dieses Fenster und gib den Code niemandem.", "Schließen"),
    "ar": ("رمز الاسترداد", "انسخ هذا الرمز في صفحة تسجيل الدخول إلى Seydam AI. وهو صالح لمدة 5 دقائق.",
           "لم تطلب شيئًا؟ أغلق هذه النافذة ولا تعطِ هذا الرمز لأحد.", "إغلاق"),
    "es": ("Código de recuperación", "Copia este código en la página de inicio de sesión de Seydam AI. Es válido durante 5 minutos.",
           "¿No has pedido nada? Cierra esta ventana y no des este código a nadie.", "Cerrar"),
    "it": ("Codice di recupero", "Copia questo codice nella pagina di accesso di Seydam AI. È valido per 5 minuti.",
           "Non hai richiesto nulla? Chiudi questa finestra e non dare il codice a nessuno.", "Chiudi"),
    "nl": ("Herstelcode", "Neem deze code over op de aanmeldpagina van Seydam AI. Hij is 5 minuten geldig.",
           "Niets aangevraagd? Sluit dit venster en geef deze code aan niemand.", "Sluiten"),
    "pl": ("Kod odzyskiwania", "Przepisz ten kod na stronie logowania Seydam AI. Jest ważny przez 5 minut.",
           "To nie Ty? Zamknij to okno i nie podawaj nikomu tego kodu.", "Zamknij"),
    "pt": ("Código de recuperação", "Copie este código na página de login do Seydam AI. Ele é válido por 5 minutos.",
           "Não pediu nada? Feche esta janela e não passe este código a ninguém.", "Fechar"),
    "tr": ("Kurtarma kodu", "Bu kodu Seydam AI oturum açma sayfasına girin. Kod 5 dakika geçerlidir.",
           "Bunu siz istemediniz mi? Bu pencereyi kapatın ve kodu kimseyle paylaşmayın.", "Kapat"),
    "ru": ("Код восстановления", "Введите этот код на странице входа в Seydam AI. Он действует 5 минут.",
           "Вы ничего не запрашивали? Закройте это окно и никому не сообщайте код.", "Закрыть"),
    "zh": ("恢复代码", "请在 Seydam AI 的登录页面输入此代码。有效期为 5 分钟。",
           "不是你本人的请求？请关闭此窗口，不要把代码告诉任何人。", "关闭"),
    "ja": ("復旧コード", "このコードを Seydam AI のログインページに入力してください。有効期限は 5 分です。",
           "心当たりがない場合は、このウィンドウを閉じ、コードを誰にも教えないでください。", "閉じる"),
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


MOTIFS = {"fr": "Seydam AI : confirme que c'est toi pour réinitialiser un mot de passe.",
          "en": "Seydam AI: confirm it is you to reset a password.",
          "de": "Seydam AI: Bestätige deine Identität, um ein Passwort zurückzusetzen.",
          "ar": "Seydam AI: أكّد هويتك لإعادة تعيين كلمة المرور.",
          "es": "Seydam AI: confirma que eres tú para restablecer una contraseña.",
          "it": "Seydam AI: conferma la tua identità per reimpostare una password.",
          "nl": "Seydam AI: bevestig dat jij het bent om een wachtwoord opnieuw in te stellen.",
          "pl": "Seydam AI: potwierdź swoją tożsamość, aby zresetować hasło.",
          "pt": "Seydam AI: confirme sua identidade para redefinir uma senha.",
          "tr": "Seydam AI: parolayı sıfırlamak için kimliğinizi doğrulayın.",
          "ru": "Seydam AI: подтвердите свою личность, чтобы сбросить пароль.",
          "zh": "Seydam AI：请确认是你本人在重置密码。",
          "ja": "Seydam AI：パスワードをリセットするには、ご本人であることを確認してください。"}

# Windows Hello : le système affiche sa propre fenêtre et ne renvoie que le résultat. Seydam ne voit ni visage, ni empreinte, ni code.
HELLO = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Security.Credentials.UI.UserConsentVerifier, Windows.Security.Credentials.UI, ContentType = WindowsRuntime]
$as = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Attendre($op, $type, $ms) { $t = $as.MakeGenericMethod($type).Invoke($null, @($op)); if ($t.Wait($ms)) { "$($t.Result)" } else { 'Timeout' } }
$dispo = Attendre ([Windows.Security.Credentials.UI.UserConsentVerifier]::CheckAvailabilityAsync()) ([Windows.Security.Credentials.UI.UserConsentVerifierAvailability]) 8000
"dispo=$dispo"
if ($dispo -eq 'Available' -or $dispo -eq 'DeviceBusy') {
  "resultat=$(Attendre ([Windows.Security.Credentials.UI.UserConsentVerifier]::RequestVerificationAsync($env:SEYDAM_MOTIF)) ([Windows.Security.Credentials.UI.UserConsentVerificationResult]) 120000)"
}
"""


def _lire_hello(sortie: str) -> str:
    """« confirme », « refuse » ou « absent » (pas configuré sur cet ordinateur). Dès que Hello existe, tout sauf un oui est un refus."""
    v = dict(x.strip().split("=", 1) for x in sortie.splitlines() if "=" in x)
    if v.get("resultat") == "Verified":
        return "confirme"
    return "refuse" if v.get("dispo") in ("Available", "DeviceBusy") else "absent"


def _confirmer_identite(lang: str) -> str:
    """Visage, empreinte ou code PIN de Windows Hello, demandés par Windows. « absent » hors de Windows."""
    if sys.platform != "win32":
        return "absent"
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    try:
        p = subprocess.Popen([exe, "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(HELLO.encode("utf-16-le")).decode()],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             env=os.environ | {"SEYDAM_MOTIF": MOTIFS.get(lang, MOTIFS["fr"])}, creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError:
        return "absent"
    try:
        return _lire_hello(p.communicate(timeout=140)[0].decode("utf-8", "replace"))
    except subprocess.TimeoutExpired:
        p.kill()
        return "refuse"


def _verifier_puis_afficher(code: str, lang: str):
    """Renvoie (identité, fenêtre). Le code n'est affiché qu'après un oui, ou si Windows Hello n'existe pas ici."""
    if not _OUVERTURE.acquire(blocking=False):
        return "occupe", None
    try:
        qui = _confirmer_identite(lang)
        return qui, None if qui == "refuse" else _ouvrir_fenetre(code, lang)
    finally:
        _OUVERTURE.release()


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
    code, ticket = f"{secrets.randbelow(10 ** 8):08d}", secrets.token_urlsafe(24)
    qui, f = await asyncio.to_thread(_verifier_puis_afficher, code, str(b.get("lang") or "fr"))
    if qui == "occupe":
        raise HTTPException(409, "Une demande est déjà en cours : réponds à la fenêtre affichée sur l'ordinateur.")
    if qui == "refuse":
        auth.audit("recuperation_refusee", None, auth_web._ip(req), reason="identite")
        raise HTTPException(403, "Identité non confirmée : aucun code n'a été affiché.")
    if not f:
        raise HTTPException(503, "Impossible d'afficher le code : cet ordinateur n'a pas d'écran disponible. Demande à l'administrateur un lien de réinitialisation.")
    _oublier()  # la nouvelle demande remplace l'ancienne et ferme sa fenêtre
    with _LOCK:
        _DEMANDE.update(ticket=auth._h(ticket), code=auth._h(ticket + code), fin=time.time() + DUREE, essais=0, verifie=False, fenetre=f)
    auth.audit("recuperation_demandee", None, auth_web._ip(req), hello=qui == "confirme")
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
