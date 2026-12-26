"""Modèle adapté par défaut ; une API externe n'est jamais prise d'office quand un modèle de cette machine existe."""
from seydam import autopick, images, providers, router

EXT = {"id": "ext", "name": "Ext", "kind": "external", "url": "https://exemple.test/v1", "enabled": True, "autoPick": True,
       "measured": {"m": {"tps": 300}}, "models": [{"id": "m", "enabled": True, "quality": 99, "roles": ["general", "code", "reasoning", "vision"], "vision": True}]}


def etat(locaux=("petit",), kind="external"):
    ms = [{"id": i, "name": i, "file": i, "quant": "Q4", "fileBytes": 1, "roles": ["general", "code"], "meta": {"quality": 60}} for i in locaux]
    return {"models": ms, "plans": {i: {"measured": {"tg": 40}, "loadS": 3} for i in locaux}, "goal": "balanced", "active": "@ext/m",
            "providers": {"allowExternal": True, "servers": [{**EXT, "kind": kind}]}}


def test_api_externe_jamais_d_office():
    st = etat()
    st["choice"] = {"default": {"id": "@ext/m", "name": "m", "manual": False}, "roles": {}}     # état laissé par l'ancienne version
    ch = autopick.apply(st)
    assert ch["default"]["id"] == st["active"] == autopick.startup_model(st) == "petit"
    assert {c["id"] for c in ch["roles"].values()} == {"petit"}
    assert [m["id"] for m in providers.auto_models(st, "petit")] == ["petit"]
    assert "@ext/m" in [m["id"] for m in providers.auto_models(st, "@ext/m")]                      # choisie par la personne


def test_choix_a_la_main_garde():
    st = etat()
    autopick.set_manual(st, "default", "@ext/m")
    assert autopick.apply(st)["default"]["id"] == "@ext/m"


def test_sans_modele_local_ou_serveur_du_reseau():
    st = etat(locaux=())
    assert autopick.apply(st)["default"]["id"] == "@ext/m"
    assert [m["id"] for m in providers.auto_models(etat(kind="server"), "petit")] == ["petit", "@ext/m"]


def test_modele_choisi_pour_le_code_jamais_echange():
    ms = [{"id": "a", "roles": ["general", "code"]}, {"id": "b", "roles": ["general", "code"]}]
    kw = {"want": "code", "speeds": {"a": 10, "b": 90}, "load_s": {"a": 1, "b": 1}}
    assert router.choose("x", False, ms, "a", **kw)[0] == "b"
    assert router.choose("x", False, ms, "a", preferred={"code": {"id": "a", "manual": True}}, **kw)[0] is None


def test_modele_d_images_conseille(monkeypatch):
    monkeypatch.setattr(images, "installee", lambda m=None: True)
    assert images.conseil("Une affiche avec le titre « Fête »") == "z-image-turbo"
    assert images.conseil("Un chat sur un mur") == images.DEFAUT == images.conseil("Ajoute le texte « Bonjour »", True)
    monkeypatch.setattr(images, "installee", lambda m=None: m == images.DEFAUT)
    assert images.conseil("Une affiche avec un slogan") == images.DEFAUT


def test_un_fichier_apporte_n_est_pas_conseille_sur_sa_seule_taille():
    from seydam import autopick
    gros = {"id": "local-x", "name": "x", "source": "local", "meta": {"quality": 64.9}}
    assert autopick._quality(gros) == autopick.INCONNU_MAX and autopick._quality({**gros, "source": "hub"}) == 64.9
