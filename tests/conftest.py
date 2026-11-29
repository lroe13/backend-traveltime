import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("EMAIL_ENABLED", "false")
    monkeypatch.setenv("APP_DEBUG", "false")

    db = importlib.import_module("misc.db")
    monkeypatch.setattr(db, "engine", None)
    app = importlib.import_module("main").app

    with TestClient(app) as test_client:
        yield test_client

    if db.engine is not None:
        db.engine.dispose()


@pytest.fixture
def create_account(client):
    def create(name="rider"):
        response = client.post(
            "/register",
            json={
                "email": f"{name}@example.com",
                "password": "Lakeside-Test-Password-123",
                "name": name.title(),
                "username": name,
                "phonenumber": "",
                "address": "",
            },
        )
        assert response.status_code == 201, response.json()
        return response.json()

    return create
