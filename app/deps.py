from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.security import decode_token

bearer = HTTPBearer(auto_error=False, description="JWT from POST /api/auth/login. Send it as: Authorization: Bearer <token>.")
DB = Annotated[Session, Depends(get_db)]


def current_user(db: DB, cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> User:
    unauth = HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    if cred is None:
        raise unauth
    try:
        uid = int(decode_token(cred.credentials)["sub"])
    except (jwt.PyJWTError, ValueError):
        raise unauth from None
    user = db.get(User, uid)
    if user is None:
        raise unauth
    return user


def require_roles(*roles: str):
    def dep(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise HTTPException(403, f"Requires role: {' or '.join(roles)}")
        return user

    return dep


CurrentUser = Annotated[User, Depends(current_user)]  # any authenticated role (viewer, analyst, admin)
Writer = Annotated[User, Depends(require_roles("analyst", "admin"))]
Admin = Annotated[User, Depends(require_roles("admin"))]


def get_or_404(db: Session, model, id_: int, what: str | None = None):
    obj = db.get(model, id_)
    if obj is None:
        raise HTTPException(404, f"{what or model.__name__} {id_} not found")
    return obj
