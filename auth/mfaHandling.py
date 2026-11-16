from datetime import timedelta

from .accountManagment import create_token, decode_token


def create_temp_token(data: dict) -> str:
    return create_token(data, "mfa", timedelta(minutes=10))


def check_temp_token(token: str) -> dict | None:
    return decode_token(token, "mfa")
