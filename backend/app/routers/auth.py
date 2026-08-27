import asyncio

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_clinician
from app.config import COOKIE_SECURE, JWT_EXPIRE_MINUTES, SESSION_COOKIE_NAME
from app.db import get_db
from app.logging_utils import safe_log
from app.models import Clinician
from app.repository import get_clinician_by_username
from app.schemas import ClinicianOut, LoginIn
from app.security import create_access_token, hash_password, verify_password

router = APIRouter()

# Verified against when the username doesn't exist, so a login attempt
# against an unknown username takes the same ~250ms bcrypt round-trip as
# one against a real username with the wrong password — otherwise the
# *response time* becomes a second username-enumeration oracle even though
# the response body and status code are already identical.
_DUMMY_HASH = hash_password("not-a-real-password")


def _to_out(clinician: Clinician) -> ClinicianOut:
    return ClinicianOut(id=clinician.id, username=clinician.username, name=clinician.name)


@router.post("/api/auth/login", response_model=ClinicianOut)
async def login(body: LoginIn, response: Response, db: AsyncSession = Depends(get_db)) -> ClinicianOut:
    clinician = await get_clinician_by_username(db, body.username)
    hash_to_check = clinician.password_hash if clinician else _DUMMY_HASH
    # bcrypt is intentionally slow (CPU-bound, ~200-300ms) — run it off the
    # event loop thread so one login doesn't stall every other in-flight
    # request on this worker for its duration.
    password_ok = await asyncio.to_thread(verify_password, body.password, hash_to_check)
    if clinician is None or not password_ok:
        # Identical error for "no such user" and "wrong password" — never
        # confirm which one, that's a username enumeration oracle.
        safe_log("login_failed")
        raise HTTPException(status_code=401, detail="Invalid username or password")

    token = create_access_token(clinician.id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=JWT_EXPIRE_MINUTES * 60,
        path="/",
    )
    safe_log("login_succeeded", clinician_id=clinician.id)
    return _to_out(clinician)


@router.post("/api/auth/logout")
async def logout(response: Response) -> dict[str, str]:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "ok"}


@router.get("/api/auth/me", response_model=ClinicianOut)
async def me(clinician: Clinician = Depends(get_current_clinician)) -> ClinicianOut:
    return _to_out(clinician)
