from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional
import time 
# === Pydantic Schemas ===
class PasswordInput(BaseModel):
    password: str = Field(min_length=1)

    @field_validator("password")
    @classmethod
    def limit_password_bytes(cls, password: str) -> str:
        if len(password.encode()) > 72:
            raise ValueError("Password exceeds 72 bytes")
        return password


class UserCreate(PasswordInput):
    email: EmailStr
    name: str
    username: str = Field(min_length=1, max_length=50)
    phonenumber: str
    address: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    userID: Optional[int]

class MFAChallenge(BaseModel):
    temp_token: str
    mfa_required: bool
    userID: int


class LocationPing(BaseModel):
    user_id: str
    latitude: float
    longitude: float
    timestamp: Optional[str] = None  # ISO format 
    accuracy: Optional[float] = None 
    altitude: Optional[float] = None  
    speed: Optional[float] = None  # m/s
    bearing: Optional[float] = None  

class oauth2_scheme(BaseModel):
    client_id: str
    client_secret: str
    redirect_uri: str
    mfa_code: str
    grant_type: str = "authorization_code"
    scope: Optional[str] = None

class PasswordReset(PasswordInput):
    email: EmailStr
    token: str
    timestamp: str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())

class PasswordResetConfirm(BaseModel):
    email: EmailStr
    token: str
    timestamp: str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())

class MFAVerification(BaseModel):
    user_id: int
    mfa_code: str = Field(pattern=r"^[0-9]{6}$")

# Gambling Schemas
class GambleGameCreate(BaseModel):
    bet_amount: float

class GambleGameAction(BaseModel):
    game_id: str
    action: str  # "hit", "stand", "double_down"

class GambleGame(BaseModel):
    game_id: str
    player_cards: list
    dealer_cards: list
    bet_amount: float
    status: str  # "active", "won", "lost", "push"
    player_total: int
    dealer_total: int

class ManualRideLog(BaseModel):
    transport_type: str
    start_location: str
    end_location: str
    duration_minutes: int
    distance_km: Optional[float] = None
    date: str
    time: str
    notes: Optional[str] = None
    manual_entry: bool