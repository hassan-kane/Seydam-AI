"""Fabrique de petits paquets .zim pour les tests (format ZIM 6.1, sans dépendance).

Les articles sont dans l'espace de noms « C », les métadonnées dans « M » ; clusters non compressés ou xz.
"""
import hashlib
import lzma
import struct
import uuid

MIMES = ["text/html", "text/plain;charset=utf-8"]


def make_zim(path, articles, metadata=None, redirects=None, main=None, compression="none"):
    """articles : [(chemin, titre, html)] ; redirects : [(chemin, titre, cible)] ; metadata : {clé: valeur}."""
    metadata = {"Title": "Test", "Language": "fra", "Description": "Paquet de test", "Name": "test_fr_all", **(metadata or {})}
    entries = [("C", p, t, 0, h.encode("utf-8"), None) for p, t, h in articles]
    entries += [("M", k, k, 1, v.encode("utf-8"), None) for k, v in metadata.items()]
    entries += [("C", p, t, None, None, target) for p, t, target in (redirects or [])]
    entries.sort(key=lambda e: (e[0] + e[1]).encode("utf-8"))
    index = {(e[0], e[1]): i for i, e in enumerate(entries)}
    blobs = [e[4] for e in entries if e[4] is not None]
    blob_no, n = {}, 0
    for i, e in enumerate(entries):
        if e[4] is not None:
            blob_no[i] = n; n += 1
    # cluster unique : table des décalages (uint32) puis les données
    offs, pos = [], 4 * (len(blobs) + 1)
    for b in blobs:
        offs.append(pos); pos += len(b)
    offs.append(pos)
    data = struct.pack("<%dI" % len(offs), *offs) + b"".join(blobs)
    cluster = bytes([1]) + data if compression == "none" else bytes([4]) + lzma.compress(data, format=lzma.FORMAT_XZ)

    dirents = []
    for i, (ns, url, title, mime, content, target) in enumerate(entries):
        tail = url.encode("utf-8") + b"\0" + (title if title != url else "").encode("utf-8") + b"\0"
        if target is not None:
            dirents.append(struct.pack("<HBcII", 0xFFFF, 0, ns.encode(), 0, index[("C", target)]) + tail)
        else:
            dirents.append(struct.pack("<HBcIII", mime, 0, ns.encode(), 0, 0, blob_no[i]) + tail)
    mime_list = b"".join(m.encode() + b"\0" for m in MIMES) + b"\0"
    count = len(entries)
    url_ptr = 80 + len(mime_list)
    title_ptr = url_ptr + 8 * count
    cluster_ptr = title_ptr + 4 * count
    dirent_pos = cluster_ptr + 8
    positions, p = [], dirent_pos
    for d in dirents:
        positions.append(p); p += len(d)
    cluster_pos = p
    checksum_pos = cluster_pos + len(cluster)
    by_title = sorted(range(count), key=lambda i: (entries[i][0] + (entries[i][2] or entries[i][1])).encode("utf-8"))
    main_idx = index[("C", main)] if main else 0xFFFFFFFF
    header = struct.pack("<IHH16sIIQQQQIIQ", 72173914, 6, 1, uuid.uuid4().bytes, count, 1, url_ptr, title_ptr, cluster_ptr, 80,
                         main_idx, 0xFFFFFFFF, checksum_pos)
    body = (header + mime_list + struct.pack("<%dQ" % count, *positions) + struct.pack("<%dI" % count, *by_title)
            + struct.pack("<Q", cluster_pos) + b"".join(dirents) + cluster)
    assert len(body) == checksum_pos
    with open(path, "wb") as f:
        f.write(body + hashlib.md5(body).digest())
    return path


SAMPLE = [
    ("Paris", "Paris", "<html><body><h1>Paris</h1><p>Paris est la capitale de la France, traversée par la Seine.</p>"
                       "<p>La tour Eiffel, construite pour l'Exposition universelle de 1889, mesure 330 mètres.</p></body></html>"),
    ("Lyon", "Lyon", "<html><body><p>Lyon est une ville de la région Auvergne-Rhône-Alpes, connue pour sa gastronomie et ses bouchons.</p></body></html>"),
    ("Paracétamol", "Paracétamol", "<html><body><p>Le paracétamol est un antalgique et antipyrétique. "
                                   "La dose maximale usuelle chez l'adulte est de 4 grammes par jour.</p></body></html>"),
]


def sample_zim(path, compression="none", **kw):
    return make_zim(path, SAMPLE, redirects=[("Ville_de_Paris", "Ville de Paris", "Paris")], main="Paris", compression=compression, **kw)
