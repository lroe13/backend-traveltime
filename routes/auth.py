from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import EmailStr
from sqlmodel import Session

import auth
from auth.accountManagment import get_current_user, is_token_valid, oauth2_scheme, optional_oauth2_scheme
from misc import db, schemas

app = APIRouter(tags=["Authentication"])


@app.post("/register", response_model=schemas.Token, status_code=status.HTTP_201_CREATED)
def register(user: schemas.UserCreate, session: Session = Depends(db.session_dependency)):
    return auth.register(user, session)


@app.post("/login", response_model=schemas.Token | schemas.MFAChallenge)
def login(credentials: schemas.UserLogin, session: Session = Depends(db.session_dependency)):
    return auth.login(credentials, session)


@app.post("/logout")
def logout(token: str = Depends(oauth2_scheme)):
    return auth.logout(token)


@app.post("/refresh-token", status_code=status.HTTP_501_NOT_IMPLEMENTED, include_in_schema=False)
def refresh_token():
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Sign in again to renew your session")


@app.post("/check-token")
def check_token(
    response: Response,
    access_token: str | None = None,
    token: str | None = Depends(optional_oauth2_scheme),
):
    """Check a bearer token, with query parameter support for older clients."""
    candidate = token or access_token
    if candidate and is_token_valid(candidate):
        return {"valid": True}

    response.status_code = status.HTTP_404_NOT_FOUND
    return {"valid": False, "error": "Token not found"}


@app.post("/password-reset/initiate")
def initiate_password_reset(email: EmailStr, session: Session = Depends(db.session_dependency)):
    return auth.initiate_password_reset(email, session)


@app.post("/password-reset/confirm")
def confirm_password_reset(reset_data: schemas.PasswordReset, session: Session = Depends(db.session_dependency)):
    return auth.confirm_password_reset(reset_data, session)


@app.get("/verify-email/{token}")
def verify_email(token: str, session: Session = Depends(db.session_dependency)):
    return auth.verify_email(token, session)


@app.post("/resend-verification")
def resend_verification(email: EmailStr, session: Session = Depends(db.session_dependency)):
    return auth.request_email_verification(email, session)


@app.post("/2fa/enable", summary="Set up two-factor authentication")
def enable_2fa(
    current_user: dict = Depends(get_current_user),
    session: Session = Depends(db.session_dependency),
):
    return auth.enable_2fa(current_user, session)


@app.post("/2fa/verify", response_model=schemas.Token, summary="Verify a two-factor authentication code")
def verify_2fa(
    verification: schemas.MFAVerification,
    token: str = Depends(oauth2_scheme),
    session: Session = Depends(db.session_dependency),
):
    return auth.verify_2fa(verification, token, session)
