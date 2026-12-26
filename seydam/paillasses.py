"""Paillasses du laboratoire : expériences à manipuler sans code. L'interface les dessine et les calcule (ui/paillasses*.js) ;
ce fichier dit au modèle lesquelles existent, choisit celles qui vont avec une demande ou une leçon, et garde le cahier de chacun."""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
import uuid

from . import auth, fichiers
from .config import P

# id → (ce qu'on y fait, mots qui y mènent (débuts de mots, sans accent), réglages : nom → (min, max) ou choix ou None pour un texte)
CATALOGUE: dict[str, tuple[str, str, dict]] = {
    "equation": ("équilibrer une réaction chimique, bilan et masses", "equilibr reaction stoechiom chimique combustion reactif oxydored balanc", {"reaction": None, "masse": (0.1, 1000)}),
    "molaire": ("masse molaire et composition d'une formule", "molaire mole formule molecul", {"formule": None, "masse": (0.01, 1000)}),
    "periodique": ("tableau périodique", "periodique element atom electron configuration periodic", {}),
    "solution": ("préparer ou diluer une solution", "dilu dissou solution concentration molarit", {"mode": ("peser", "diluer"), "formule": None, "mere": (0.001, 20), "c": (0.0001, 10), "volume": (1, 2000)}),
    "titrage": ("dosage acide-base, courbe de pH", "titrage dosage acide base ph pka equivalence indicateur burette titration neutralis", {"acide": ("fort", "ethanoique", "fluor", "ammonium"), "ca": (0.001, 1), "va": (1, 100), "cb": (0.001, 1), "vb": (0, 100), "indicateur": ("btb", "phenol", "helian")}),
    "gaz": ("gaz parfait dans un piston", "gaz pression piston thermodynam boyle gas", {"n": (0.1, 5), "temp": (50, 1000), "volume": (5, 50)}),
    "molecule": ("dessiner et analyser une molécule", "molecul organique smiles structure liaison", {}),
    "spectro": ("spectrophotométrie : étalonnage et inconnu", "spectro absorbance beer lambert etalon calibration", {"etalons": None, "absorbance": (0, 3), "dilution": (1, 1000)}),
    "ccm": ("chromatographie sur plaque", "chromatograph ccm frontal separation", {"front": (1, 20), "taches": None}),
    "gel": ("électrophorèse d'un ADN coupé par une enzyme de restriction", "electrophorese gel restriction plasmide fragment ecori clonage", {"enzyme": ("EcoRI", "BamHI", "HindIII", "HaeIII", "AluI", "TaqI"), "forme": ("lineaire", "circulaire")}),
    "pcr": ("amplification PCR et cycle seuil", "pcr amplification polymerase amorce", {"copies": (1, 1000000), "efficacite": (50, 100), "cycles": (1, 45)}),
    "enzyme": ("cinétique de Michaelis-Menten, inhibiteurs", "enzym michaelis substrat inhibit cataly", {"vmax": (1, 500), "km": (0.1, 50), "s": (0, 100), "type": ("aucun", "competitif", "non")}),
    "culture": ("croissance d'une culture bactérienne", "bacteri culture microbio croissance exponentiel bacteria", {"n0": (1, 8), "doublement": (10, 240), "latence": (0, 10), "heures": (0, 48)}),
    "adn": ("ADN : brin complémentaire, ARN, protéine", "adn dna arn codon proteine transcription traduction nucleotid", {"sequence": None}),
    "genetique": ("croisement, échiquier de Punnett", "genetique punnett mendel allele heredit croisement genotype phenotype", {"a": None, "b": None}),
    "epidemie": ("épidémie, modèle SIR", "epidemi contagi virus vaccin sir immunite", {"r0": (0.5, 15), "duree": (1, 30), "immunes": (0, 95)}),
    "proies": ("proies et prédateurs, Lotka-Volterra", "proie predat ecosysteme lotka volterra population", {"proies": (1, 200), "predateurs": (1, 100)}),
    "projectile": ("tir d'un projectile", "projectile chute trajectoire parabol balistique cinematique vitesse portee", {"v0": (1, 100), "angle": (0, 90), "h": (0, 100), "g": ("9.81", "1.62", "3.71", "24.79"), "k": (0, 0.1)}),
    "ressort": ("masse et ressort, amortissement", "ressort oscill harmonique amorti raideur hooke spring", {"m": (0.1, 10), "k": (1, 200), "c": (0, 40), "x0": (-1, 1)}),
    "pendule": ("pendule simple, vraie période", "pendul oscill periode pesanteur", {"l": (0.1, 10), "angle": (1, 175)}),
    "lentille": ("lentille convergente, rayons et image", "lentille optique focale refraction image rayon lens", {"f": (2, 30), "d": (1, 80), "h": (1, 8)}),
    "circuit": ("résistances en série ou en dérivation, loi d'Ohm", "ohm resistance circuit electri tension courant serie derivation parallele", {"montage": ("serie", "derivation"), "u": (0.5, 48), "r1": (1, 1000), "r2": (1, 1000), "r3": (1, 1000)}),
    "condensateur": ("charge d'un condensateur, circuit RC", "condensateur capacit rc charge decharge", {"e": (0.5, 48), "r": (0.1, 1000), "c": (0.1, 5000)}),
    "ondes": ("superposer deux ondes, battements", "onde interference battement frequence superpos amplitude son wave", {"f1": (1, 40), "a1": (0, 2), "f2": (1, 40), "a2": (0, 2), "phase": (0, 360)}),
    "orbite": ("satellite en orbite", "orbit satellite gravitation kepler liberation planete astronom", {"altitude": (150, 36000), "vitesse": (0.5, 15)}),
    "radioactivite": ("décroissance radioactive et datation", "radioactiv demi-vie datation isotope carbone nucleaire decroissance", {"isotope": ("c14", "i131", "tc99", "u238", "cs137"), "reste": (0.1, 100)}),
    "incertitude": ("mesures répétées et incertitude", "incertitude mesure erreur ecart-type precision metrolog", {"mesures": None, "unite": None, "instrument": (0, 100)}),
    "fonction": ("étudier une fonction : courbe, tangente, dérivée, primitive", "fonction etude-de-fonction etude-d-une-fonction fonction-affine fonctions-affines fonctions-usuelles deriv integral primitive tangente courbe limite polynom racine analyse calculus derivative", {"f": None, "a": (-50, 50), "de": (-100, 100), "ax": (-100, 100)}),
    "matrice": ("matrices, systèmes linéaires", "matri determinant vecteur lineaire systeme inverse propre matrix", {"m": None, "b": None}),
    "hasard": ("lancer des dés, loi des grands nombres", "probabilit hasard lancer-de-des lancer-des-des lance-des-des aleatoire dice", {"des": (1, 10), "faces": (2, 20), "lancers": (10, 100000)}),
    "binomiale": ("loi binomiale", "binomial bernoulli probabilit succes", {"n": (1, 200), "p": (0, 1), "k": (0, 200)}),
    "tableau": ("analyser un tableau : résumé, corrélation, régression, test t", "statisti calculer-une-moyenne regression correlation moyenne mediane histogramme donnees student variance", {"donnees": None, "analyse": ("resume", "relation", "comparer")}),
    "apprentissage": ("entraîner une IA sur un tableau", "apprentissage-automatique machine-learning classif foret entrain predi supervis dataset", {"donnees": None}),
    "neurones": ("réseau de neurones à entraîner sur des points", "neurone neural reseau-de perceptron deep-learning gradient retropropag apprentissage-profond", {"caches": (1, 16), "pas": (0.01, 1), "figure": ("cercle", "croix", "spirale", "vide")}),
    "logique": ("table de vérité", "logique verite booleen algebre-de-boole porte xor", {"expr": None}),
    "bases": ("binaire, octal, hexadécimal", "binaire hexadecimal octal base-2 conversion bit", {"nombre": None, "base": ("2", "8", "10", "16")}),
    "tri": ("voir un algorithme de tri", "tri trier algorithm complexite bulles insertion quicksort", {"methode": ("bulles", "insertion", "selection", "rapide"), "n": (4, 60), "depart": ("hasard", "envers", "presque")}),
    "chiffre": ("chiffrer avec César ou Vigenère", "chiffr cryptograph cesar vigenere dechiffr", {"texte": None, "methode": ("cesar", "vigenere"), "decalage": (0, 25), "cle": None}),
    "linux": ("machine virtuelle : premiers pas dans un terminal Linux", "linux terminal shell bash ligne-de-commande chmod unix", {}),
    "reseau": ("deux machines virtuelles reliées : adresses, ports, pare-feu", "reseau-informatique reseaux-informatiques tcp ip port pare-feu firewall ping nmap iptables sous-reseau", {}),
    "intrusion": ("test d'intrusion légal sur une machine virtuelle d'exercice, puis réparation", "pentest intrusion ethical-hacking hacking vulnerabilit cybersecurite faille privilege", {}),
    "enquete": ("enquêter dans les journaux d'un serveur virtuel attaqué", "forensi journaux incident brute-force cyberattaque intrus soc", {}),
    "annuaire": ("vrai domaine compatible Active Directory : comptes, groupes, Kerberos", "active-directory annuaire kerberos ldap controleur-de-domaine samba", {})}
_VERROU = threading.RLock()
MAX_NOTES, MAX_NOTE = 500, 60_000


# Mots de tous les jours : ils comptent en plus d'un vrai mot du sujet, jamais seuls (« utilisation courante » n'est pas un circuit électrique)
FAIBLES = set("solution formule structure population image chute vitesse element configuration mesure erreur precision analyse limite fonction systeme moyenne donnees "
              "conversion propre inverse base port porte portee separation traduction transcription incident bit serie parallele courant tension resistance charge foret son "
              "wave base-2 culture croissance succes periode equilibr reaction liaison restriction fragment selection indicateur rayon amplitude classif entrain predi verite "
              "journaux samba lens spring sir acide logique tangente courbe liberation gas gaz pression".split()) - {"acide", "gaz", "pression", "reaction", "tangente"}


def _mots(t: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", str(t).lower()) if unicodedata.category(c) != "Mn")
    return " " + re.sub(r"[^a-z0-9]+", " ", t) + " "


def choisir(texte: str, n: int = 3) -> list[tuple[str, int]]:
    """Paillasses qui vont avec un texte, la meilleure d'abord → [(id, points)]. Un mot court doit être entier, un long peut continuer."""
    t, r = _mots(texte), []
    for k, (_quoi, mots, _r) in CATALOGUE.items():
        vus = [m for m in mots.split() if (f" {m.replace('-', ' ')}" + (" " if len(m) < 5 else "")) in t]
        if any(m not in FAIBLES for m in vus):
            r.append((k, len(vus)))
    return sorted(r, key=lambda x: -x[1])[:n]


def _fiche(k: str) -> str:
    quoi, _m, reglages = CATALOGUE[k]

    def un(n, v):
        return n if v is None else f"{n} {v[0]}-{v[1]}" if not isinstance(v[0], str) else f"{n} " + "|".join(v)
    return f"- {k} : {quoi}" + (" (" + ", ".join(un(n, v) for n, v in reglages.items()) + ")" if reglages else "")


def pour_modele(texte: str, lecon: bool = False) -> str:
    """Ce qu'on joint au dernier message : seulement les expériences qui vont avec lui, pour ne rien coûter aux autres demandes."""
    l = choisir(texte, 3)
    if not l:
        return ""
    k = l[0][0]
    return ("[Laboratoire : ces expériences se manipulent sans code. Pour en placer une, écris un bloc ```paillasse contenant un objet JSON avec id et, si utile, des réglages, par exemple "
            f'{{"id": "{k}"}}. Elle s\'affiche avec ses curseurs et ses résultats.\n' + "\n".join(_fiche(x) for x, _ in l) + "\n"
            + ("Place dans la leçon celle qui convient, juste après l'idée qu'elle montre, et dis en une phrase quoi faire varier et quoi observer." if lecon
               else "N'en place une que si la personne veut expérimenter, visualiser ou apprendre ; sinon ignore cette note.") + "]")


def bloc_manquant(titre: str, texte: str) -> str:
    """Leçon finie sans expérience alors qu'une convient nettement → le bloc à ajouter à la fin, sinon rien."""
    if "```paillasse" in texte:
        return ""
    par_titre = choisir(titre, 1)
    if not par_titre or not any(k == par_titre[0][0] for k, _ in choisir(texte, 4)):
        return ""
    return f'\n\n```paillasse\n{{"id": "{par_titre[0][0]}"}}\n```\n'


# ── Cahier de laboratoire ─────────────────────────────────────────────────────
def _fichier():
    return P.home / "cahier-labo.json"


def _lire() -> dict:
    try:
        d = fichiers.lire_json(_fichier())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _uid(owner: str | None) -> str:
    return owner or auth.legacy_owner() or "local"


def notes(owner: str | None) -> list[dict]:
    return sorted(_lire().get(_uid(owner), []), key=lambda n: -n["date"])


def noter(owner: str | None, b: dict) -> dict:
    if b.get("paillasse") not in CATALOGUE or not isinstance(b.get("valeurs"), dict):
        raise ValueError("Cette expérience n'existe pas.")
    n = {"id": uuid.uuid4().hex[:12], "paillasse": b["paillasse"], "date": time.time(), "note": str(b.get("note") or "")[:4000],
         "valeurs": {str(k)[:40]: v if isinstance(v, (int, float)) else str(v)[:40_000] for k, v in list(b["valeurs"].items())[:30]},
         "resultats": [[str(x[0])[:200], str(x[1])[:400]] for x in (b.get("resultats") if isinstance(b.get("resultats"), list) else [])[:30] if isinstance(x, list) and len(x) == 2]}
    if len(json.dumps(n)) > MAX_NOTE:
        raise ValueError("Cette expérience est trop volumineuse pour le cahier.")
    with _VERROU:
        d = _lire()
        d[_uid(owner)] = [n, *d.get(_uid(owner), [])][:MAX_NOTES]
        fichiers.ecrire(_fichier(), json.dumps(d, ensure_ascii=False))
    return n


def effacer(owner: str | None, i: str) -> None:
    with _VERROU:
        d = _lire()
        d[_uid(owner)] = [n for n in d.get(_uid(owner), []) if n["id"] != i]
        fichiers.ecrire(_fichier(), json.dumps(d, ensure_ascii=False))
