"""Outil de traduction de l'interface : extrait les phrases à traduire et contrôle les catalogues (seydam/ui/locales/*.json).

    python tests/i18n_tool.py          # état : clés manquantes par langue, clés du code absentes de fr.json
    python tests/i18n_tool.py sync     # ajoute à fr.json les nouvelles phrases trouvées dans le code (valeur = la phrase)

Sources des phrases (le français sert de clé) :
- appels tr('…') et nt('…') à argument littéral dans seydam/ui/*.js ;
- textes et attributs title / placeholder / aria-label / alt des pages index.html et login.html (hors data-i18n-skip) ;
- messages du serveur à code stable : seydam/errors.py MESSAGES → clé « error.<code> » (valeur : le gabarit français) ;
- textes renvoyés par le serveur et traduits à l'affichage (étapes et types du Studio, paliers de la machine…) : server_strings().
Pluriels : PLURALS donne la forme française {one, other} ; chaque langue fournit les formes de Intl.PluralRules (one, other, many…).
"""
from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "seydam" / "ui"
LOCALES = UI / "locales"
PAGES = ("index.html", "login.html")
JS_SKIP = {"xterm.js", "codemirror.js", "mermaid.js", "i18n.js"}
NO_TRANSLATE = {"Seydam AI", "by Seydam Group", "GPU", "tok/s", "Web", "Terminal", "Studio"}  # marque, unités, mots identiques partout
ATTRS = ("title", "placeholder", "aria-label", "alt")
VAR = re.compile(r"\{(\w+)\}")
TR_CALL = re.compile(r"""\b(?:tr|nt)\(\s*(?:'((?:\\.|[^'\\])*)'|"((?:\\.|[^"\\])*)"|`((?:\\.|[^`\\$])*)`)\s*[,)]""")
sys.path.insert(0, str(ROOT))

# Phrases à variable numérique {n} : formes française (0 et 1 au singulier).
PLURALS = {
    "{n} étapes": {"one": "{n} étape", "other": "{n} étapes"},
    "{n} fichiers touchés": {"one": "{n} fichier touché", "other": "{n} fichiers touchés"},
    "tes documents · {n} fichiers": {"one": "tes documents · {n} fichier", "other": "tes documents · {n} fichiers"},
    "hors ligne · {n} paquets": {"one": "hors ligne · {n} paquet", "other": "hors ligne · {n} paquets"},
    "{n} fichiers": {"one": "{n} fichier", "other": "{n} fichiers"},
    "{n} passages": {"one": "{n} passage", "other": "{n} passages"},
    "{n} couches GPU": {"one": "{n} couche GPU", "other": "{n} couches GPU"},
    "{n} couches d'experts en RAM": {"one": "{n} couche d'experts en RAM", "other": "{n} couches d'experts en RAM"},
    "{n} tokens": {"one": "{n} token", "other": "{n} tokens"},
    "{file} : {n} passages indexés": {"one": "{file} : {n} passage indexé", "other": "{file} : {n} passages indexés"},
    "{n} cœurs": {"one": "{n} cœur", "other": "{n} cœurs"},
    "GPU + {n} couches d'experts en RAM": {"one": "GPU + {n} couche d'experts en RAM", "other": "GPU + {n} couches d'experts en RAM"},
    "{n} codes de secours restants": {"one": "{n} code de secours restant", "other": "{n} codes de secours restants"},
    "{n} clés d'accès": {"one": "{n} clé d'accès", "other": "{n} clés d'accès"},
    "valable {n} jours": {"one": "valable {n} jour", "other": "valable {n} jours"},
    "{n} outils": {"one": "{n} outil", "other": "{n} outils"},
    "{n} serveurs importés": {"one": "{n} serveur importé", "other": "{n} serveurs importés"},
    "{n} exemples": {"one": "{n} exemple", "other": "{n} exemples"},
    "{n} tests": {"one": "{n} test", "other": "{n} tests"},
    "{n} corrections": {"one": "{n} correction", "other": "{n} corrections"},
    "{n} sources": {"one": "{n} source", "other": "{n} sources"},
    "{n} articles": {"one": "{n} article", "other": "{n} articles"},
    "{n} compétences": {"one": "{n} compétence", "other": "{n} compétences"},
    "{n} collections": {"one": "{n} collection", "other": "{n} collections"},
    "{n} outils connectés": {"one": "{n} outil connecté", "other": "{n} outils connectés"},
    "{n} paquets": {"one": "{n} paquet", "other": "{n} paquets"},
    "{n} terminaux trouvés.": {"one": "{n} terminal trouvé.", "other": "{n} terminaux trouvés."},
    "{n} modèles proposés": {"one": "{n} modèle proposé", "other": "{n} modèles proposés"},
    "{n} annoncés": {"one": "{n} annoncé", "other": "{n} annoncés"},
    "{n} modèles installés · Réglages → Modèles": {"one": "{n} modèle installé · Réglages → Modèles", "other": "{n} modèles installés · Réglages → Modèles"},
    "{n} modèles trouvés": {"one": "{n} modèle trouvé", "other": "{n} modèles trouvés"},
    "{n} cadres": {"one": "{n} cadre", "other": "{n} cadres"},
    "{n} éléments": {"one": "{n} élément", "other": "{n} éléments"},
    "Page importée : {n} éléments modifiables.": {"one": "Page importée : {n} élément modifiable.", "other": "Page importée : {n} éléments modifiables."},
    "{n} membres": {"one": "{n} membre", "other": "{n} membres"},
    "{n} permissions": {"one": "{n} permission", "other": "{n} permissions"},
    "{n} permissions ajoutées": {"one": "{n} permission ajoutée", "other": "{n} permissions ajoutées"},
    "{n} modèles autorisés": {"one": "{n} modèle autorisé", "other": "{n} modèles autorisés"},
    "{n} évènements affichés": {"one": "{n} évènement affiché", "other": "{n} évènements affichés"},
    "{n} critiques": {"one": "{n} critique", "other": "{n} critiques"},
    "{n} nouveaux points": {"one": "{n} nouveau point", "other": "{n} nouveaux points"},
    "{n} points résolus": {"one": "{n} point résolu", "other": "{n} points résolus"},
    "Annuaire joignable : {n} clés de signature, PKCE {pkce}.": {"one": "Annuaire joignable : {n} clé de signature, PKCE {pkce}.", "other": "Annuaire joignable : {n} clés de signature, PKCE {pkce}."},
}


def _unescape_js(s: str) -> str:
    return re.sub(r"\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", lambda m: chr(int(m.group(1)[1:], 16)) if m.group(1)[0] in "ux" and len(m.group(1)) > 1
                  else {"n": "\n", "t": "\t", "r": "\r"}.get(m.group(1), m.group(1)), s)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def js_keys() -> dict[str, str]:
    """phrase → premier fichier où elle apparaît."""
    out: dict[str, str] = {}
    for f in sorted(UI.glob("*.js")):
        if f.name in JS_SKIP:
            continue
        for m in TR_CALL.finditer(f.read_text(encoding="utf-8")):
            k = _unescape_js(next(g for g in m.groups() if g is not None))
            out.setdefault(k, f.name)
    return out


class _Static(HTMLParser):
    SKIP_TAGS = {"script", "style", "textarea", "code", "pre"}
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.keys: list[str] = []
        self.stack: list[tuple[str, bool]] = []  # (balise, zone ignorée)

    def _skipping(self) -> bool:
        return any(s for _, s in self.stack)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        inside = self._skipping()
        here = "data-i18n-skip" in a or tag in ("script", "style")
        if not inside and not here:
            self.keys += [norm(a[k]) for k in ATTRS if a.get(k)]  # attributs : traduits aussi sur textarea, code, pre
        if tag not in self.VOID:
            self.stack.append((tag, here or tag in self.SKIP_TAGS))

    def handle_startendtag(self, tag, attrs):
        a = dict(attrs)
        if not self._skipping() and "data-i18n-skip" not in a:
            self.keys += [norm(a[k]) for k in ATTRS if a.get(k)]

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if not self._skipping() and norm(data):
            self.keys.append(norm(data))


def html_keys() -> dict[str, str]:
    out: dict[str, str] = {}
    for name in PAGES:
        p = _Static()
        p.feed((UI / name).read_text(encoding="utf-8"))
        for k in p.keys:
            if re.search(r"[^\W\d_]", k) and k not in NO_TRANSLATE:
                out.setdefault(k, name)
    return out


def server_codes() -> dict[str, str]:
    """« error.<code> » → gabarit français (seydam/errors.py)."""
    from seydam import errors
    return {"error." + c: t for c, t in errors.MESSAGES.items()}


def server_strings() -> list[str]:
    """Textes français envoyés tels quels par le serveur, traduits par l'interface avec tr(texte)."""
    from seydam import profile, studio
    out = [s for _, n, _, g in studio.STEPS for s in (n, g)] + list(studio.TYPES.values()) + list(studio.LEVELS.values())
    out += [s for _, n, d in profile.TIERS for s in (n, d)] + [w[1] for w in profile.WORKS]
    out += ["mot de passe", "mot de passe + code", "clé d'accès", "inscription",   # moyen de connexion d'une session (auth_web)
            "conversation", "manuel"]                                           # origine d'un souvenir (kits/memory)
    out += ["non mesuré", "aucun modèle vision installé"]                    # durées du profil machine (profile.human)
    from seydam import sentinelle
    out += sentinelle.phrases()                                               # Sentinelle : catégories, constats, programmes connus
    return out


def code_keys() -> dict[str, str]:
    return {**html_keys(), **js_keys(), **{k: "serveur" for k in server_strings()}, **server_codes()}


def load(lang: str) -> dict:
    return json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))


def languages() -> list[str]:
    return sorted(p.stem for p in LOCALES.glob("*.json"))


def variables(v) -> set[str]:
    if isinstance(v, dict):
        return set().union(*(variables(x) for x in v.values())) if v else set()
    return set(VAR.findall(v or ""))


def problems(lang: str, fr: dict | None = None) -> list[str]:
    """Ce qui manque ou ne correspond pas dans une langue livrée, par rapport à fr.json."""
    fr = fr or load("fr")
    cat = load(lang)
    out = []
    for k, v in fr.items():
        if k not in cat or cat[k] in ("", None, {}):
            out.append(f"manquante : {k!r}")
        elif variables(cat[k]) != variables(v):
            out.append(f"variables {sorted(variables(cat[k]))} ≠ {sorted(variables(v))} : {k!r}")
        elif isinstance(v, dict) != isinstance(cat[k], dict) and isinstance(v, dict):
            out.append(f"pluriel attendu (objet one/other…) : {k!r}")
    out += [f"en trop : {k!r}" for k in cat if k not in fr]
    return out


def sync() -> int:
    fr = load("fr")
    codes = server_codes()
    new = [k for k in code_keys() if k not in fr]
    for k in new:
        fr[k] = PLURALS.get(k) or codes.get(k, k)
    for k, v in codes.items():   # gabarit modifié dans errors.py : fr.json suit
        fr[k] = v
    (LOCALES / "fr.json").write_text(json.dumps(fr, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\r\n")
    print(f"{len(new)} phrase(s) ajoutée(s) à fr.json")
    return 0


def report() -> int:
    fr = load("fr")
    missing = [k for k in code_keys() if k not in fr]
    print(f"fr.json : {len(fr)} clés ; {len(missing)} phrase(s) du code absente(s) (lance « sync »)")
    for k in missing[:20]:
        print("  +", repr(k))
    for lang in languages():
        if lang == "fr":
            continue
        p = problems(lang, fr)
        done = len(fr) - sum(1 for x in p if x.startswith("manquante"))
        print(f"{lang} : {done}/{len(fr)} ({100 * done // max(1, len(fr))} %), {len(p)} problème(s)")
        for x in p[:10]:
            print("   ", x)
    return 0


if __name__ == "__main__":
    sys.exit(sync() if sys.argv[1:] == ["sync"] else report())
