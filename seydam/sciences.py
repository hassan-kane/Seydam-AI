"""Grande base de connaissances scientifiques, installée par discipline.

Chaque discipline réunit des sources libres publiées par la bibliothèque Kiwix : encyclopédies par thème, cours
universitaires, manuels et questions-réponses de spécialistes. Deux niveaux : « essentiel » (compact, une bonne part en
français) et « complet » (tout l'essentiel, plus des sources volumineuses). Rien n'est téléchargé sans demande.
"""
from __future__ import annotations

import shutil

from . import knowledge

MB = 1024 ** 2
SE = "stackexchange.com_en_all"
# (nom Kiwix, variante, titre, langue, taille approchée en Mo)
DOMAINES: list[dict] = [
    {"id": "maths", "titre": "Mathématiques et statistiques", "texte": "Algèbre, analyse, géométrie, probabilités, démonstrations", "essentiel": [
        ("wikipedia_fr_mathematics", "nopic", "Mathématiques, par Wikipédia", "fr", 130),
        ("libretexts.org_en_math", "", "Cours de mathématiques (LibreTexts)", "en", 830),
        ("libretexts.org_en_stats", "", "Cours de statistiques (LibreTexts)", "en", 220),
        ("proofwiki_en_all", "nopic", "Démonstrations (ProofWiki)", "en", 60)], "complet": [
        ("wikipedia_en_mathematics", "nopic", "Mathematics, by Wikipedia", "en", 400),
        (f"stats.{SE}", "", "Statistiques et apprentissage : questions-réponses", "en", 1640),
        (f"math.{SE}", "", "Mathématiques : questions-réponses", "en", 7420)]},
    {"id": "physique", "titre": "Physique et astronomie", "texte": "Mécanique, électricité, ondes, quantique, relativité, astres", "essentiel": [
        ("wikipedia_fr_physics", "nopic", "Physique, par Wikipédia", "fr", 100),
        ("libretexts.org_en_phys", "", "Cours de physique (LibreTexts)", "en", 560),
        (f"astronomy.{SE}", "", "Astronomie : questions-réponses", "en", 200)], "complet": [
        ("wikipedia_en_physics", "nopic", "Physics, by Wikipedia", "en", 320),
        ("wikipedia_en_astronomy", "nopic", "Astronomy, by Wikipedia", "en", 580),
        (f"physics.{SE}", "", "Physique : questions-réponses", "en", 1840)]},
    {"id": "chimie", "titre": "Chimie", "texte": "Chimie générale, organique, analytique, matériaux", "essentiel": [
        ("wikipedia_fr_chemistry", "nopic", "Chimie, par Wikipédia", "fr", 40),
        ("wikipedia_en_chemistry", "nopic", "Chemistry, by Wikipedia", "en", 140),
        (f"chemistry.{SE}", "", "Chimie : questions-réponses", "en", 420)], "complet": [
        ("libretexts.org_en_chem", "", "Cours de chimie (LibreTexts)", "en", 2180)]},
    {"id": "svt", "titre": "Sciences de la vie et de la Terre", "texte": "Cellule, génétique, évolution, écologie, géologie, climat", "essentiel": [
        ("wikipedia_fr_molcell", "nopic", "Biologie moléculaire, par Wikipédia", "fr", 40),
        ("wikipedia_en_molcell", "nopic", "Molecular and Cell Biology, by Wikipedia", "en", 360),
        (f"biology.{SE}", "", "Biologie : questions-réponses", "en", 430),
        (f"earthscience.{SE}", "", "Sciences de la Terre : questions-réponses", "en", 130)], "complet": [
        ("libretexts.org_en_bio", "", "Cours de biologie (LibreTexts)", "en", 2240),
        ("libretexts.org_en_geo", "", "Cours de géosciences (LibreTexts)", "en", 1190)]},
    {"id": "informatique", "titre": "Informatique", "texte": "Algorithmes, architecture, réseaux, génie logiciel", "essentiel": [
        ("wikipedia_fr_computer", "nopic", "Informatique, par Wikipédia", "fr", 100),
        (f"cs.{SE}", "", "Science informatique : questions-réponses", "en", 280),
        (f"softwareengineering.{SE}", "", "Génie logiciel : questions-réponses", "en", 480),
        ("devdocs_en_python", "", "Documentation Python (DevDocs)", "en", 15)], "complet": [
        (f"cstheory.{SE}", "", "Informatique théorique : questions-réponses", "en", 70),
        ("superuser.com_en_all", "", "Super User (informatique)", "en", 3000),
        ("stackoverflow.com_en_all", "", "Stack Overflow (programmation)", "en", 75000)]},
    {"id": "ia", "titre": "Intelligence artificielle", "texte": "Apprentissage automatique, réseaux de neurones, données", "essentiel": [
        (f"ai.{SE}", "", "Intelligence artificielle : questions-réponses", "en", 100),
        (f"genai.{SE}", "", "IA générative : questions-réponses", "en", 10),
        (f"datascience.{SE}", "", "Science des données : questions-réponses", "en", 250)], "complet": [
        (f"stats.{SE}", "", "Statistiques et apprentissage : questions-réponses", "en", 1640)]},
    {"id": "ingenierie", "titre": "Ingénierie et électronique", "texte": "Mécanique, génie civil, électronique, réseaux", "essentiel": [
        ("libretexts.org_en_eng", "", "Cours d'ingénierie (LibreTexts)", "en", 680),
        (f"engineering.{SE}", "", "Ingénierie : questions-réponses", "en", 260)], "complet": [
        (f"electronics.{SE}", "", "Électronique : questions-réponses", "en", 4260)]},
    {"id": "sante", "titre": "Médecine et santé", "texte": "Anatomie, maladies, médicaments ; ne remplace pas un médecin", "essentiel": [
        ("wikipedia_fr_medicine", "nopic", "Encyclopédie médicale WikiMed", "fr", 320)], "complet": [
        ("libretexts.org_en_med", "", "Cours de médecine (LibreTexts)", "en", 1190)]},
    {"id": "cours", "titre": "Cours et manuels en français", "texte": "Wikilivres et Wikiversité, du collège à l'université", "essentiel": [
        ("wikibooks_fr_all", "nopic", "Wikilivres en français", "fr", 330),
        ("wikiversity_fr_all", "nopic", "Wikiversité en français", "fr", 110)], "complet": [
        ("wikibooks_en_all", "nopic", "Wikibooks in English", "en", 3540)]},
]
NIVEAUX = ("essentiel", "complet")


def _sources(d: dict, niveau: str) -> list[dict]:
    lignes = d["essentiel"] + (d["complet"] if niveau == "complet" else [])
    return [{"name": n, "flavour": f, "title": t, "lang": l, "approx": mo * MB} for n, f, t, l, mo in lignes]


def domaine_de(paquet: dict) -> str | None:
    """Discipline d'un paquet installé (pour le dire au modèle et classer les réponses)."""
    nom = paquet.get("name") or ""
    return next((d["titre"] for d in DOMAINES if any(s["name"] == nom for s in _sources(d, "complet"))), None)


def _installes() -> set[str]:
    return {p.get("name") or "" for p in knowledge.packages() if not p["missing"]}


def manquants(ids: list[str], niveau: str = "essentiel") -> list[dict]:
    """Sources à télécharger, sans doublon entre disciplines, de la plus petite à la plus grosse (vite utile)."""
    if niveau not in NIVEAUX or not ids or any(i not in {d["id"] for d in DOMAINES} for i in ids):
        raise knowledge.KnowledgeError("Discipline inconnue.")
    la, vus = _installes(), {}
    for d in DOMAINES:
        if d["id"] in ids:
            for s in _sources(d, niveau):
                if s["name"] not in la:
                    vus.setdefault(s["name"], s)
    return sorted(vus.values(), key=lambda s: s["approx"])


def vue() -> list[dict]:
    la, out = _installes(), []
    for d in DOMAINES:
        n = {}
        for niveau in NIVEAUX:
            src = _sources(d, niveau)
            n[niveau] = {"total": len(src), "installes": sum(s["name"] in la for s in src), "reste": sum(s["approx"] for s in src if s["name"] not in la)}
        out.append({"id": d["id"], "titre": d["titre"], "texte": d["texte"], "niveaux": n,
                    "sources": [{"titre": s["title"], "lang": s["lang"], "taille": s["approx"], "installe": s["name"] in la} for s in _sources(d, "complet")]})
    return out


def verifier_place(sources: list[dict]) -> None:
    dossier = knowledge.zim_dir()
    while not dossier.exists():
        dossier = dossier.parent
    besoin, libre = sum(s["approx"] for s in sources) * 1.15 + 2048 * MB, shutil.disk_usage(dossier).free
    if besoin > libre:
        raise knowledge.KnowledgeError(f"Pas assez de place sur le disque : {besoin / 1024 ** 3:.0f} Go nécessaires, {libre / 1024 ** 3:.0f} Go libres.")


def installer(sources: list[dict], progress, cancel, owner: str | None = None) -> list[str]:
    """Télécharge les sources l'une après l'autre. Une source en échec n'arrête pas les autres ; renvoie les échecs."""
    total, fait, rates = sum(s["approx"] for s in sources), 0, []
    for i, s in enumerate(sources, 1):
        def suivi(p, base=fait, rang=i, titre=s["title"]):
            progress({**p, "label": f"{rang}/{len(sources)} · {titre}" if p["label"] != "Vérification" else p["label"], "done": min(base + p["done"], total), "total": total})
        try:
            knowledge.download({k: s[k] for k in ("name", "flavour", "title", "lang")}, suivi, cancel, owner)
            knowledge.indexer_manquants()       # chaque source sert dès qu'elle est là, sans attendre les suivantes
        except knowledge.KnowledgeError as e:
            if cancel is not None and cancel.is_set():
                raise
            rates.append(f"{s['title']} : {e}")
        fait += s["approx"]
    return rates
