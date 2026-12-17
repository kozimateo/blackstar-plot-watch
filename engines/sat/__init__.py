"""E3 satellite engine.

Sentinel-2 L2A from the open Earth Search catalogue (AWS Open Data, no account), read as small windows of
cloud-optimised GeoTIFFs through our own HTTP client. Optional: Copernicus Data Space (CDSE_CLIENT_ID/SECRET) adds
Sentinel-1 radar through the Sentinel Hub Process API.

Indices: NDVI (vegetation), NDBI (built-up), NBR (burn), brightness. Clouds/shadows/snow removed with the scene
classification (SCL). Everything is computed on a 20 m grid (10 m bands averaged 2x2) so all bands line up."""
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np

from engines.sat import cog
from ingest.http import client, get

log = logging.getLogger("engines.sat")
STAC = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"
BANDS = ("blue", "green", "red", "nir", "swir16", "swir22")
CLEAR = (4, 5, 6, 7)          # vegetation, bare, water, unclassified
WATER = 6
PIXEL_M2 = 400.0              # 20 m grid


def scenes(lon, lat, start, end, max_cloud=60, limit=200, bbox=None):
    """STAC items over a point (or bbox) between two dates, oldest first, one per date (duplicates across tiles dropped)."""
    body = {"collections": [COLLECTION], "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": min(limit, 250),
            "query": {"eo:cloud_cover": {"lt": max_cloud}}, "sortby": [{"field": "properties.datetime", "direction": "asc"}]}
    if bbox:
        body["bbox"] = list(bbox)
    else:
        body["intersects"] = {"type": "Point", "coordinates": [lon, lat]}
    out, seen = [], set()
    with client(timeout=60) as c:
        url = f"{STAC}/search"
        while url and len(out) < limit:
            netsafe_check(url)
            r = c.post(url, json=body)
            if r.status_code != 200:
                raise IOError(f"STAC HTTP {r.status_code}")
            j = r.json()
            for f in j.get("features", []):
                d = f["properties"]["datetime"][:10]
                if d in seen:
                    continue
                seen.add(d)
                a = f["assets"]
                # Earth Search: when the BOA offset was already applied to the pixels, the listed -0.1 offset must not be
                # applied again (DN = reflectance x 10000). Checked on 2025 scenes: red median DN ~300 over grassland.
                applied = f["properties"].get("earthsearch:boa_offset_applied", False)
                out.append({"id": f["id"], "date": date.fromisoformat(d), "cloud": f["properties"].get("eo:cloud_cover"),
                            "assets": {k: {"href": a[k]["href"], "scale": (a[k].get("raster:bands") or [{}])[0].get("scale", 1e-4),
                                           "offset": 0.0 if applied else (a[k].get("raster:bands") or [{}])[0].get("offset", 0.0)}
                                       for k in BANDS + ("scl",) if k in a}})
            nxt = next((ln for ln in j.get("links", []) if ln.get("rel") == "next"), None)
            url, body = (nxt["href"], nxt.get("body", body)) if nxt else (None, None)
    return out[:limit]


def netsafe_check(url):
    from core import netsafe
    netsafe.check_url(url)


def _down2(a):
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
    return a[:h, :w].reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3))


def read_scene(scene, lon=None, lat=None, half_m=100, geom=None):
    """Reflectance arrays on a 20 m grid + clear mask for a site (square window or polygon)."""
    def one(k):
        a = scene["assets"][k]
        if geom is not None:
            arr, meta = cog.read_polygon(a["href"], geom)
            inside = ~np.ma.getmaskarray(arr) | (arr.data == 0)
            data = arr.data
        else:
            arr, meta = cog.read_window(a["href"], lon, lat, half_m)
            data, inside = arr.data, None
        return k, data, meta, inside
    keys = [k for k in BANDS + ("scl",) if k in scene["assets"]]
    with ThreadPoolExecutor(max_workers=len(keys)) as ex:
        res = {k: (d, m, ins) for k, d, m, ins in ex.map(one, keys)}
    scl = res["scl"][0].astype("uint8")
    out = {}
    for k in BANDS:
        d, m, _ = res[k]
        refl = np.clip(d * scene["assets"][k]["scale"] + scene["assets"][k]["offset"], 1e-4, None)
        refl[d == 0] = np.nan
        out[k] = _down2(refl) if m["res"] < 15 else refl
    h = min(v.shape[0] for v in out.values()) if out else 0
    w = min(v.shape[1] for v in out.values()) if out else 0
    h, w = min(h, scl.shape[0]), min(w, scl.shape[1])
    out = {k: v[:h, :w] for k, v in out.items()}
    scl = scl[:h, :w]
    clear = np.isin(scl, CLEAR)
    if geom is not None:
        ins = res["scl"][2][:h, :w]
        clear &= ins
        out["_inside"] = ins
    out["_clear"] = clear & np.all([np.isfinite(out[k]) for k in BANDS], axis=0)
    out["_water"] = scl == WATER
    out["_meta"] = {"transform": res["scl"][1].get("transform"), "crs": res["scl"][1].get("crs")}
    return out


def indices(b):
    with np.errstate(divide="ignore", invalid="ignore"):
        ndvi = (b["nir"] - b["red"]) / (b["nir"] + b["red"])
        ndbi = (b["swir16"] - b["nir"]) / (b["swir16"] + b["nir"])
        nbr = (b["nir"] - b["swir22"]) / (b["nir"] + b["swir22"])
        bright = (b["red"] + b["green"] + b["blue"]) / 3
    m = ~b["_clear"]
    return {k: np.where(m, np.nan, v) for k, v in (("ndvi", ndvi), ("ndbi", ndbi), ("nbr", nbr), ("bright", bright))}


def zonal(b, ix, geoms_wgs84, key="ndvi"):
    """Mean index per polygon (WGS84 shapely geometries) over clear pixels of one scene read for a bbox polygon.
    Returns {i: (mean, clear_pixels)}."""
    from pyproj import Transformer
    from rasterio.features import rasterize
    from shapely.ops import transform as sh_transform
    meta = b.get("_meta") or {}
    if not meta.get("transform") or not meta.get("crs"):
        return {}
    tr = Transformer.from_crs("EPSG:4326", meta["crs"], always_xy=True).transform
    shapes = [(sh_transform(tr, g).__geo_interface__, i + 1) for i, g in enumerate(geoms_wgs84)]
    arr = ix[key]
    lab = rasterize(shapes, out_shape=arr.shape, transform=meta["transform"], fill=0, dtype="int32", all_touched=False)
    out = {}
    ok = np.isfinite(arr)
    for i in range(len(geoms_wgs84)):
        m = (lab == i + 1) & ok
        n = int(m.sum())
        out[i] = (float(arr[m].mean()) if n else None, n)
    return out


def summary(ix, clear):
    n = clear.size or 1
    return {"clear": round(float(clear.sum()) / n, 3),
            **{k: (round(float(np.nanmean(v)), 4) if np.isfinite(v).any() else None) for k, v in ix.items()}}


def observe(session, site_key, scene, **site):
    """Cached per-scene statistics for a site."""
    from core.models import SatObservation
    row = session.query(SatObservation).filter_by(site_key=site_key, scene_id=scene["id"]).first()
    if row:
        return row.stats, None
    b = read_scene(scene, **site)
    ix = indices(b)
    st = summary(ix, b["_clear"])
    session.add(SatObservation(site_key=site_key, scene_id=scene["id"], date=scene["date"], clear=st["clear"], stats=st))
    session.flush()
    return st, (b, ix)


def composite(stack):
    """Per-pixel median over a list of index dicts (same grid)."""
    keys = stack[0].keys()
    h = min(s["ndvi"].shape[0] for s in stack)
    w = min(s["ndvi"].shape[1] for s in stack)
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return {k: np.nanmedian(np.stack([s[k][:h, :w] for s in stack]), axis=0) for k in keys}


CHANGE_RULES = {  # per-pixel thresholds (20 m) that count a pixel as changed; order = reporting priority
    # burn: dNBR moderate severity or worse, and not brighter (charred ground is dark; cleared soil and roofs are bright)
    "burn": lambda a, b: ((a["nbr"] - b["nbr"]) > 0.27) & ((b["bright"] - a["bright"]) < 0.02),
    # built_up: new bright, non-vegetated surface: buildings, roads, or ground cleared down to soil
    "built_up": lambda a, b: ((b["ndbi"] - a["ndbi"]) > 0.10) & ((b["bright"] - a["bright"]) > 0.03),
    "vegetation_loss": lambda a, b: (a["ndvi"] - b["ndvi"]) > 0.20,
}


def change(before, after, min_pixels=3):
    """Changed area per kind between two composites. Returns {kind: {"pixels", "area_m2", "share"}}."""
    h = min(before["ndvi"].shape[0], after["ndvi"].shape[0])
    w = min(before["ndvi"].shape[1], after["ndvi"].shape[1])
    a = {k: v[:h, :w] for k, v in before.items()}
    b = {k: v[:h, :w] for k, v in after.items()}
    valid = np.isfinite(a["ndvi"]) & np.isfinite(b["ndvi"])
    out = {}
    for kind, rule in CHANGE_RULES.items():
        with np.errstate(invalid="ignore"):
            m = rule(a, b) & valid
        px = int(m.sum())
        out[kind] = {"pixels": px, "area_m2": px * PIXEL_M2, "share": round(px / max(1, int(valid.sum())), 3),
                     "significant": px >= min_pixels}
    out["_valid_pixels"] = int(valid.sum())
    with np.errstate(invalid="ignore"):
        out["_delta"] = {k: (round(float(np.nanmean(b[k][valid] - a[k][valid])), 4) if valid.any() else None)
                         for k in ("ndvi", "ndbi", "nbr", "bright")}
    return out


def clear_scenes(session, site_key, items, need, min_clear=0.6, **site):
    """Index arrays for the first `need` scenes with enough clear pixels over the site."""
    out = []
    for sc in items:
        try:
            b = read_scene(sc, **site)
        except Exception as e:  # noqa: BLE001
            log.info("scene %s: %s", sc["id"], e)
            continue
        valid = b["_inside"].sum() if "_inside" in b else b["_clear"].size
        share = float(b["_clear"].sum()) / max(1, valid)
        if share >= min_clear:
            out.append((sc, b, indices(b)))
            if len(out) >= need:
                break
    return out


def thumbnail(b, path, scale=0.3):
    """True-colour PNG of a scene's arrays (uint8, stretched 0..scale reflectance)."""
    from PIL import Image
    rgb = np.dstack([b["red"], b["green"], b["blue"]])
    rgb = np.nan_to_num(np.clip(rgb / scale, 0, 1) * 255).astype("uint8")
    im = Image.fromarray(rgb).resize((rgb.shape[1] * 6, rgb.shape[0] * 6), Image.NEAREST)
    im.save(path)
    return path


def window_dates(center, before_days, after_days):
    return center - timedelta(days=before_days), center + timedelta(days=after_days)


__all__ = ["scenes", "read_scene", "indices", "summary", "observe", "composite", "change", "clear_scenes", "thumbnail", "get"]
