from datetime import datetime, timedelta
from hashlib import sha256
import secrets

from fastapi import HTTPException, status
import pyotp
from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from misc import email, logging, models, schemas

from .accountManagment import (
    blacklist_token,
    check_verify_token,
    create_access_token,
    create_verify_token,
    decode_access_token,
    hash_password,
    verify_password,
    verify_tokens,
)
from .mfaHandling import check_temp_token, create_temp_token


def issue_access_token(user_id: int) -> dict:
    return {"access_token": create_access_token({"sub": f"{user_id}a"}), "userID": user_id}


def register(user: schemas.UserCreate, session: Session):
    existing_user = session.exec(
        select(models.User).where(
            or_(models.User.email == user.email, models.User.username == user.username)
        )
    ).first()
    if existing_user:
        detail = "Email already registered" if existing_user.email == user.email else "Username already taken"
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)

    new_user = models.User(
        id=100_000_000 + secrets.randbelow(900_000_000),
        email=user.email,
        hashed_password=hash_password(user.password),
        name=user.name,
        username=user.username,
        phonenumber=user.phonenumber,
        address=user.address,
    )
    while session.get(models.User, new_user.id) is not None:
        new_user.id = 100_000_000 + secrets.randbelow(900_000_000)
    session.add(new_user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Account already exists")

    if email.email_enabled:
        email.send_verify_email(new_user.email, create_verify_token(new_user.email))
    return issue_access_token(new_user.id)


def login(credentials: schemas.UserLogin, session: Session):
    user = session.exec(select(models.User).where(models.User.email == credentials.email)).first()
    if not user or not user.is_active or not verify_password(credentials.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    if user.mfa:
        temp_token = create_temp_token({"sub": f"{user.id}a"})
        return {"temp_token": temp_token, "mfa_required": True, "userID": user.id}
    return issue_access_token(user.id)


def logout(token: str):
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    blacklist_token(token, payload)
    return {"message": "Successfully logged out"}


def initiate_password_reset(email_address: str, session: Session):
    response = {"message": "If the email exists, reset instructions have been sent"}
    if not email.email_enabled:
        return response

    user = session.exec(select(models.User).where(models.User.email == email_address)).first()
    if user:
        reset_token = secrets.token_urlsafe(32)
        session.add(models.PasswordResetToken(
            user_id=user.id,
            token=sha256(reset_token.encode()).hexdigest(),
            expires_at=datetime.utcnow() + timedelta(minutes=30),
        ))
        session.commit()
        email.send_password_reset_email(user.email, reset_token)
    return response


def confirm_password_reset(reset_data: schemas.PasswordReset, session: Session):
    user = session.exec(select(models.User).where(models.User.email == reset_data.email)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")

    result = session.execute(
        update(models.PasswordResetToken)
        .where(
            models.PasswordResetToken.user_id == user.id,
            models.PasswordResetToken.token == sha256(reset_data.token.encode()).hexdigest(),
            models.PasswordResetToken.used.is_(False),
            models.PasswordResetToken.expires_at > datetime.utcnow(),
        )
        .values(used=True)
    )
    if not result.rowcount:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")

    user.hashed_password = hash_password(reset_data.password)
    session.commit()
    return {"message": "Password has been reset successfully"}


def verify_email(token: str, session: Session):
    verification = check_verify_token(token)
    if not verification["valid"]:
        return verification

    user = session.exec(select(models.User).where(models.User.email == verification["userid"])).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.email_verified = True
    user.email_verified_at = datetime.utcnow()
    session.commit()
    verify_tokens.pop(token, None)
    return {"message": "Email successfully verified"}


def request_email_verification(email_address: str, session: Session):
    response = {"message": "If verification is needed, an email has been sent"}
    if not email.email_enabled:
        return response

    user = session.exec(select(models.User).where(models.User.email == email_address)).first()
    if user and not user.email_verified:
        email.send_verify_email(user.email, create_verify_token(user.email))
    return response


def enable_2fa(current_user: dict, session: Session):
    subject = current_user.get("sub", "").removesuffix("a")
    user = session.get(models.User, int(subject)) if subject.isdecimal() else None
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.mfa:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-factor authentication is already enabled")

    user.mfa_secret = pyotp.random_base32()
    session.commit()
    return {"provisioning_uri": pyotp.TOTP(user.mfa_secret).provisioning_uri(
        name=user.email, issuer_name="TravelTime"
    )}


def verify_2fa(verification: schemas.MFAVerification, token: str, session: Session):
    challenge = check_temp_token(token)
    payload = challenge or decode_access_token(token)
    if not payload or payload.get("sub") != f"{verification.user_id}a":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid two-factor authorization")

    user = session.get(models.User, verification.user_id)
    if not user or not user.is_active or not user.mfa_secret or user.mfa != bool(challenge):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Two-factor verification is unavailable")

    if not pyotp.TOTP(user.mfa_secret).verify(verification.mfa_code):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid two-factor code")

    if challenge:
        if not blacklist_token(token, payload):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Two-factor challenge already used")
    else:
        user.mfa = True
        session.commit()
        blacklist_token(token, payload)
    return issue_access_token(user.id)
