"""Accounts: register, login, current user, change password."""

from fastapi import APIRouter, HTTPException, status

from ..auth import Conn, CurrentUser, create_token, hash_password, verify_password
from ..schemas import LoginIn, PasswordChangeIn, RegisterIn, TokenOut, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, conn: Conn):
    user = conn.execute(
        """
        INSERT INTO users (user_name, email, password_hash)
        VALUES (%s, lower(%s), %s)
        ON CONFLICT (email) DO NOTHING
        RETURNING user_id, user_name, email, role, status
        """,
        (body.user_name, body.email, hash_password(body.password)),
    ).fetchone()
    if user is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This email is already registered. Log in instead.")
    return {"access_token": create_token(user["user_id"], user["role"]), "user": user}


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, conn: Conn):
    user = conn.execute(
        "SELECT user_id, user_name, email, role, status, password_hash FROM users WHERE email = lower(%s)",
        (body.email,),
    ).fetchone()
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    if user["status"] != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Account is {user['status']}")
    return {"access_token": create_token(user["user_id"], user["role"]), "user": user}


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return user


@router.put("/password", status_code=204)
def change_password(body: PasswordChangeIn, user: CurrentUser, conn: Conn):
    row = conn.execute("SELECT password_hash FROM users WHERE user_id = %s", (user["user_id"],)).fetchone()
    if not verify_password(body.old_password, row["password_hash"]):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Old password is wrong")
    conn.execute(
        "UPDATE users SET password_hash = %s WHERE user_id = %s",
        (hash_password(body.new_password), user["user_id"]),
    )
