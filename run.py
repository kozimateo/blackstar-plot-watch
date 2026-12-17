"""Launch this Black Star tool on the loopback interface only."""
from pathlib import Path
import os

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware

os.chdir(Path(__file__).resolve().parent)
from core.db import init_db
init_db()
from api import router

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.include_router(router)
app.mount("/static", StaticFiles(directory="static"))

@app.middleware("http")
async def local(request: Request, call_next):
    headers = request.headers
    if headers.get("sec-fetch-site") in {"cross-site", "same-site"} or (
        "origin" in headers and headers["origin"] != "http://" + headers["host"]
    ):
        return PlainTextResponse("Only same-origin requests are accepted.", 403)
    result = await call_next(request)
    result.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https://tile.openstreetmap.org; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'; object-src 'none'"
    )
    result.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    result.headers["X-Content-Type-Options"] = "nosniff"
    result.headers["Cache-Control"] = "no-store"
    return result

@app.get("/")
def root():
    return RedirectResponse("/tools/plot-watch")

from web.auth import hash_token, new_token
from core.models import Reviewer
from core.db import session_scope
from fastapi.responses import Response
import secrets

# Keep one local reviewer identity. Each launch invalidates the last session.
launch_key = new_token()
with session_scope() as session:
    user = session.query(Reviewer).filter_by(name="local").first()
    if not user:
        user = Reviewer(name="local")
        session.add(user)
    user.token_hash = hash_token(launch_key)
print("Local reviewer key:", launch_key, flush=True)

@app.post("/unlock")
async def unlock(request: Request):
    key = (await request.body()).strip()
    if not secrets.compare_digest(key, launch_key.encode()):
        return PlainTextResponse("Incorrect key", 401)
    result = Response(status_code=204)
    result.set_cookie("suite_token", launch_key, httponly=True, samesite="strict")
    return result

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8090, access_log=False, proxy_headers=False)
