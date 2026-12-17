"""Windowed reads of cloud-optimised GeoTIFFs over our own HTTP client (proxy-aware, SSRF-checked, size-capped).

GDAL's built-in curl is bypassed on purpose: every byte goes through the same egress path and URL checks as the rest
of the suite. A COG read needs only the header and the few tiles under the window (a 400 m site ≈ 2-3 tiles)."""
import io
import threading

import httpx

from core import netsafe
from ingest.http import client

BLOCK = 256 * 1024
MAX_FILE_BYTES = 2_000_000_000
_local = threading.local()


def _client():
    c = getattr(_local, "c", None)
    if c is None or c.is_closed:
        c = _local.c = client(timeout=60.0)
    return c


class RangeFile(io.RawIOBase):
    """Read-only, seekable file over HTTP Range requests with a small block cache."""

    def __init__(self, url, max_blocks=96):
        netsafe.check_url(url)
        self.url, self.pos, self.cache, self.max_blocks = url, 0, {}, max_blocks
        r = self._get(0, BLOCK - 1)
        cr = r.headers.get("content-range", "")
        self.size = int(cr.rsplit("/", 1)[-1]) if "/" in cr else len(r.content)
        if self.size > MAX_FILE_BYTES:
            raise IOError("file too large")
        self.cache[0] = r.content
        self.fetched = len(r.content)

    def _get(self, a, b):
        r = _client().get(self.url, headers={"Range": f"bytes={a}-{b}"})
        if r.status_code not in (200, 206):
            raise IOError(f"HTTP {r.status_code} for {self.url}")
        return r

    def _block(self, i):
        if i not in self.cache:
            if len(self.cache) >= self.max_blocks:
                self.cache.pop(next(iter(self.cache)))
            a = i * BLOCK
            self.cache[i] = self._get(a, min(self.size, a + BLOCK) - 1).content
            self.fetched += len(self.cache[i])
        return self.cache[i]

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        n = max(0, min(n, self.size - self.pos))
        out = bytearray()
        while n > 0:
            i, o = divmod(self.pos, BLOCK)
            chunk = self._block(i)[o:o + n]
            if not chunk:
                break
            out += chunk
            self.pos += len(chunk)
            n -= len(chunk)
        return bytes(out)

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


def opener(path, mode="rb"):
    return RangeFile(path)


def _read(ds, w):
    """Read a window clipped to the raster (no boundless VRT: that probes sidecar files we don't fetch)."""
    import numpy as np
    from rasterio.windows import Window
    full = Window(0, 0, ds.width, ds.height)
    try:
        inner = w.intersection(full)
    except Exception:  # noqa: BLE001  (window entirely outside)
        return np.zeros((int(w.height), int(w.width)), "float32")
    a = ds.read(1, window=inner).astype("float32")
    out = np.zeros((int(w.height), int(w.width)), "float32")
    r0, c0 = int(inner.row_off - w.row_off), int(inner.col_off - w.col_off)
    out[r0:r0 + a.shape[0], c0:c0 + a.shape[1]] = a
    return out


def read_window(url, lon, lat, half_m, out_crs_bounds=False):
    """Pixel array (masked by nodata) of a square window centred on lon/lat, half-size in metres."""
    import numpy as np
    import rasterio
    from pyproj import Transformer
    from rasterio.windows import from_bounds
    with rasterio.open(url, opener=opener) as ds:
        x, y = Transformer.from_crs("EPSG:4326", ds.crs, always_xy=True).transform(lon, lat)
        w = from_bounds(x - half_m, y - half_m, x + half_m, y + half_m, ds.transform).round_offsets().round_lengths()
        a = _read(ds, w)
        meta = {"crs": str(ds.crs), "res": ds.res[0], "transform": ds.window_transform(w)}
    return np.ma.masked_equal(a, 0), meta


def read_polygon(url, geom_wgs84, pad_m=20):
    """Pixel array inside a WGS84 polygon (shapely geometry), outside pixels masked."""
    import numpy as np
    import rasterio
    from pyproj import Transformer
    from rasterio.features import geometry_mask
    from rasterio.windows import from_bounds
    from shapely.ops import transform as sh_transform
    with rasterio.open(url, opener=opener) as ds:
        tr = Transformer.from_crs("EPSG:4326", ds.crs, always_xy=True)
        g = sh_transform(tr.transform, geom_wgs84)
        x0, y0, x1, y1 = g.bounds
        w = from_bounds(x0 - pad_m, y0 - pad_m, x1 + pad_m, y1 + pad_m, ds.transform).round_offsets().round_lengths()
        a = _read(ds, w)
        t = ds.window_transform(w)
        crs = ds.crs
    inside = ~geometry_mask([g.__geo_interface__], out_shape=a.shape, transform=t)
    return np.ma.masked_array(a, mask=(a == 0) | ~inside), {"res": abs(t.a), "transform": t, "crs": crs}


__all__ = ["RangeFile", "read_window", "read_polygon", "httpx"]
