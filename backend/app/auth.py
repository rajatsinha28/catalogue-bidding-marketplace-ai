import os
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from .db import one, pool
from .schemas import Login, Signup

router = APIRouter(prefix="/api/auth")
hasher = PasswordHasher()
secret = os.getenv("SESSION_SECRET") or secrets.token_urlsafe(48)
secure_cookie = os.getenv("COOKIE_SECURE", "").lower() == "true"
cookie_name = "marketplace_session"
session_lifetime = timedelta(hours=12)
dummy_hash = hasher.hash(secrets.token_urlsafe(32))


def set_session(response: Response, user_id: int):
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + session_lifetime, "iss": "marketplace"},
        secret, algorithm="HS256",
    )
    response.set_cookie(
        cookie_name, token, max_age=int(session_lifetime.total_seconds()),
        httponly=True, secure=secure_cookie, samesite="lax",
    )


async def current_user(request: Request):
    token = request.cookies.get(cookie_name)
    if token:
        try:
            claims = jwt.decode(token, secret, algorithms=["HS256"], issuer="marketplace",
                                options={"require": ["sub", "iat", "exp", "iss"]})
            async with pool.connection() as conn:
                user = await one(conn, "SELECT id, name, email, role FROM users WHERE id = %s",
                                 (int(claims["sub"]),))
            if user:
                return user
        except (jwt.InvalidTokenError, ValueError):
            pass
    raise HTTPException(401, "Sign in to continue.")


async def buyer(user=Depends(current_user)):
    if user["role"] != "buyer":
        raise HTTPException(403, "A buyer account is required.")
    return user


async def admin(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "A seller account is required.")
    return user


@router.post("/signup", status_code=201)
async def signup(body: Signup, response: Response):
    password_hash = await run_in_threadpool(hasher.hash, body.password)
    async with pool.connection() as conn:
        user = await one(conn, """
            INSERT INTO users (name, email, password_hash) VALUES (%s, %s, %s)
            ON CONFLICT (email) DO NOTHING RETURNING id, name, email, role
        """, (body.name, body.email.casefold(), password_hash))
    if not user:
        raise HTTPException(409, "This email already has an account.")
    set_session(response, user["id"])
    return user


@router.post("/login")
async def login(body: Login, response: Response):
    async with pool.connection() as conn:
        user = await one(conn, "SELECT * FROM users WHERE email = %s", (body.email.casefold(),))
    try:
        await run_in_threadpool(hasher.verify, user["password_hash"] if user else dummy_hash, body.password)
    except VerificationError:
        raise HTTPException(401, "Email or password is incorrect.") from None
    if not user:
        raise HTTPException(401, "Email or password is incorrect.")
    user.pop("password_hash")
    set_session(response, user["id"])
    return user


@router.post("/logout", status_code=204)
async def logout(response: Response):
    response.delete_cookie(cookie_name, httponly=True, secure=secure_cookie, samesite="lax")


@router.get("/me")
async def me(user=Depends(current_user)):
    return user
