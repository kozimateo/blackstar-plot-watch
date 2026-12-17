import hashlib
import secrets

from fastapi import Cookie, Depends, Header, HTTPException

from core.models import Reviewer
from web.deps import get_session


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_token():
    return secrets.token_urlsafe(32)


def current_reviewer(authorization: str | None = Header(default=None), suite_token: str | None = Cookie(default=None),
                     s=Depends(get_session)):
    tok = None
    if authorization and authorization.lower().startswith("bearer "):
        tok = authorization[7:].strip()
    elif suite_token:
        tok = suite_token
    if not tok:
        raise HTTPException(401, "login required")
    r = s.query(Reviewer).filter_by(token_hash=hash_token(tok), active=True).first()
    if not r:
        raise HTTPException(401, "invalid token")
    return r
