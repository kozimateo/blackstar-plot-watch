"""Place tools: Rental Check (public), Plot Watch (reviewer login: it stores polygons and sends alerts),
satellite thumbnails for Plot Watch alerts."""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from core import config, netsafe
from core.models import PlotAlert, PlotWatch
from products.shield.common import RateLimit, page
from web.auth import current_reviewer
from web.deps import get_session

router = APIRouter()
rl = RateLimit(per_minute=6)


class PlotIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    geojson: dict


@router.post("/api/plots")
def plot_create(body: PlotIn, s=Depends(get_session), who=Depends(current_reviewer)):
    from engines.sat import plotwatch
    try:
        p = plotwatch.make(s, who.name, body.name, body.geojson)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    s.commit()
    return {"id": p.id, "area_ha": round(p.area_m2 / 10000, 2)}


@router.get("/api/plots")
def plot_list(s=Depends(get_session), who=Depends(current_reviewer)):
    out = []
    for p in s.query(PlotWatch).filter_by(owner=who.name, active=True).order_by(PlotWatch.id.desc()):
        al = s.query(PlotAlert).filter_by(plot_id=p.id).order_by(PlotAlert.confirmed.desc()).all()
        out.append({"id": p.id, "name": p.name, "area_ha": round((p.area_m2 or 0) / 10000, 2), "geojson": p.geojson,
                    "last_pass": str(p.last_scene_date) if p.last_scene_date else None, "pending": bool(p.pending),
                    "alerts": [{"id": a.id, "kind": a.kind, "first_seen": str(a.first_seen), "confirmed": str(a.confirmed),
                                "area_ha": round(a.area_m2 / 10000, 2)} for a in al]})
    return out


@router.delete("/api/plots/{pid}")
def plot_delete(pid: int, s=Depends(get_session), who=Depends(current_reviewer)):
    p = s.get(PlotWatch, pid)
    if not p or p.owner != who.name:
        raise HTTPException(404, "not found")
    p.active = False
    s.commit()
    return {"ok": True}


@router.get("/api/plots/alerts/{aid}/{which}.png")
def plot_alert_png(aid: int, which: str, s=Depends(get_session), who=Depends(current_reviewer)):
    a = s.get(PlotAlert, aid)
    if not a or which not in ("before", "after"):
        raise HTTPException(404, "not found")
    p = s.get(PlotWatch, a.plot_id)
    if p.owner != who.name:
        raise HTTPException(404, "not found")
    path = Path(a.before_png if which == "before" else a.after_png or "")
    root = (Path(config.DATA_DIR) / "plotwatch").resolve()
    if not path.is_file() or root not in path.resolve().parents:
        raise HTTPException(404, "not found")
    return FileResponse(path, media_type="image/png")


@router.get("/tools/plot-watch")
def plot_page():
    return page("plotwatch.html")
