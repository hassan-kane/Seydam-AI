"""Base scientifique : index plein texte maison, classement entre plusieurs sources, installation par discipline."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_savoirs import home  # noqa: E402, F401
from zim_maker import make_zim  # noqa: E402

from seydam import knowledge, sciences, zim, zimindex  # noqa: E402

BIO = [("ADN", "Réplication de l'ADN", "<p>La réplication copie la molécule d'ADN avant la division de la cellule, grâce à l'ADN polymérase.</p>"),
       ("Mitose", "Mitose", "<p>La mitose partage les chromosomes entre deux cellules filles identiques, en plusieurs phases successives.</p>"),
       ("Foie", "Foie", "<p>Le foie est un organe qui stocke le glucose et transforme de nombreuses molécules de l'organisme.</p>")]
PHY = [("Newton", "Newton's laws of motion", "<p>Newton's second law states that force equals mass times acceleration, for a body of constant mass.</p>"),
       ("Light", "Speed of light", "<p>The speed of light in vacuum is exactly 299792458 metres per second, a defined constant of nature.</p>")]


def _paquet(rep, nom, articles, lang="fra", **k):
    return make_zim(rep / f"{nom}.zim", articles, {"Name": nom, "Title": nom, "Language": lang}, **k)


def test_index_plein_texte(tmp_path):
    z = _paquet(tmp_path, "bio", BIO, compression="xz")
    db = tmp_path / "bio.db"
    assert zimindex.construire(str(z), str(db), ouvriers=1) == 3
    assert zimindex.chercher(db, "comment l'ADN est-il répliqué ?")[0] == "ADN"             # répliqué = réplication, sans accents
    assert zimindex.chercher(db, "partage des chromosomes")[0] == "Mitose"                 # mot absent du titre
    assert zimindex.chercher(db, "?!") == [] and zimindex.chercher(db, "xylophone") == []
    assert zimindex.chercher(db, 'foie" OR mots MATCH "x')[0] == "Foie"                     # la question n'est jamais lue comme une commande
    assert zimindex.pret(db, zim.PureZim(z).uuid) and not zimindex.pret(tmp_path / "rien.db", "x")


def test_index_construit_en_tache_de_fond(home):
    d = knowledge.zim_dir(); d.mkdir(parents=True)
    _paquet(d, "bio", BIO)
    assert knowledge.packages()[0]["index"] == "titres"
    assert knowledge.indexer_manquants() == 1
    fin = time.time() + 30
    while knowledge.packages()[0]["index"] != "pret" and time.time() < fin:
        time.sleep(0.1)
    p = knowledge.packages()[0]
    assert p["index"] == "pret" and knowledge.indexer_manquants() == 0
    assert knowledge.search_zim("partage des chromosomes")[0]["article"] == "Mitose"
    knowledge.remove_package(p["id"])
    assert not knowledge.index_file(p["id"]).exists()


def test_plusieurs_sources_la_bonne_gagne_et_l_anglais_sert(home):
    d = knowledge.zim_dir(); d.mkdir(parents=True)
    for i in range(4):          # des sources sans rapport, installées avant : elles ne prennent plus la place des bonnes
        _paquet(d, f"a{i}", [("X", "Cuisine", "<p>Une recette de cuisine avec une seconde cuisson à force de patience et de bon goût.</p>")])
    _paquet(d, "z_physique", PHY, "eng"); _paquet(d, "y_bio", BIO)
    r = knowledge.search_zim("deuxième loi de Newton", None, 3, "Newton's second law force acceleration")
    assert r[0]["article"] == "Newton's laws of motion" and "score" not in r[0]
    r = knowledge.search_zim("réplication de l'ADN")
    assert r[0]["article"] == "Réplication de l'ADN" and all(x["article"] != "Cuisine" for x in r)
    assert knowledge.search_zim("xylophone zzz") == []


def test_choix_par_discipline(home, monkeypatch):
    ids = [x["id"] for x in sciences.DOMAINES]
    assert len(set(ids)) == len(ids) >= 8
    e, c = sciences.manquants(ids), sciences.manquants(ids, "complet")
    assert len(e) == len({s["name"] for s in e}) and {s["name"] for s in e} < {s["name"] for s in c}
    assert [s["approx"] for s in e] == sorted(s["approx"] for s in e) and sum(s["approx"] for s in e) < 8 * 1024 ** 3
    d = knowledge.zim_dir(); d.mkdir(parents=True)
    _paquet(d, "wikipedia_fr_physics", PHY)
    assert "wikipedia_fr_physics" not in {s["name"] for s in sciences.manquants(["physique"])}
    v = next(x for x in sciences.vue() if x["id"] == "physique")["niveaux"]["essentiel"]
    assert v["installes"] == 1 and v["total"] == 3
    assert knowledge.resume_paquets(knowledge.packages()) == "Physique et astronomie"
    with pytest.raises(knowledge.KnowledgeError):
        sciences.manquants(["cuisine"])
    monkeypatch.setattr(sciences.shutil, "disk_usage", lambda p: type("U", (), {"free": 10 ** 9})())
    with pytest.raises(knowledge.KnowledgeError, match="place"):
        sciences.verifier_place(e)


def test_une_source_en_echec_n_arrete_pas_les_autres(home, monkeypatch):
    pris = []

    def faux(item, progress, cancel, owner):
        pris.append(item["name"]); progress({"label": item["title"], "done": 5, "total": 9, "speed": 1})
        if item["name"] == "b":
            raise knowledge.KnowledgeError("coupure")
    monkeypatch.setattr(knowledge, "download", faux)
    vus = []
    s = [{"name": n, "flavour": "", "title": n.upper(), "lang": "fr", "approx": 10} for n in "abc"]
    assert sciences.installer(s, vus.append, None) == ["B : coupure"] and pris == ["a", "b", "c"]
    assert vus[-1]["total"] == 30 and vus[-1]["done"] == 25 and vus[-1]["label"] == "3/3 · C"


def test_paquets_recents_zstd_lisibles(tmp_path):
    zstandard = pytest.importorskip("zstandard")
    z = zim.PureZim(_paquet(tmp_path, "z", BIO, compression="xz"))
    import lzma
    vrai = z._read

    def lire(pos, n):       # même bloc, recompressé en zstd
        b = vrai(pos, n)
        return bytes([5]) + zstandard.compress(lzma.decompress(b[1:])) if n > 100 and b[:1] == b"\x04" else b
    z._read = lire
    assert "chromosomes" in z.read("Mitose")["text"]


def test_cours_ranges_a_part(tmp_path):
    """LibreTexts : la page n'est qu'un renvoi, le cours est dans un fichier JSON voisin."""
    import json
    corps = json.dumps({"htmlBody": "<p>The central limit theorem says that sample means tend towards a normal distribution as samples grow.</p>"})
    z = _paquet(tmp_path, "cours", [("index/page_12", "7.1: The Central Limit Theorem", "<html><head><meta http-equiv='refresh'></head><body></body></html>"),
                                    ("content/page_content_12.json", "content/page_content_12.json", corps)], "eng")
    a = zim.PureZim(z).read("index/page_12")
    assert "normal distribution" in a["text"] and a["title"] == "7.1: The Central Limit Theorem"
    db = tmp_path / "c.db"
    zimindex.construire(str(z), str(db), ouvriers=1)
    assert zimindex.chercher(db, "sample means normal distribution")[0] == "index/page_12"
