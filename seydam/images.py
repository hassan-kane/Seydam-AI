"""Création et retouche d'images sur cette machine (espace « Image et vidéo » du Studio, et outil des conversations).

Moteur : stable-diffusion.cpp (MIT), binaires officiels, versions et sommes SHA-256 figées ici. Modèle : FLUX.2 klein 4B
(Apache-2.0), avec Qwen3 4B pour lire la description (Apache-2.0). Il crée une image à partir d'un texte, et sait en
modifier une existante. Tout est facultatif, téléchargé seulement à la demande, et rien ne quitte la machine.

- Le moteur est un second processus, démarré à la première image et arrêté après quelques minutes sans demande. Il rend la
  mémoire graphique entre deux images, et se contente de ce que le modèle de discussion lui laisse (plus lent, sans l'arrêter).
- Une image à la fois ; les demandes suivantes attendent leur tour.
- La galerie appartient à chaque compte : <données>/images/<id>/image.png et meta.json.
"""
from __future__ import annotations

import base64
import json
import re
import secrets
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

import httpx

from . import platforms
from .config import P, load
from .util import download, info, warn

VERSION = "master-1300-43c763e"
SOURCE = f"https://github.com/leejet/stable-diffusion.cpp/releases/download/{VERSION}/"
BINAIRES = {  # Vulkan : la même version pour les cartes NVIDIA, AMD et Intel ; Metal sur Mac
    ("windows", "x64"): ("sd-master-43c763e-bin-win-vulkan-x64.zip", "cf6b9b5a947d8f718fa1a1473ebadcc82658d300082cb5eceb071ca72f06d3a5"),
    ("linux", "x64"): ("sd-master-43c763e-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip", "ef01d5a1198d1a4cf838edfb9bf5eadf7d172887b363b750658b407f10f6b5c0"),
    ("macos", "arm64"): ("sd-master-43c763e-bin-Darwin-macOS-26.7.3-arm64.zip", "17b1414e04cbf4de047200d71b1163440ac5cb8cb71a8537896975a23f0c680d"),
}
HF = "https://huggingface.co/"
MODELE = "FLUX.2 klein 4B"
FICHIERS = {  # rôle : (adresse, version figée, fichier, octets, somme)
    "diffusion": ("leejet/FLUX.2-klein-4B-GGUF", "3b1f5a9dc3abb32238b053aeb3d823c30afdacbd", "flux-2-klein-4b-Q8_0.gguf", 4300629440,
                  "0bba6951258ec8f92d51114a8fa13e66828297bfff58a738f52729b3ef66fa28"),
    "texte": ("unsloth/Qwen3-4B-GGUF", "22c9fc8a8c7700b76a1789366280a6a5a1ad1120", "Qwen3-4B-Q4_K_M.gguf", 2497281312,
              "f6f851777709861056efcdad3af01da38b31223a3ba26e61a4f8bf3a2195813a"),
    "vae": ("black-forest-labs/FLUX.2-klein-4B", "e7b7dc27f91deacad38e78976d1f2b499d76a294", "vae/diffusion_pytorch_model.safetensors", 168120878,
            "ca70d2202afe6415bdbcb8793ba8cd99fd159cfe6192381504d6c4d3036e0f04"),
}
PORT = 8097
REPOS_S = 300              # sans demande pendant ce temps, le moteur s'arrête
RAM_MIN = 12 * 1024 ** 3
ETAPES = 4                 # modèle distillé : quatre passes suffisent
FORMATS = {"carre": (1024, 1024), "paysage": (1280, 832), "portrait": (832, 1280), "large": (1344, 768), "haut": (768, 1344)}
PROMPT_MAX = 4000
REFS_MAX = 3
ID = re.compile(r"^[a-f0-9]{12}$")

_proc: subprocess.Popen | None = None
_cle = ""
_vu = 0.0
_verrou = threading.RLock()          # démarrage et arrêt
_tour = threading.Lock()             # une image à la fois
TRAVAUX: dict[str, dict] = {}


class ImageError(Exception):
    """Message montré tel quel à la personne (reconnu par errors.MESSAGES)."""


# ── Installation ─────────────────────────────────────────────────────────────
def binaire() -> tuple[str, str] | None:
    return BINAIRES.get((platforms.os_name(), platforms.norm_arch()))


def dossier_moteur() -> Path:
    return P.home / "engine-images" / VERSION


def dossier_modele() -> Path:
    return P.models / "images" / "flux2-klein-4b"


def chemins() -> dict[str, Path]:
    return {r: dossier_modele() / Path(f[2]).name for r, f in FICHIERS.items()}


def serveur() -> Path | None:
    nom = "sd-server.exe" if platforms.os_name() == "windows" else "sd-server"
    return next((p for p in dossier_moteur().rglob(nom)), None) if dossier_moteur().is_dir() else None


def installee() -> bool:
    return bool(serveur()) and all(p.exists() for p in chemins().values())


def taille() -> int:
    """Octets encore à télécharger."""
    return sum(f[3] for r, f in FICHIERS.items() if not chemins()[r].exists())


def impossible(st: dict | None = None) -> str | None:
    """Pourquoi cette machine ne peut pas créer d'images (None : elle le peut)."""
    if not binaire():
        return "La création d'images n'existe pas encore pour ce système."
    hw = (st or load()).get("hardware") or {}
    ram = (hw.get("ram") or {}).get("total") if isinstance(hw.get("ram"), dict) else hw.get("ram")
    if isinstance(ram, (int, float)) and 0 < ram < RAM_MIN:
        return "La création d'images demande au moins 12 Go de mémoire."
    return None


def lente(st: dict | None = None) -> bool:
    """Sans carte graphique dédiée (ou puce Apple), une image prend plusieurs minutes : la personne est prévenue avant de télécharger."""
    if platforms.os_name() == "macos":
        return False
    gpus = ((st or load()).get("hardware") or {}).get("gpus") or []
    return max((g.get("vram") or 0 for g in gpus if not g.get("integrated")), default=0) < 5 * 1000 ** 3


def installer(on_progress=None) -> None:
    from .engine import _extract, verify_sha256
    if (why := impossible()):
        raise ImageError(why)
    if not serveur():
        nom, sha = binaire()
        f = download(SOURCE + nom, P.downloads / nom, "Moteur d'images", on_progress)
        verify_sha256(f, sha)
        dossier_moteur().mkdir(parents=True, exist_ok=True)
        _extract(f, dossier_moteur())
        f.unlink(missing_ok=True)
        if not serveur():
            raise ImageError("Le moteur d'images téléchargé est incomplet : réessaie.")
        if platforms.os_name() != "windows":
            for x in dossier_moteur().rglob("*"):
                if x.is_file() and (x.name.startswith("sd-") or x.suffix in (".so", ".dylib")):
                    x.chmod(x.stat().st_mode | 0o755)
    for role, (depot, rev, nom, _o, sha) in FICHIERS.items():
        p = chemins()[role]
        if not p.exists():
            download(f"{HF}{depot}/resolve/{rev}/{nom}", p, MODELE, on_progress)
            verify_sha256(p, sha)


def retirer() -> None:
    """Moteur et modèle effacés ; les images créées restent."""
    arreter()
    shutil.rmtree(dossier_moteur(), ignore_errors=True)
    shutil.rmtree(dossier_modele(), ignore_errors=True)


# ── Processus ────────────────────────────────────────────────────────────────
def active() -> bool:
    return bool(_proc and _proc.poll() is None)


def arreter() -> None:
    global _proc
    from .engine import stop
    with _verrou:
        p, _proc = _proc, None
        stop(p)


def _veille(p: subprocess.Popen) -> None:
    while _proc is p and p.poll() is None:
        time.sleep(5)
        if time.time() - _vu > REPOS_S and not _tour.locked():
            arreter()


def _commande(cle: Path) -> list[str]:
    c = chemins()
    return [str(serveur()), "--listen-ip", "127.0.0.1", "--listen-port", str(PORT), "--api-key-file", str(cle), "--no-media-view",
            "--diffusion-model", str(c["diffusion"]), "--llm", str(c["texte"]), "--vae", str(c["vae"]),
            "--max-vram", "-0.5", "--attn-type", "flash", "--weight-residency-ttl", "20",
            "--dgl-dir", str(dossier_moteur() / "vide"), "--output-dir", str(dossier_moteur() / "vide")]


def _base() -> str:
    return f"http://127.0.0.1:{PORT}"


def _entetes() -> dict:
    return {"Authorization": f"Bearer {_cle}"}


def demarrer() -> None:
    global _proc, _cle, _vu
    from .util import spawn
    with _verrou:
        _vu = time.time()
        if active():
            return
        if not installee():
            raise ImageError("La création d'images n'est pas installée.")
        _cle = secrets.token_hex(24)
        cle, log = dossier_moteur() / "cle.txt", P.logs / "images.log"
        cle.write_text(_cle, encoding="ascii")
        (dossier_moteur() / "vide").mkdir(exist_ok=True)
        log.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        try:
            with open(log, "w", encoding="utf-8", errors="replace") as f:
                _proc = spawn(_commande(cle), cwd=str(serveur().parent), stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            while time.time() - t0 < 60:
                if _proc.poll() is not None:
                    break
                try:
                    if httpx.get(_base() + "/sdcpp/v1/capabilities", headers=_entetes(), timeout=3).status_code < 500:
                        info(f"Moteur d'images prêt en {time.time() - t0:.1f} s")
                        threading.Thread(target=_veille, args=(_proc,), daemon=True).start()
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
        except OSError as e:  # exécutable refusé par le système : Seydam ne touche jamais à ces protections
            warn(f"Moteur d'images : {e}")
            raise ImageError("Le système a refusé de lancer le moteur d'images.") from e
        finally:
            cle.unlink(missing_ok=True)
        arreter()
        raise ImageError("Le moteur d'images n'a pas pu démarrer.")


# ── Création ─────────────────────────────────────────────────────────────────
def dimensions(fmt: str | None, ref: bytes | None = None) -> tuple[int, int]:
    """Format demandé, sinon les proportions de l'image à retoucher (multiples de 16, environ un million de points)."""
    if fmt in FORMATS:
        return FORMATS[fmt]
    if ref:
        import io

        from PIL import Image
        w, h = Image.open(io.BytesIO(ref)).size
        r = min(max(w / max(h, 1), 0.5), 2.0)
        return round((1024 * 1024 * r) ** 0.5 / 16) * 16, round((1024 * 1024 / r) ** 0.5 / 16) * 16
    return FORMATS["carre"]


def preparer(data: bytes, cote: int = 1536) -> bytes:
    """Image de la personne → PNG lisible par le moteur, réduite, orientée, sans ses métadonnées (lieu, appareil…)."""
    import io

    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > 80_000_000:
            raise ImageError("Image trop grande.")
        im = ImageOps.exif_transpose(im).convert("RGB")
    except ImageError:
        raise
    except Exception as e:  # noqa: BLE001 - Pillow lève des erreurs de toutes sortes sur un fichier abîmé
        raise ImageError("Image illisible.") from e
    im.thumbnail((cote, cote))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def generer(prompt: str, taille_px: tuple[int, int], refs: list[bytes] | None = None, seed: int | None = None, suivi=None, arret=None) -> tuple[bytes, int]:
    """Une image (PNG) et sa graine. `suivi(étape, fait, total)` à chaque avancée ; `arret()` vrai : annulée."""
    global _vu
    prompt = (prompt or "").strip()
    if not prompt:
        raise ImageError("Décris l'image à créer.")
    seed = secrets.randbelow(2 ** 31) if seed is None else int(seed) % 2 ** 31
    corps = {"prompt": prompt[:PROMPT_MAX], "width": taille_px[0], "height": taille_px[1], "seed": seed, "batch_count": 1, "embed_image_metadata": False,
             "sample_params": {"sample_steps": ETAPES, "guidance": {"txt_cfg": 1.0}}, "output_format": "png",
             "ref_images": [base64.b64encode(r).decode() for r in (refs or [])[:REFS_MAX]]}
    suivi = suivi or (lambda *_: None)
    suivi("attente", 0, 0)
    while not _tour.acquire(timeout=0.5):
        if arret and arret():
            raise ImageError("Création annulée.")
    try:
        suivi("demarrage", 0, 0)
        demarrer()
        with httpx.Client(base_url=_base(), headers=_entetes(), timeout=30) as c:
            r = c.post("/sdcpp/v1/img_gen", json=corps)
            if r.status_code >= 400:
                warn(f"Moteur d'images : HTTP {r.status_code} {r.text[:300]}")
                raise ImageError("Le moteur d'images a refusé la demande.")
            jid, annule = r.json()["id"], False
            while True:
                j = c.get(f"/sdcpp/v1/jobs/{jid}").json()
                _vu = time.time()
                if j["status"] == "completed":
                    return base64.b64decode(j["result"]["images"][0]["b64_json"]), seed
                if j["status"] == "cancelled":
                    raise ImageError("Création annulée.")
                if j["status"] == "failed":
                    warn(f"Moteur d'images : {(j.get('error') or {}).get('message')}")
                    raise ImageError("L'image n'a pas pu être créée (mémoire insuffisante, ou demande refusée par le moteur).")
                p = j.get("progress") or {}
                suivi(p.get("stage") or "attente", p.get("completed") or 0, p.get("total") or 0)
                if arret and arret() and not annule:
                    annule = True
                    c.post(f"/sdcpp/v1/jobs/{jid}/cancel")
                time.sleep(0.3)
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        warn(f"Moteur d'images : {type(e).__name__} {e}")
        arreter()
        raise ImageError("Le moteur d'images s'est arrêté pendant la création : réessaie.") from e
    finally:
        _vu = time.time()
        _tour.release()


# ── Galerie ──────────────────────────────────────────────────────────────────
def galerie() -> Path:
    return P.home / "images"


def _meta(d: Path) -> dict | None:
    try:
        m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        return {**m, "id": d.name} if isinstance(m, dict) else None
    except (OSError, ValueError):
        return None


def enregistrer(data: bytes, proprio: str | None, **meta) -> dict:
    import io

    from PIL import Image
    d = galerie() / uuid.uuid4().hex[:12]
    d.mkdir(parents=True)
    im = Image.open(io.BytesIO(data))
    (d / "image.png").write_bytes(data)
    v = im.convert("RGB")
    v.thumbnail((512, 512))
    v.save(d / "vignette.jpg", quality=84)
    m = {"owner": proprio, "created": time.time(), "w": im.width, "h": im.height, **meta}
    (d / "meta.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    return {**m, "id": d.name}


def lister(proprio: str | None) -> list[dict]:
    ms = [_meta(d) for d in (galerie().iterdir() if galerie().is_dir() else []) if ID.match(d.name)]
    return sorted((m for m in ms if m and m.get("owner") == proprio), key=lambda m: -m.get("created", 0))


def trouver(iid: str, proprio: str | None) -> tuple[Path, dict]:
    d = galerie() / iid if isinstance(iid, str) and ID.match(iid) else None
    m = _meta(d) if d else None
    if not m or m.get("owner") != proprio:
        raise LookupError("Image introuvable.")
    return d, m


def supprimer(iid: str, proprio: str | None) -> None:
    d, _ = trouver(iid, proprio)
    shutil.rmtree(d, ignore_errors=True)


# ── Travaux suivis par l'interface ───────────────────────────────────────────
def lancer(prompt: str, fmt: str | None, sources: list[tuple[str, bytes]], n: int, proprio: str | None, seed: int | None = None, demande: str = "") -> dict:
    """Crée n images en arrière-plan ; chacune entre dans la galerie dès qu'elle est prête."""
    for k in [k for k, t in TRAVAUX.items() if t["etat"] != "encours" and time.time() - t["debut"] > 900]:
        TRAVAUX.pop(k, None)
    if sum(1 for t in TRAVAUX.values() if t["etat"] == "encours" and t["owner"] == proprio) >= 3:
        raise ImageError("Trois créations sont déjà en cours : attends la fin de l'une d'elles.")
    t = {"id": uuid.uuid4().hex[:12], "owner": proprio, "prompt": demande or prompt, "etat": "encours", "etape": "attente", "fait": 0, "total": 0, "n": n,
         "images": [], "erreur": None, "debut": time.time(), "arret": False}
    TRAVAUX[t["id"]] = t

    def travail():
        try:
            refs = [preparer(b) for _, b in sources[:REFS_MAX]]
            px = dimensions(fmt, refs[0] if refs else None)
            for i in range(n):
                if t["arret"]:
                    raise ImageError("Création annulée.")
                data, s = generer(prompt, px, refs, None if seed is None else seed + i, lambda e, f, tt: t.update(etape=e, fait=f, total=tt), lambda: t["arret"])
                t["images"].append(enregistrer(data, proprio, demande=demande or prompt, prompt=prompt, seed=s, modele=MODELE, format=fmt, sources=[x for x, _ in sources if x]))
            t["etat"] = "fini"
        except ImageError as e:
            t.update(etat="annule" if t["arret"] else "erreur", erreur=str(e))
        except Exception as e:  # noqa: BLE001 - jamais un travail bloqué « en cours »
            warn(f"Création d'images : {type(e).__name__} {e}")
            t.update(etat="erreur", erreur="L'image n'a pas pu être créée (mémoire insuffisante, ou demande refusée par le moteur).")
        t["duree"] = round(time.time() - t["debut"], 1)
    threading.Thread(target=travail, daemon=True).start()
    return t


# ── Description précisée par le modèle de discussion ─────────────────────────
CONSIGNE = (
    "You write prompts for an image model. Rewrite the user's request as one precise English prompt: subject first, then setting, light, style, framing. "
    "Keep every detail and the exact wording, in its original language, of any text that must appear in the picture (in quotes). "
    "Add only what helps to picture the scene; never add people, brands or text that were not asked for. At most 90 words. Output the prompt only.")
CONSIGNE_RETOUCHE = (
    "You write instructions for an image editing model. Rewrite the user's request as one short, precise English instruction: what changes, then what must stay "
    "identical. Keep the exact wording, in its original language, of any text that must appear (in quotes). At most 60 words. Output the instruction only.")


async def preciser(rt: dict, demande: str, retouche: bool) -> str | None:
    """La demande, traduite et précisée. None si le modèle ne répond pas ou n'en a pas le droit : la demande sert telle quelle."""
    from . import gouvernance, providers
    from .agent import strip_think
    corps = {"messages": [{"role": "system", "content": CONSIGNE_RETOUCHE if retouche else CONSIGNE}, {"role": "user", "content": demande[:PROMPT_MAX]}],
             "max_tokens": 400, "temperature": 0.4, "chat_template_kwargs": {"enable_thinking": False}}
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            for _ in providers.EFFORTS:
                url, entetes, envoi = providers.request(rt, corps, reflexion=False)
                r = await c.post(url, json=envoi, headers=entetes)
                if not providers.effort_refuse(rt, envoi, r.status_code):
                    break
        t = strip_think(gouvernance.reinjecter(r.json()["choices"][0]["message"]["content"], rt)).strip().strip('"«»`').strip()
        return t[:PROMPT_MAX] or None
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError, AttributeError, providers.ProviderError):
        return None


# ── Outil des conversations ──────────────────────────────────────────────────
NOM = "creer_image"


def outil(noms: list[str], dossier: bool) -> dict:
    """`noms` : images de la conversation qu'on peut modifier ; `dossier` : un dossier de travail est ouvert."""
    props = {"description": {"type": "string", "description": "en anglais, précise : sujet, décor, lumière, style, cadrage ; un texte à écrire dans l'image reste entre guillemets, dans sa langue"},
             "format": {"type": "string", "enum": list(FORMATS)}}
    if noms:
        props["a_partir_de"] = {"type": "string", "enum": noms[-8:], "description": "image existante à modifier ; description dit alors ce qui change et ce qui reste"}
    if dossier:
        props["chemin"] = {"type": "string", "description": "fichier .png du dossier de travail où l'enregistrer, ex. images/accueil.png"}
    return {"type": "function", "function": {
        "name": NOM, "description": "Crée une image (photo, illustration, fond, icône…) ou en modifie une, sur cette machine. Seulement si l'utilisateur veut une "
                                    "image, ou si le projet en a besoin. Pas pour un graphique de données ni un schéma.",
        "parameters": {"type": "object", "properties": props, "required": ["description"]}}}
