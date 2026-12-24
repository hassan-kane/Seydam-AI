"""Mémoire d'une conversation : fichiers joints, actions, résumé des échanges anciens, longue tâche."""
import asyncio
import json

import pytest

from seydam import agent, contexte, store


@pytest.fixture
def envois(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "UPLOADS", lambda: tmp_path)

    def poser(aid, nom, txt):
        (tmp_path / aid).mkdir()
        (tmp_path / aid / nom).write_text(txt, encoding="utf-8")
        return {"id": aid, "name": nom, "kind": "doc"}
    return poser


def _conv(*paires, **k):
    msgs = []
    for i, (r, c) in enumerate(paires):
        msgs.append({"role": r, "content": c, "ts": i})
    return {"id": "abc", "messages": msgs, **k}


def test_fichier_joint_plus_tot_toujours_transmis(envois):
    c = _conv(("user", "Voici mon code"), ("assistant", "Vu."), ("user", "Corrige la fonction"))
    c["messages"][0]["attachments"] = [envois("a" * 12, "calc.py", "def total(x):\n    return x + 41\n")]
    h, r = contexte.historique(c, 40000, "Corrige la fonction", False, set())
    assert "return x + 41" in h[0]["content"] and r == "" and h[1]["content"] == "Vu."
    # déjà ouvert à côté de la conversation : pas une seconde fois
    h, _ = contexte.historique(c, 40000, "Corrige", False, {"calc.py"})
    assert "return x + 41" not in h[0]["content"]


def test_meme_fichier_renvoye_seule_la_derniere_version_compte(envois):
    c = _conv(("user", "v1"), ("assistant", "ok"), ("user", "v2"), ("assistant", "ok"), ("user", "Alors ?"))
    c["messages"][0]["attachments"] = [envois("a" * 12, "calc.py", "ANCIENNE = 1")]
    c["messages"][2]["attachments"] = [envois("b" * 12, "calc.py", "NOUVELLE = 2")]
    tout = json.dumps(contexte.historique(c, 40000, "Alors ?", False, set())[0])
    assert "NOUVELLE" in tout and "ANCIENNE" not in tout


def test_actions_passees_rappelees():
    c = _conv(("user", "Corrige"), ("assistant", "C'est fait."), ("user", "Et après ?"))
    c["messages"][1]["tools"] = [{"name": "edit_file", "summary": "src/app.py modifié"},
                                 {"name": "run_command", "summary": "code 1 · 2,0 s", "command": "pytest -q", "exitCode": 1, "stdout": "E  assert 3 == 4"}]
    h, _ = contexte.historique(c, 20000, "Et après ?", False, set())
    assert "src/app.py modifié" in h[1]["content"] and "pytest -q" in h[1]["content"] and "assert 3 == 4" in h[1]["content"]


def test_longue_conversation_resumee_puis_reprise(monkeypatch, tmp_path):
    paires = [(("user" if i % 2 == 0 else "assistant"), f"message {i} " + "x" * 2000) for i in range(21)]
    c = _conv(*paires)
    assert contexte.a_resumer(c, 10 ** 6) == 0
    n = contexte.a_resumer(c, 20000)
    assert 0 < n < 20 and c["messages"][n]["role"] == "user"
    vus = []

    async def faux(runtime, corps):
        vus.append(corps["messages"][1]["content"])
        return f"résumé {len(vus)}"
    monkeypatch.setattr(contexte, "_demander", faux)
    monkeypatch.setattr(store, "get", lambda cid: None)
    c["resume"] = asyncio.run(contexte.resumer(c, {"ctx": 8000, "model": "m"}, n))
    assert "message 0 " in vus[0] and len(vus) > 1 and "résumé 1" in vus[1]      # par morceaux, chacun complète le précédent
    h, r = contexte.historique(c, 20000, "?", False, set())
    assert r == c["resume"]["texte"] and h[0]["content"].startswith(f"message {n} ") and len(h) == 20 - n
    assert contexte.a_resumer(c, 20000) == 0
    c["messages"][n - 1]["content"] = "corrigé"                                   # message modifié : le résumé ne vaut plus
    assert contexte.resume_valide(c) is None


def test_longue_tache_abrege_les_anciens_resultats():
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    for i in range(10):
        args = json.dumps({"path": f"f{i}.py", "content": "y" * 5000})
        msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "write_file", "arguments": args}}]},
                 {"role": "tool", "tool_call_id": f"c{i}", "content": f"résultat {i} " + "z" * 9000}]
    avant = contexte.taille(msgs)
    assert contexte.alleger(msgs, avant + 1) == 0
    assert contexte.alleger(msgs, 90000) > 0 and contexte.taille(msgs) <= 90000
    assert len(msgs[-1]["content"]) > 9000 and "abrégé" in msgs[3]["content"]       # le dernier reste entier, le premier non
    for m in msgs:
        for t in m.get("tool_calls") or []:
            assert json.loads(t["function"]["arguments"])["path"].endswith(".py")   # les appels restent lisibles


# ── API externe : réflexion, saturation, choix ────────────────────────────────
from seydam import providers  # noqa: E402

EXT = {"id": "ext", "name": "Ext", "kind": "external", "url": "https://exemple.test/v1", "enabled": True, "autoPick": True,
       "models": [{"id": x, "enabled": True, "roles": ["general"]} for x in ("models/g-31b-it", "models/m-pro", "models/m-flash", "models/m-flash-lite", "models/m-flash-image")]}


@pytest.fixture
def externe(monkeypatch):
    st = {"providers": {"allowExternal": True, "servers": [EXT]}, "models": [], "choice": {}}
    monkeypatch.setattr(providers, "_EFFORT", {})
    monkeypatch.setattr(providers, "_DOWN", {})
    monkeypatch.setattr(providers, "servers", lambda s: [EXT])
    monkeypatch.setattr(providers, "usable", lambda s, x: True)
    monkeypatch.setattr(providers, "auto_ok", lambda x: True)
    from seydam import gouvernance
    monkeypatch.setattr(gouvernance, "sortie", lambda s, srv, t, b: b)
    return st


def test_reflexion_coupee_puis_valeur_acceptee_retenue(externe):
    t = {"remote": "ext", "upstream": "models/m-flash"}
    corps = {"messages": [], "chat_template_kwargs": {"enable_thinking": False}}
    envoi = lambda **k: providers.request(t, corps, state=externe, **k)[2]  # noqa: E731
    assert "reasoning_effort" not in envoi() and "reasoning_effort" not in envoi(reflexion=True)
    e = envoi(reflexion=False)
    assert e["reasoning_effort"] == "none" and "chat_template_kwargs" not in e
    assert providers.effort_refuse(t, e, 400) and envoi(reflexion=False)["reasoning_effort"] == "low"
    assert providers.effort_refuse(t, envoi(reflexion=False), 400)
    e = envoi(reflexion=False)
    assert "reasoning_effort" not in e and not providers.effort_refuse(t, e, 400)      # une autre erreur 400 n'est plus réessayée
    assert not providers.effort_refuse(t, {"reasoning_effort": "none"}, 503)


def test_modele_sature_un_voisin_rapide_prend_le_relais(externe):
    ids = [e["upstream"] for e in providers.entries(externe)]
    assert "models/m-flash-image" not in ids and len(ids) == 4                          # un modèle d'images ne discute pas
    f = providers.rid("ext", "models/g-31b-it")
    providers.mark_down(f, "saturé")
    assert providers.fallback_order(externe, f)[:2] == [providers.rid("ext", "models/m-flash-lite"), providers.rid("ext", "models/m-flash")]
    providers.mark_down("ext", "injoignable")
    assert providers.fallback_order(externe, f) == []


def test_modele_hors_quota_ecarte_du_choix_automatique(externe, monkeypatch):
    monkeypatch.setattr(providers.config, "load", lambda: externe)
    monkeypatch.setattr(providers.config, "save", lambda s: None)
    monkeypatch.setattr(providers, "_apply_choice", lambda s: None)
    pro = providers.rid("ext", "models/m-pro")
    assert pro in [e["id"] for e in providers.auto_models(externe)]
    providers.ecarter(pro, 429, "You exceeded your current quota", "Quota")
    assert pro not in [e["id"] for e in providers.auto_models(externe)] and pro in [e["id"] for e in providers.auto_models(externe, keep=pro)]
    assert providers._DOWN[pro][2] == 3600
    providers._DOWN.clear()                                                             # redémarrage : toujours écarté
    providers.restaurer(externe)
    assert providers.is_down(pro) == "Quota"
    providers.ecarter(pro, 429, "You exceeded your current quota", "Quota")             # refuse encore : évité plus longtemps
    assert providers._DOWN[pro][2] == 14400
    providers._DOWN.clear()
    externe["providers"]["ecartes"][pro]["jusqua"] = 1                                  # ancien refus : oublié
    providers.restaurer(externe)
    assert providers.is_down(pro) is None


def test_quota_par_gamme_et_silence_borne(externe, monkeypatch):
    monkeypatch.setattr(providers.config, "load", lambda: externe)
    e = {x["upstream"]: x for x in providers.entries(externe)}
    externe["providers"]["ecartes"] = {providers.rid("ext", "models/autre-pro"): {"jusqua": 9e12, "pourquoi": "Quota", "n": 1}}
    assert providers.evite(externe, e["models/m-pro"]) and not providers.evite(externe, e["models/m-flash"])
    externe["providers"]["ecartes"] = {providers.rid("ext2", "models/autre-pro"): {"jusqua": 9e12}}     # autre serveur : autre quota
    assert not providers.evite(externe, e["models/m-pro"])
    t = {"remote": "ext"}
    assert providers.timeout_for(t, False).read == 45 and providers.timeout_for(t).read == 120
    monkeypatch.setitem(EXT, "kind", "server")                                          # serveur de l'entreprise : son propre délai
    assert providers.timeout_for(t, False).read == 300


def test_choix_automatique_ignore_un_modele_ecarte(externe):
    from seydam import autopick
    pro = providers.rid("ext", "models/m-pro")
    assert autopick.compute(externe)["default"]["id"] == pro
    providers.mark_down(pro, "Quota", 3600)
    c = autopick.compute(externe)
    assert c["default"]["id"] != pro and all(r["id"] != pro for r in c["roles"].values())


def test_gamme_lue_dans_le_nom(externe):
    q = {e["upstream"]: e["meta"]["quality"] for e in providers.entries(externe)}
    assert q["models/m-pro"] > q["models/m-flash"] > q["models/g-31b-it"]
    assert providers.gamme("xmini-y") is None                                           # « mini » au milieu d'un mot ne compte pas
    assert "saturé" in providers.error_text(EXT, 503, "This model is currently experiencing high demand") and "Quota" in providers.error_text(EXT, 429, "You exceeded your current quota")
