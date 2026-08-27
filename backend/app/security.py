"""Password hashing and JWT issuance/verification.

bcrypt for passwords (adaptive cost, salted, purpose-built for this — never
roll a hash for credentials). PyJWT for the session token carried in an
httpOnly cookie: stateless verification means no server-side session table,
and the cookie itself is inaccessible to JavaScript, so an XSS bug can't
exfiltrate it the way it could a token sitting in localStorage.
"""

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import JWT_ALGORITHM, JWT_EXPIRE_MINUTES, JWT_SECRET


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        # Malformed hash in storage — treat as "does not match", not a 500.
        return False


def create_access_token(clinician_id: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": clinician_id,
        "iat": now,
        "exp": now + timedelta(minutes=JWT_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> str | None:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    subject = payload.get("sub")
    return subject if isinstance(subject, str) else None
