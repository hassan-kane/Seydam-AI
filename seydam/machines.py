"""Machines reliées : un Seydam prête son moteur à un autre, sur le réseau privé.

Côté prêteur (désactivé par défaut) : un code à usage unique, valable cinq minutes, relie une machine. Elle reçoit un jeton qui ne
sert qu'à faire répondre le modèle local déjà chargé : ni comptes, ni fichiers, ni conversations, ni modèles distants. La personne
devant la machine garde la priorité : sans place libre, l'emprunteur est renvoyé tout de suite et répond ailleurs. Le contenu passe
en mémoire et n'est ni gardé ni journalisé.

Côté emprunteur : la machine reliée devient un serveur de modèles comme un autre (providers.py), donc choix automatique, gouvernance,
mesure et repli s'appliquent. Son certificat est épinglé : c'est elle et aucune autre. Au moment de relier, les deux côtés prouvent
qu'ils connaissent le code ET voient le même certificat : quelqu'un placé entre les deux est démasqué.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import re
import secrets
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from . import auth, auth_web, config, errors, providers, taches
from .config import P

router = APIRouter()
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"     # sans I, L, O, 0, 1 : le code se recopie à la main
DUREE_CODE, ESSAIS, PORT = 300, 5, 8090
VEILLE_S, FRAIS_S, ECART_QUALITE = 20.0, 60.0, 8
CHAMPS = {"messages", "max_tokens", "temperature", "top_p", "top_k", "min_p", "stop", "seed", "stream", "stream_options", "tools", "tool_choice", "parallel_tool_calls",
          "response_format", "presence_penalty", "frequency_penalty", "repeat_penalty", "chat_template_kwargs", "cache_prompt", "reasoning_effort", "timings_per_token"}
_LOCK = threading.RLock()
_CODE: dict = {}
ETAT: dict[str, dict] = {}       # machine reliée → {"libre", "capacite", "modele", "t"} (dernière nouvelle reçue)
_REVEIL = threading.Event()
_FIL: list[threading.Thread] = []


class MachineError(Exception):
    pass


# ── Registre ──────────────────────────────────────────────────────────────────
def _charger() -> dict:
    d = _lire()
    return {"id": d.get("id") or "", "nom": d.get("nom") or "", "preter": bool(d.get("preter")), "clients": d.get("clients") or []}


def _lire() -> dict:
    import json
    try:
        return json.loads((P.home / "machines.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _garder(d: dict) -> None:
    from .mcp import _write_json      # même écriture privée que les secrets des outils connectés
    _write_json(P.home / "machines.json", d, private=True)


def nom_machine(d: dict | None = None) -> str:
    return (d or _charger())["nom"] or socket.gethostname()[:40] or "Seydam"


def _identite() -> str:
    with _LOCK:
        d = _charger()
        if not d["id"]:
            d["id"] = secrets.token_hex(8); _garder(d)
        return d["id"]


def _h(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def _propre(nom) -> str:
    return re.sub(r"[\x00-\x1f<>]", "", str(nom or "")).strip()[:40] or "Seydam"


def _empreinte(pem: str) -> str:
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()


def _mon_certificat() -> str | None:
    """Certificat servi par ce Seydam, s'il est ouvert au réseau en HTTPS."""
    f = P.home / "tls" / "cert.pem"
    hote = auth.LISTEN.get("host") or "127.0.0.1"
    if auth.is_loopback(hote) or auth.LISTEN.get("proxy") or not f.exists():
        return None
    m = re.search(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", f.read_text("ascii", "replace"), re.S)
    return m[0] + "\n" if m else None


# ── Preuves : le code, étiré (l'essayer hors ligne coûte cher), lié au certificat vu ──
def _cle(code: str, n: str) -> bytes:
    return hashlib.scrypt(re.sub(r"[^A-Z0-9]", "", code.upper()).encode(), salt=b"seydam-machines:" + n.encode(), n=2 ** 14, r=8, p=1, dklen=32)


def _preuve(cle: bytes, role: str, n: str, empreinte: str) -> str:
    return hmac.new(cle, f"{role}|{n}|{empreinte}".encode(), hashlib.sha256).hexdigest()


def nouveau_code() -> dict:
    if not _charger()["preter"]:
        raise MachineError("Active d'abord le prêt de cette machine.")
    if not _mon_certificat():
        raise MachineError("Ouvre d'abord Seydam à ton réseau (Réglages → Comptes → Réseau), puis redémarre-le.")
    code = "".join(secrets.choice(ALPHABET) for _ in range(8))
    with _LOCK:
        _CODE.clear(); _CODE.update(code=code, fin=time.time() + DUREE_CODE, essais=ESSAIS)
    port = config.load()["server"]["port"]
    return {"code": f"{code[:4]}-{code[4:]}", "duree": DUREE_CODE, "adresses": [f"{a}:{port}" for a in auth_web.local_addresses()]}


# ── Côté prêteur : routes sans compte, protégées par le code puis par le jeton ──
def _client(req: Request) -> dict:
    b = req.headers.get("authorization") or ""
    d = _charger()
    c = next((c for c in d["clients"] if hmac.compare_digest(c["h"], _h(b[7:].strip()))), None) if b.lower().startswith("bearer ") else None
    if not c or not d["preter"]:
        raise HTTPException(401, "Cette machine n'est plus prêtée. Relie-la de nouveau avec un code.")
    return c


@router.post("/pret/lier")
async def pret_lier(req: Request):
    b = await _json(req)
    n, preuve, pem = str(b.get("n") or ""), str(b.get("preuve") or ""), _mon_certificat()
    with _LOCK:
        ok = bool(_CODE) and time.time() < _CODE["fin"] and _CODE["essais"] > 0 and _charger()["preter"] and pem and re.fullmatch(r"[0-9a-f]{32}", n)
        code = _CODE.get("code")
        if ok:
            _CODE["essais"] -= 1
    refus = HTTPException(403, "Code refusé ou expiré. Demande un nouveau code sur l'autre machine.")
    if not ok:
        raise refus
    cle, emp = await asyncio.to_thread(_cle, code, n), _empreinte(pem)
    if not hmac.compare_digest(_preuve(cle, "emprunteur", n, emp), preuve):
        auth.audit("machine_code_refuse", None, _ip(req))
        raise refus
    tok = "sm-" + secrets.token_urlsafe(32)
    with _LOCK:
        if _CODE.get("code") != code:     # déjà servi par une autre demande
            raise refus
        _CODE.clear()
        d = _charger()
        ident = str(b.get("id") or "")[:32]
        d["clients"] = [c for c in d["clients"] if not ident or c.get("machine") != ident] + [
            {"id": secrets.token_hex(6), "machine": ident, "nom": _propre(b.get("nom")), "h": _h(tok), "ajoute": time.time(), "vu": time.time(), "demandes": 0}]
        _garder(d)
    auth.audit("machine_reliee", None, _ip(req), nom=_propre(b.get("nom")))
    return {"preuve": _preuve(cle, "preteur", n, emp), "jeton": tok, "id": _identite(), "nom": nom_machine(), "adresses": _adresses()}


def _adresses() -> list[str]:
    h = socket.gethostname()
    return [*auth_web.local_addresses(), *([f"{h}.local", h] if h and h.isascii() else [])][:12]


def _ip(req: Request) -> str | None:
    return req.client.host if req.client else None


async def _json(req: Request) -> dict:
    try:
        b = await req.json()
    except ValueError:
        b = None
    if not isinstance(b, dict):
        raise HTTPException(400, "Demande illisible.")
    return b


def _prete() -> dict:
    """Ce que cette machine peut prêter maintenant : le modèle local chargé, et les places restantes."""
    from . import server
    loc, mot = server.RT.local or {}, taches.TACHES.moteur
    mid, m = server.RT.loaded_local(), loc.get("model") or {}
    pret = bool(mid) and server.RT.info.get("status") == "ready"
    cap = mot._cap()
    return {"nom": nom_machine(), "id": _identite(), "adresses": _adresses(), "capacite": cap,
            "libre": max(0, _places_pretees(cap) - mot.used) if pret and not mot.excl and not mot.file else 0,
            "modele": {"id": mid, "ctx": int((loc.get("plan") or {}).get("ctx") or 8192), "vision": bool(m.get("mmproj")), "roles": m.get("roles") or ["general"],
                       "quality": (m.get("meta") or {}).get("quality")} if pret else None}


def _places_pretees(cap: int) -> int:
    return cap if cap == 1 else cap - 1        # plusieurs places : la dernière reste à la personne devant la machine


@router.get("/pret/etat")
def pret_etat(req: Request):
    _client(req)
    return _prete()


@router.get("/pret/v1/models")
def pret_modeles(req: Request):
    _client(req)
    m = _prete()["modele"]
    return {"object": "list", "data": [{"id": m["id"], "object": "model", "context_length": m["ctx"]}] if m else []}


@router.post("/pret/rompre")
def pret_rompre(req: Request):
    c = _client(req)
    _oublier(c["id"])
    return {"ok": True}


def _oublier(cid: str) -> bool:
    with _LOCK:
        d = _charger(); n = len(d["clients"])
        d["clients"] = [c for c in d["clients"] if c["id"] != cid]
        _garder(d)
        return len(d["clients"]) < n


class _Flux(StreamingResponse):
    """La place prêtée est toujours rendue, même si l'emprunteur disparaît avant le premier mot."""
    fermer = None

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            await asyncio.shield(self.fermer())


@router.post("/pret/v1/chat/completions")
async def pret_repondre(req: Request):
    from . import server
    c, b, mot = _client(req), await _json(req), taches.TACHES.moteur
    charge = server.RT.loaded_local()
    occupee = JSONResponse(errors.body("Cette machine est occupée."), 503, headers={"Retry-After": "0"})
    if not charge or server.RT.info.get("status") != "ready" or b.get("model") not in (None, charge) or not mot.preter(_places_pretees(mot._cap())):
        return occupee
    server.ACTIVE["n"] += 1
    client = httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10), trust_env=False)
    r, rendu = None, False

    async def fermer():
        nonlocal rendu
        if rendu:
            return
        rendu = True
        mot.rendre()
        server.ACTIVE["n"] -= 1; server.ACTIVE["last"] = time.time()
        if r is not None:
            await r.aclose()
        await client.aclose()
    try:
        port = config.load()["server"]["enginePort"]
        r = await client.send(client.build_request("POST", f"http://127.0.0.1:{port}/v1/chat/completions", json={k: v for k, v in b.items() if k in CHAMPS}), stream=True)
        await asyncio.to_thread(_compter, c["id"])
        if "text/event-stream" not in (r.headers.get("content-type") or ""):
            data = await r.aread()
            await fermer()
            return Response(data, r.status_code, media_type="application/json")
        f = _Flux(r.aiter_raw(), media_type="text/event-stream")
        f.fermer = fermer
        return f
    except httpx.HTTPError:
        await fermer()
        return occupee
    except BaseException:
        await fermer()
        raise


def _compter(cid: str) -> None:
    with _LOCK:
        d = _charger()
        for c in d["clients"]:
            if c["id"] == cid:
                c["demandes"] = int(c.get("demandes") or 0) + 1; c["vu"] = time.time()
        _garder(d)


# ── Côté emprunteur ───────────────────────────────────────────────────────────
def lire_adresse(texte: str) -> tuple[str, int]:
    t = str(texte or "").strip()
    u = urlsplit(t if "://" in t else "//" + t)
    try:
        h, p = u.hostname, u.port or PORT
    except ValueError:
        h, p = None, 0
    if not h or u.username or not re.fullmatch(r"[A-Za-z0-9._-]+", h):
        raise MachineError("Adresse illisible. Recopie celle affichée sur l'autre machine, par exemple 192.168.1.20:8090.")
    return h, p


def _privee(hote: str) -> str:
    """Adresse IP du réseau privé pour cet hôte. Une adresse d'Internet est refusée : le prêt reste entre tes machines."""
    try:
        for i in socket.getaddrinfo(hote, None, socket.AF_INET, socket.SOCK_STREAM):
            a = ipaddress.ip_address(i[4][0])
            if a.is_private or a in ipaddress.ip_network("100.64.0.0/10"):
                return str(a)
    except OSError as e:
        raise MachineError("Machine introuvable à cette adresse. Vérifie qu'elle est allumée et sur le même réseau.") from e
    raise MachineError("Cette adresse est sur Internet. Le prêt se fait seulement entre machines d'un même réseau privé.")


def _appel(methode: str, hote: str, port: int, chemin: str, pem: str, jeton: str | None = None, delai: float = 10.0, **k) -> httpx.Response:
    with httpx.Client(verify=providers.contexte_tls(pem), trust_env=False, timeout=httpx.Timeout(delai, connect=4.0), follow_redirects=False) as c:
        return c.request(methode, f"https://{hote}:{port}{chemin}", headers={"Authorization": f"Bearer {jeton}"} if jeton else {}, **k)


def liens(state: dict) -> list[dict]:
    return [s for s in providers.servers(state) if s.get("machine")]


def lier(adresse: str, code: str) -> str:
    """Relie la machine qui affiche ce code. Renvoie l'identifiant du serveur de modèles créé."""
    hote, port = lire_adresse(adresse)
    if len(re.sub(r"[^A-Z0-9]", "", str(code or "").upper())) != 8:
        raise MachineError("Le code compte huit caractères, par exemple ABCD-2345.")
    ip = _privee(hote)
    try:
        pem = ssl.get_server_certificate((ip, port), timeout=6)
        n = secrets.token_hex(16); cle, emp = _cle(code, n), _empreinte(pem)
        r = _appel("POST", ip, port, "/pret/lier", pem, json={"n": n, "preuve": _preuve(cle, "emprunteur", n, emp), "id": _identite(), "nom": nom_machine()})
    except (OSError, httpx.HTTPError, ValueError) as e:
        raise MachineError("La machine ne répond pas à cette adresse. Vérifie l'adresse, le port et son pare-feu.") from e
    try:
        d = r.json()
    except ValueError:
        d = {}
    if r.status_code == 403:
        raise MachineError("Code refusé ou expiré. Demande un nouveau code sur l'autre machine.")
    if r.status_code != 200 or not isinstance(d, dict) or not d.get("jeton"):
        raise MachineError("Cette adresse ne répond pas comme un Seydam à jour.")
    if not hmac.compare_digest(_preuve(cle, "preteur", n, emp), str(d.get("preuve") or "")):
        raise MachineError("L'identité de l'autre machine n'est pas prouvée : liaison refusée. Quelque chose s'interpose peut-être sur le réseau.")
    if d.get("id") == _identite():
        raise MachineError("C'est cette machine elle-même : donne l'adresse de l'autre.")
    with _LOCK:
        st = config.load()
        for s in [s for s in liens(st) if s["machine"].get("id") == d.get("id")]:   # reliée de nouveau : l'ancien lien est remplacé
            providers.remove(st, s["id"])
        srv = providers.add(st, _propre(d.get("nom")), f"https://{ip}:{port}/pret/v1", "server", d["jeton"])
        srv["autoPick"] = True
        srv["machine"] = {"id": d.get("id"), "cert": pem, "port": port, "adresses": list(dict.fromkeys([ip, hote, *[str(a) for a in d.get("adresses") or []][:12]]))}
        config.save(st)
    relever(srv["id"])
    veiller()
    return srv["id"]


def delier(pid: str) -> None:
    st = config.load()
    s = next((s for s in liens(st) if s["id"] == pid), None)
    if not s:
        raise MachineError("Machine introuvable.")
    u = urlsplit(s["url"])
    try:       # la prévenir, si elle est là : son jeton devient inutile des deux côtés
        _appel("POST", u.hostname, u.port, "/pret/rompre", s["machine"]["cert"], providers.api_key(pid), 4.0)
    except (httpx.HTTPError, OSError, ValueError):
        pass
    st = config.load()
    providers.remove(st, pid); providers._apply_choice(st)
    config.save(st)
    ETAT.pop(pid, None)


def relever(pid: str) -> dict | None:
    """Demande des nouvelles à une machine reliée ; la cherche à ses autres adresses si elle a déménagé sur le réseau."""
    s = next((s for s in liens(config.load()) if s["id"] == pid), None)
    if not s:
        return None
    m, u, d, refus = s["machine"], urlsplit(s["url"]), None, None
    trouvee = u.hostname
    for h in dict.fromkeys([u.hostname, *m.get("adresses", [])]):
        try:
            ip = _privee(h)
            r = _appel("GET", ip, m["port"], "/pret/etat", m["cert"], providers.api_key(pid), 6.0)
            if r.status_code == 200:
                d, trouvee = r.json(), ip
                break
            refus = r.status_code
        except (httpx.HTTPError, OSError, ValueError, MachineError):
            continue
    if not isinstance(d, dict):
        ETAT[pid] = {"t": time.time(), "joignable": False, "refus": refus == 401, "libre": 0, "capacite": 0, "modele": None}
        providers.mark_down(pid, providers.error_text(s, refus, "") if refus else providers.error_text(s, None, "machine éteinte ou hors du réseau"), VEILLE_S * 2)
        return ETAT[pid]
    mod = d.get("modele") if isinstance(d.get("modele"), dict) and (d.get("modele") or {}).get("id") else None
    ETAT[pid] = {"t": time.time(), "joignable": True, "refus": False, "libre": int(d.get("libre") or 0), "capacite": int(d.get("capacite") or 1), "modele": mod and mod["id"]}
    providers.mark_up(pid)
    if mod and ETAT[pid]["libre"]:
        providers.mark_up(providers.rid(pid, str(mod["id"])))
    neuf = [{"id": str(mod["id"])[:120], "roles": [r for r in mod.get("roles") or [] if isinstance(r, str)][:6] or ["general"], "vision": bool(mod.get("vision")),
             "ctx": int(mod.get("ctx") or 8192), "enabled": True, **({"quality": float(mod["quality"])} if isinstance(mod.get("quality"), (int, float)) else {})}] if mod else []
    url, adresses = f"https://{trouvee}:{m['port']}/pret/v1", list(dict.fromkeys([trouvee, *[str(a) for a in d.get("adresses") or []], *m.get("adresses", [])]))[:16]
    if neuf != s.get("models") or url != s["url"] or set(adresses) != set(m.get("adresses", [])):
        with _LOCK:
            st = config.load()
            s = next((x for x in liens(st) if x["id"] == pid), None)
            if s:
                change = neuf != s.get("models")
                s.update(url=url, models=neuf, status={"state": "ok" if neuf else "error", "error": None if neuf else "Aucun modèle chargé sur cette machine.", "date": time.time()})
                s["machine"]["adresses"] = adresses
                if change:
                    providers._apply_choice(st)
                config.save(st)
    return ETAT[pid]


def veiller() -> None:
    """Un seul fil, qui ne tourne que s'il existe une machine reliée."""
    with _LOCK:
        if (_FIL and _FIL[0].is_alive()) or not liens(config.load()):
            return
        _FIL[:] = [threading.Thread(target=_veille, name="machines", daemon=True)]
        _FIL[0].start()


def _veille() -> None:
    while True:
        ids = [s["id"] for s in liens(config.load()) if s.get("enabled", True)]
        for pid in ids:
            try:
                relever(pid)
            except Exception:  # noqa: BLE001 - une machine capricieuse n'arrête pas la veille des autres
                ETAT.pop(pid, None)
        with _LOCK:
            if not liens(config.load()):
                _FIL.clear()
                return
        _REVEIL.wait(VEILLE_S); _REVEIL.clear()


# ── Répartition ───────────────────────────────────────────────────────────────
def _qualite(state: dict, mid: str) -> float:
    m = next((m for m in providers.all_models(state) if m["id"] == mid), None)
    return float(((m or {}).get("meta") or {}).get("quality") or providers.guess_quality(mid))


def libres(state: dict, permis: set | None = None, label: str | None = None, sauf: str | None = None, image: bool = False, minimum: float = 0) -> list[dict]:
    """Modèles des machines reliées qui ont une place maintenant, les plus rapides d'abord : [{"id", "libre"}]."""
    from . import gouvernance
    out = []
    for e in providers.entries(state, auto=True):
        s, x = providers.server(state, e["provider"]), ETAT.get(e["provider"]) or {}
        if not s.get("machine") or e["id"] == sauf or not x.get("libre") or time.time() - x["t"] > FRAIS_S or providers.is_down(e["provider"]) or providers.is_down(e["id"]):
            continue
        if (permis is not None and e["id"] not in permis) or (label and not gouvernance.modele_permis(state, label, e["id"])) or (image and not e["vision"]) or _qualite(state, e["id"]) < minimum:
            continue
        out.append({"id": e["id"], "libre": x["libre"], "tps": providers.metrics(state, e)["tps"]})
    return sorted(out, key=lambda o: -o["tps"])


def repartir(state: dict, cible: str | None, charge: str | None, permis: set, label: str | None, image: bool = False) -> str | None:
    """Autre machine pour cette demande, si celle prévue est occupée et qu'une autre, aussi capable, a une place. Sinon None."""
    if not cible or not liens(state):
        return None
    if providers.is_remote(cible):
        pid = providers.split(cible)[0]
        x = ETAT.get(pid)
        if not (providers.server(state, pid) or {}).get("machine") or not x or x.get("libre"):
            return None
    else:
        mot = taches.TACHES.moteur
        if not mot.occupe() or (cible == charge and not mot.excl and not mot.file and mot.used < mot._cap()):
            return None
    L = libres(state, permis, label, cible, image, _qualite(state, cible) - ECART_QUALITE)
    if not L:
        return None
    ETAT[providers.split(L[0]["id"])[0]]["libre"] -= 1      # deux demandes au même instant ne visent pas la même place
    _REVEIL.set()
    return L[0]["id"]


# ── Réglages → Machines ───────────────────────────────────────────────────────
def public() -> dict:
    d, st = _charger(), config.load()
    return {"nom": nom_machine(d), "preter": d["preter"], "reseau": _mon_certificat() is not None,
            "clients": [{k: c.get(k) for k in ("id", "nom", "ajoute", "vu", "demandes")} for c in d["clients"]],
            "liens": [{"id": s["id"], "nom": s["name"], "adresse": f"{urlsplit(s['url']).hostname}:{s['machine']['port']}", "auto": bool(s.get("autoPick")),
                       "modele": (s.get("models") or [{}])[0].get("id") if s.get("models") else None,
                       **{k: (ETAT.get(s["id"]) or {}).get(k) for k in ("joignable", "refus", "libre", "capacite")}} for s in liens(st)]}


async def _faire(fn, *a):
    try:
        return await asyncio.to_thread(fn, *a)
    except (MachineError, providers.ProviderError) as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/machines")
def lire():
    return public()


@router.put("/api/machines")
async def regler(req: Request):
    b = await _json(req)
    with _LOCK:
        d = _charger()
        if "nom" in b:
            d["nom"] = _propre(b["nom"]) if str(b["nom"]).strip() else ""
        if "preter" in b:
            d["preter"] = bool(b["preter"])
            if not d["preter"]:
                _CODE.clear()
        _garder(d)
    if "preter" in b:
        auth.audit("machine_pret", auth_web.current()["id"], None, actif=bool(b["preter"]))
    return public()


@router.post("/api/machines/code")
async def code():
    return await _faire(nouveau_code)


@router.post("/api/machines/lier")
async def relier(req: Request):
    b = await _json(req)
    pid = await _faire(lier, str(b.get("adresse") or ""), str(b.get("code") or ""))
    auth.audit("machine_empruntee", auth_web.current()["id"], None, provider=pid)
    threading.Thread(target=providers.measure_some, args=(pid,), daemon=True).start()
    return {**public(), "ajoute": pid}


@router.put("/api/machines/liens/{pid}")
async def regler_lien(pid: str, req: Request):
    b = await _json(req)
    st = config.load()
    s = next((s for s in liens(st) if s["id"] == pid), None)
    if not s:
        raise HTTPException(404, "Machine introuvable.")
    s["autoPick"] = bool(b.get("auto"))
    providers._apply_choice(st); config.save(st)
    return public()


@router.post("/api/machines/verifier")
async def verifier():
    await asyncio.gather(*(asyncio.to_thread(relever, s["id"]) for s in liens(config.load())))
    return public()


@router.delete("/api/machines/liens/{pid}")
async def retirer_lien(pid: str):
    await _faire(delier, pid)
    auth.audit("machine_deliee", auth_web.current()["id"], None, provider=pid)
    return public()


@router.delete("/api/machines/clients/{cid}")
def retirer_client(cid: str):
    if not _oublier(cid):
        raise HTTPException(404, "Machine introuvable.")
    auth.audit("machine_retiree", auth_web.current()["id"], None)
    return public()
