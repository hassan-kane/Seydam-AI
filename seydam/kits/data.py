"""Kit Données : lecture de CSV/TSV, profil statistique des colonnes, graphiques."""
from __future__ import annotations

import csv
import io
import statistics

CHART_TYPES = {"bar", "line", "pie", "scatter"}


def parse_csv(data: bytes) -> tuple[list[str], list[dict]]:
    text = data.decode("utf-8-sig", "replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))
    return (list(rows[0].keys()) if rows else []), rows


def _num(v):
    try:
        return float(str(v).replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def profile(name: str, data: bytes) -> str:
    """Résumé compact d'un fichier de données, à donner au modèle."""
    cols, rows = parse_csv(data)
    lines = [f"Fichier « {name} » : {len(rows)} lignes, {len(cols)} colonnes. Disponible dans le bac à sable via read_csv('{name}')."]
    for c in cols[:40]:
        vals = [r.get(c) for r in rows if r.get(c) not in (None, "")]
        nums = [x for x in (_num(v) for v in vals) if x is not None]
        if vals and len(nums) >= 0.8 * len(vals):
            lines.append(f"- {c} (numérique) : min {min(nums):g}, max {max(nums):g}, moyenne {statistics.fmean(nums):.4g}, médiane {statistics.median(nums):g}")
        else:
            uniq = {}
            for v in vals:
                uniq[v] = uniq.get(v, 0) + 1
            top = ", ".join(f"{k} ({n})" for k, n in sorted(uniq.items(), key=lambda x: -x[1])[:5])
            lines.append(f"- {c} (texte, {len(uniq)} valeurs distinctes) : {top}")
    lines.append("Aperçu :")
    lines.append(" | ".join(cols[:12]))
    for r in rows[:5]:
        lines.append(" | ".join(str(r.get(c, ""))[:20] for c in cols[:12]))
    return "\n".join(lines)


def validate_chart(spec: dict) -> dict:
    t = spec.get("type", "bar")
    if t not in CHART_TYPES:
        t = "bar"
    series = [{"name": str(s.get("name", f"série {i + 1}")), "values": [_num(v) or 0 for v in s.get("values", [])]}
              for i, s in enumerate(spec.get("series") or [])][:8]
    return {"type": t, "title": str(spec.get("title", "")), "labels": [str(x) for x in spec.get("labels", [])][:200], "series": series,
            "xLabel": str(spec.get("x_label") or spec.get("xLabel") or ""), "yLabel": str(spec.get("y_label") or spec.get("yLabel") or "")}
