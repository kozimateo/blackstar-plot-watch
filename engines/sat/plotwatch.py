"""Plot Watch: a stored polygon checked on each new Sentinel-2 pass.

On every clear pass over the polygon: compare it with a seasonal baseline (median of clear passes ±45 days around the
same date one year earlier). A change (vegetation loss, burn, new built-up) bigger than the minimum area is *pending*;
when the next clear pass shows the same kind of change on the same pixels (≥ 50% overlap) it is confirmed and an alert
with before/after pictures is made. Radar (Sentinel-1) is added when a Copernicus Data Space key is set."""
import logging
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from core import config
from core.models import PlotAlert, PlotWatch
from engines import sat

log = logging.getLogger("engines.sat.plotwatch")
MIN_AREA_M2 = 2000          # 5 pixels at 20 m
MAX_AREA_M2 = 25_000_000    # 25 km²
MIN_CLEAR = 0.6


def make(session, owner, name, geojson):
    from pyproj import Geod
    from shapely.geometry import shape
    g = shape(geojson.get("geometry", geojson))
    if g.geom_type not in ("Polygon", "MultiPolygon") or not g.is_valid:
        raise ValueError("draw a closed polygon")
    area = abs(Geod(ellps="WGS84").geometry_area_perimeter(g)[0])
    if area > MAX_AREA_M2:
        raise ValueError("area too large (max 25 km²)")
    if area < 1000:
        raise ValueError("area too small (min 0.1 ha)")
    p = PlotWatch(owner=owner, name=(name or "")[:200] or None, geojson=g.__geo_interface__, area_m2=round(area))
    session.add(p)
    session.flush()
    return p


def _geom(p):
    from shapely.geometry import shape
    return shape(p.geojson)


def _baseline(geom, d, cache):
    key = (d.year - 1, d.timetuple().tm_yday // 30)
    if key in cache:
        return cache[key]
    lo, hi = d - timedelta(days=365 + 45), d - timedelta(days=365 - 45)
    c = geom.centroid
    items = sat.scenes(c.x, c.y, lo, hi, max_cloud=50)
    got = sat.clear_scenes(None, None, items, 3, min_clear=MIN_CLEAR, geom=geom)
    cache[key] = (sat.composite([x[2] for x in got]), got[0][1]) if got else (None, None)
    return cache[key]


def _changed_mask(before, after, kind):
    h = min(before["ndvi"].shape[0], after["ndvi"].shape[0])
    w = min(before["ndvi"].shape[1], after["ndvi"].shape[1])
    a = {k: v[:h, :w] for k, v in before.items()}
    b = {k: v[:h, :w] for k, v in after.items()}
    with np.errstate(invalid="ignore"):
        return sat.CHANGE_RULES[kind](a, b) & np.isfinite(a["ndvi"]) & np.isfinite(b["ndvi"])


def check(session, p, until=None, max_passes=12, alert=True):
    """Process new passes since p.last_scene_date. Returns the list of new PlotAlert rows."""
    geom = _geom(p)
    c = geom.centroid
    start = (p.last_scene_date or (date.today() - timedelta(days=20))) + timedelta(days=1)
    end = until or date.today()
    if start > end:
        return []
    items = sat.scenes(c.x, c.y, start, end, max_cloud=70)
    cache, new = {}, []
    done = 0
    for sc in items:
        if done >= max_passes:
            break
        try:
            b = sat.read_scene(sc, geom=geom)
        except Exception as e:  # noqa: BLE001
            log.info("plot %s scene %s: %s", p.id, sc["id"], e)
            continue
        p.last_scene_date = sc["date"]
        inside = b["_inside"].sum()
        if inside == 0 or b["_clear"].sum() / inside < MIN_CLEAR:
            continue
        done += 1
        ix = sat.indices(b)
        base, base_b = _baseline(geom, sc["date"], cache)
        if base is None:
            continue
        ch = sat.change(base, ix)
        kinds = [k for k in sat.CHANGE_RULES if ch[k]["area_m2"] >= MIN_AREA_M2]
        if "vegetation_loss" in kinds and ("burn" in kinds or "built_up" in kinds):
            kinds.remove("vegetation_loss")  # reported as the more specific change
        pend = dict(p.pending or {})
        if not kinds:
            pend = {}  # not seen again on this clear pass: drop (persistence rule)
        else:
            m = np.zeros_like(_changed_mask(base, ix, kinds[0]))
            for k in kinds:
                m |= _changed_mask(base, ix, k)
            prev = pend.get("change")
            if prev:
                pm = np.array(prev["mask"], dtype=bool)
                hh, ww = min(pm.shape[0], m.shape[0]), min(pm.shape[1], m.shape[1])
                inter = (pm[:hh, :ww] & m[:hh, :ww]).sum()
                if inter >= 0.5 * min(pm.sum(), m.sum()):
                    seen = prev["kinds"] + kinds
                    # wet cleared soil looks dark like a burn: if one pass says built/cleared, call it that
                    kind = ("burn" if "burn" in prev["kinds"] and "burn" in kinds
                            else "built_up" if "built_up" in seen else kinds[0])
                    stats = ch[kind] if kind in ch else ch[kinds[0]]
                    pa = _alert(session, p, kind, date.fromisoformat(prev["first_seen"]), sc["date"], stats, ch["_delta"],
                                base_b, b, notify=alert)
                    new.append(pa)
                    pend = {}
                else:
                    pend = {"change": {"first_seen": str(sc["date"]), "mask": m.tolist(), "kinds": kinds}}
            else:
                pend = {"change": {"first_seen": str(sc["date"]), "mask": m.tolist(), "kinds": kinds}}
        p.pending = pend or None
        session.flush()
    return new


def _alert(session, p, kind, first, confirmed, ch, delta, before_b, after_b, notify=True):
    d = Path(config.DATA_DIR) / "plotwatch"
    d.mkdir(parents=True, exist_ok=True)
    before = sat.thumbnail(before_b, d / f"plot{p.id}-{confirmed}-{kind}-before.png") if before_b else None
    after = sat.thumbnail(after_b, d / f"plot{p.id}-{confirmed}-{kind}-after.png")
    a = PlotAlert(plot_id=p.id, kind=kind, first_seen=first, confirmed=confirmed, area_m2=ch["area_m2"],
                  stats={"share": ch["share"], "delta": delta}, before_png=str(before) if before else None, after_png=str(after))
    session.add(a)
    session.flush()
    if notify:
        from core import alerts
        label = {"built_up": "cleared or built-up ground", "burn": "burnt area", "vegetation_loss": "vegetation loss"}.get(kind, kind)
        ok, detail = alerts.notify_admin(f"Plot Watch: {label} on '{p.name or p.id}': "
                                         f"{ch['area_m2'] / 10000:.1f} ha, first seen {first}, confirmed {confirmed}. "
                                         f"Before/after pictures on the plot page.",
                                         session=session, dedupe_key=f"plot:{p.id}:{kind}:{confirmed}")
        if not ok:
            log.info("plot alert not sent: %s", detail)
    return a


def backtest(session, events, passes=2, notify=False):
    """events: [{"name", "lon", "lat", "date", "half_m"}]. Detected = alert confirmed within `passes` clear passes after the
    event date. Plots are created, checked and rolled back (nothing kept)."""
    from shapely.geometry import box
    from pyproj import Transformer
    out = []
    for ev in events:
        sp = session.begin_nested()
        try:
            tr = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
            x, y = tr.transform(ev["lon"], ev["lat"])
            back = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
            h = ev.get("half_m", 300)
            x0, y0 = back.transform(x - h, y - h)
            x1, y1 = back.transform(x + h, y + h)
            p = make(session, "backtest", ev["name"], box(x0, y0, x1, y1).__geo_interface__)
            p.last_scene_date = ev["date"] - timedelta(days=1)
            alerts = check(session, p, until=ev["date"] + timedelta(days=ev.get("max_days", 75)), max_passes=passes, alert=notify)
            hit = alerts[0] if alerts else None
            out.append({"name": ev["name"], "date": str(ev["date"]), "kind_expected": ev.get("kind"), "detected": bool(hit),
                        "kind": hit.kind if hit else None, "confirmed": str(hit.confirmed) if hit else None,
                        "days_after": (hit.confirmed - ev["date"]).days if hit else None,
                        "area_ha": round(hit.area_m2 / 10000, 1) if hit else None})
        except Exception as e:  # noqa: BLE001
            out.append({"name": ev["name"], "date": str(ev["date"]), "detected": False, "error": str(e)[:200]})
        finally:
            sp.rollback()
    return out
