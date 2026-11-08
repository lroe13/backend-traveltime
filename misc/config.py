import json
import os
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile


def generate_default_config():
    return {
        "app": {
            "debug": True,
            "baseURL": "http://localhost:8000",
            "nameDB": "traveltime",
            "jwtSecretKey": secrets.token_hex(32),
        },
        "email": {
            "smtp": {
                "host": "smtp.example.com",
                "port": 465,
                "username": "",
                "password": "",
                "senderEmail": "",
            },
            "subjects": {
                "verifyEmail": "Verify your TravelTime account",
                "resetPassword": "Reset your TravelTime password",
                "enableMFA": "Enable two-factor authentication",
            },
            "enabled": False,
        },
    }


def read_local_config(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        settings = generate_default_config()

    # Publish the private file atomically so simultaneous worker startups share one key.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.absolute().parent) as temporary:
        json.dump(settings, temporary, indent=2)
        temporary.flush()
        try:
            os.link(temporary.name, path)
        except FileExistsError:
            return json.loads(path.read_text(encoding="utf-8"))
    return settings


def load_config():
    settings = read_local_config(Path("config.json"))
    app = settings["app"]
    email = settings["email"]
    smtp = email["smtp"]

    if "APP_DEBUG" in os.environ:
        app["debug"] = os.environ["APP_DEBUG"].strip().lower() == "true"
    app["baseURL"] = os.getenv("APP_BASE_URL") or app["baseURL"]
    app["nameDB"] = os.getenv("DATABASE_NAME") or app["nameDB"]
    app["jwtSecretKey"] = os.getenv("JWT_SECRET_KEY") or app["jwtSecretKey"]
    if not app["jwtSecretKey"].strip():
        raise ValueError("Configure a JWT signing key in JWT_SECRET_KEY or config.json")

    if "EMAIL_ENABLED" in os.environ:
        email["enabled"] = os.environ["EMAIL_ENABLED"].strip().lower() == "true"
    smtp["host"] = os.getenv("EMAIL_HOST") or smtp["host"]
    smtp["username"] = os.getenv("EMAIL_USERNAME") or smtp["username"]
    smtp["password"] = os.getenv("EMAIL_PASSWORD") or smtp["password"]
    smtp["senderEmail"] = os.getenv("EMAIL_SENDER") or smtp["senderEmail"]
    smtp["port"] = int(os.getenv("EMAIL_PORT") or smtp["port"])
    subjects = email.setdefault("subjects", {})
    for variable, key in (
        ("EMAIL_SUBJECT_VERIFY", "verifyEmail"),
        ("EMAIL_SUBJECT_RESET", "resetPassword"),
        ("EMAIL_SUBJECT_MFA", "enableMFA"),
    ):
        if os.getenv(variable):
            subjects[key] = os.environ[variable]
    return settings


config = load_config()
