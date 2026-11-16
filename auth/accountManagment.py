from datetime import datetime, timedelta, timezone
from hashlib import sha256
import secrets

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert
from sqlmodel import Field, SQLModel

from misc import config, db

SECRET_KEY = config.config["app"]["jwtSecretKey"]
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 1440

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login")
optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login", auto_error=False)
verify_tokens = {}


class RevokedAccessToken(SQLModel, table=True):
    digest: str = Field(primary_key=True)
    expires_at: int = Field(index=True)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        # Existing bcrypt hashes may use the historical 72-byte truncation rule.
        return bcrypt.checkpw(plain_password.encode()[:72], hashed_password.encode())
    except ValueError:
        return False


def create_token(data: dict, token_use: str, lifetime: timedelta) -> str:
    payload = {
        **data,
        "exp": datetime.now(timezone.utc) + lifetime,
        "jti": secrets.token_hex(16),
        "token_use": token_use,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    lifetime = expires_delta if expires_delta is not None else timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return create_token(data, "access", lifetime)


def decode_token(token: str, token_use: str) -> dict | None:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"require_exp": True, "require_sub": True})
    except JWTError:
        return None

    # Old access tokens encoded whole seconds. Old challenges used fractional seconds.
    if payload.get("token_use", "access") != token_use or type(payload["exp"]) is not int:
        return None

    with db.get_session() as session:
        revoked = session.get(RevokedAccessToken, sha256(token.encode()).hexdigest())
    return None if revoked else payload


def decode_access_token(token: str) -> dict | None:
    return decode_token(token, "access")


def is_token_valid(token: str) -> bool:
    return bool(decode_access_token(token))


def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def blacklist_token(token: str, payload: dict) -> bool:
    digest = sha256(token.encode()).hexdigest()
    with db.get_session() as session:
        # Retain tokens expiring this second, which the JWT library still accepts.
        now = int(datetime.now(timezone.utc).timestamp())
        session.execute(delete(RevokedAccessToken).where(RevokedAccessToken.expires_at < now))
        statement = (
            insert(RevokedAccessToken)
            .values(digest=digest, expires_at=payload["exp"])
            .on_conflict_do_nothing(index_elements=["digest"])
            .returning(RevokedAccessToken.digest)
        )
        inserted = session.execute(statement).scalar_one_or_none()
        session.commit()
    return inserted is not None


def create_verify_token(email: str) -> str:
    token = secrets.token_urlsafe(24)
    verify_tokens[token] = (email, datetime.now(timezone.utc) + timedelta(hours=24))
    return token


def check_verify_token(token: str) -> dict:
    details = verify_tokens.get(token)
    if details is None or details[1] <= datetime.now(timezone.utc):
        return {"valid": False, "reason": "Token not found or expired"}
    return {"valid": True, "userid": details[0]}
