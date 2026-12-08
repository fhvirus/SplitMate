"""Password hashing, JWT tokens, and role checks."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import Connection

from .config import settings
from .db import get_conn

ALGORITHM = "HS256"
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=settings.bcrypt_rounds)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def create_token(user_id: int, role: str) -> str:
    payload = {
        "sub": str(user_id),
        "role": role,
        "exp": datetime.now(UTC) + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    conn: Annotated[Connection, Depends(get_conn)],
) -> dict:
    """Dependency: the logged-in, active user (as a dict row)."""
    payload = decode_token(creds.credentials) if creds else None
    if not payload:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not logged in")
    user = conn.execute(
        "SELECT user_id, user_name, email, role, status FROM users WHERE user_id = %s",
        (int(payload["sub"]),),
    ).fetchone()
    if not user or user["status"] != "active":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not active")
    return user


def require_operator(user: Annotated[dict, Depends(get_current_user)]) -> dict:
    """Dependency: like get_current_user, but only for 業務經營者 (operators)."""
    if user["role"] != "operator":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Operators only")
    return user


CurrentUser = Annotated[dict, Depends(get_current_user)]
Operator = Annotated[dict, Depends(require_operator)]
Conn = Annotated[Connection, Depends(get_conn)]
