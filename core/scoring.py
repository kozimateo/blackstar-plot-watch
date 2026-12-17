"""Scoring (spec section 6): w = family weight x strength; probability-style OR; max 2 flags per family;
tiers low/watch/high/critical; high or above needs 2+ independent families (X is supporting only)."""
import json
import math
from pathlib import Path

from core import config

STRONG = {"T08", "T03", "T10", "C03", "C06", "P01", "S01", "S02", "G01"}
FAMILY_DEFAULT = {"T": 0.6, "C": 0.6, "P": 0.6, "S": 0.6, "G": 0.6, "N": 0.5, "X": 0.25}
OTHER_DEFAULT = 0.5  # module families (SM, MT, CR, RC, MG, CP, BB, GW, EF, DP, PS, DD, L, K, F, E, V, R)
SUPPORTING_ONLY = {"X"}
TIERS = [(80, "critical"), (60, "high"), (30, "watch"), (0, "low")]
TIER_RANK = {"low": 0, "watch": 1, "high": 2, "critical": 3}
WEIGHTS_FILE = config.DATA_DIR / "weights.json"


def _overrides():
    p = Path(WEIGHTS_FILE)
    return json.loads(p.read_text()) if p.is_file() else {}


def weight(detector_id, family, overrides=None):
    o = overrides if overrides is not None else _overrides()
    if detector_id in o:
        return o[detector_id]
    if detector_id in STRONG:
        return 1.0
    return o.get(family, FAMILY_DEFAULT.get(family, OTHER_DEFAULT))


def score(flags, overrides=None):
    """flags: iterables of objects/dicts with detector_id, family, strength. Returns (score, families_counted)."""
    by_fam = {}
    for f in flags:
        d = f if isinstance(f, dict) else f.__dict__
        w = weight(d["detector_id"], d["family"], overrides) * max(0.0, min(1.0, d["strength"]))
        by_fam.setdefault(d["family"], []).append(w)
    keep = []
    for fam, ws in by_fam.items():
        keep += sorted(ws, reverse=True)[:2]
    s = 100 * (1 - math.prod(1 - w for w in keep)) if keep else 0.0
    return round(s, 1), sorted(by_fam)


def tier(score_value, families):
    t = next(name for lim, name in TIERS if score_value >= lim)
    independent = [f for f in families if f not in SUPPORTING_ONLY]
    if TIER_RANK[t] >= TIER_RANK["high"] and len(independent) < 2:
        t = "watch"
    return t


def priority(score_value, value_eur, age_days):
    return round(score_value * math.log10(max(value_eur or 0, 1000)) * math.exp(-max(age_days, 0) / 180), 2)


def calibrate(labelled):
    """labelled: list of (flags, label 0/1). Fits per-family weights by logistic regression on family maxima."""
    if len(labelled) < 30:
        return None
    from sklearn.linear_model import LogisticRegression
    fams = sorted({f["family"] for flags, _ in labelled for f in flags})
    X = [[max([f["strength"] for f in flags if f["family"] == fam] or [0]) for fam in fams] for flags, _ in labelled]
    y = [lab for _, lab in labelled]
    if len(set(y)) < 2:
        return None
    m = LogisticRegression(C=1.0).fit(X, y)
    coefs = m.coef_[0]
    top = max(max(coefs), 1e-6)
    return {fam: round(float(max(0.05, min(1.0, c / top))), 3) for fam, c in zip(fams, coefs)}
