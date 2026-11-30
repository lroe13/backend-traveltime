from io import BytesIO


def test_starts_with_no_runtime_files(client):
    assert client.get("/ping").json() == {"message": "pong"}
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/stats/leaderboard").json() == {"leaderboard": []}
    assert client.get("/stats/users_count").json() == {"users_count": 0}


def test_register_login_and_read_profile(client, create_account):
    account = create_account()
    response = client.post(
        "/login", json={"email": "rider@example.com", "password": "Lakeside-Test-Password-123"}
    )
    assert response.status_code == 200
    assert response.json()["userID"] == account["userID"]

    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    profile = client.get(f"/user/{account['userID']}/profile", headers=headers).json()
    assert profile["data"]["personal_info"]["username"] == "rider"
    assert profile["data"]["travel_statistics"]["trip_count"] == 0


def test_wrong_password_returns_unauthorized(client, create_account):
    create_account()
    response = client.post("/login", json={"email": "rider@example.com", "password": "wrong"})
    assert response.status_code == 401


def test_duplicate_username_is_a_client_error(client, create_account):
    create_account()
    response = client.post(
        "/register",
        json={
            "email": "second@example.com",
            "password": "Lakeside-Test-Password-123",
            "name": "Second",
            "username": "rider",
            "phonenumber": "",
            "address": "",
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Username already taken"


def test_logout_invalidates_access_token_but_allows_new_login(client, create_account):
    registration = create_account()
    token = registration["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/check-token", headers=headers).json() == {"valid": True}
    assert client.post("/check-token", params={"access_token": token}).json() == {"valid": True}
    assert client.post("/logout", headers=headers).status_code == 200
    assert client.post("/check-token", headers=headers).json()["valid"] is False

    response = client.post(
        "/login", json={"email": "rider@example.com", "password": "Lakeside-Test-Password-123"}
    )
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert client.post("/check-token", headers=headers).json() == {"valid": True}


def test_upload_and_read_profile_picture(client, create_account):
    from PIL import Image

    account = create_account()
    url = f"/user/{account['userID']}/picture"
    assert client.get(url).status_code == 404

    image = BytesIO()
    Image.new("RGB", (2, 2), "#207e64").save(image, format="PNG")
    response = client.post(
        url,
        headers={"Authorization": f"Bearer {account['access_token']}"},
        files={"file": ("avatar.png", image.getvalue(), "image/png")},
    )
    assert response.status_code == 200
    assert response.json()["url"] == url
    assert client.get(url).headers["Content-Type"] == "image/jpeg"


def test_first_run_applies_environment_overrides(tmp_path, monkeypatch):
    from misc.config import load_config

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("APP_BASE_URL", "http://localhost:9000")
    monkeypatch.setenv("DATABASE_NAME", "test_rides")
    monkeypatch.setenv("JWT_SECRET_KEY", "local-test-signing-key")
    settings = load_config()

    assert settings["app"]["debug"] is False
    assert settings["app"]["baseURL"] == "http://localhost:9000"
    assert settings["app"]["nameDB"] == "test_rides"
    assert settings["app"]["jwtSecretKey"] == "local-test-signing-key"


def test_mfa_challenge_requires_a_code_and_cannot_access_profiles(client, create_account):
    import pyotp

    account = create_account()
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    enabled = client.post("/2fa/enable", headers=headers)
    assert enabled.status_code == 200
    authenticator = pyotp.parse_uri(enabled.json()["provisioning_uri"])
    payload = {"user_id": str(account["userID"]), "mfa_code": authenticator.now()}
    confirmed = client.post("/2fa/verify", json=payload, headers=headers)
    assert confirmed.status_code == 200

    challenge = client.post(
        "/login", json={"email": "rider@example.com", "password": "Lakeside-Test-Password-123"}
    ).json()
    assert challenge["mfa_required"] is True
    challenge_headers = {"Authorization": f"Bearer {challenge['temp_token']}"}
    assert client.get(f"/user/{account['userID']}/profile", headers=challenge_headers).status_code == 401
    assert client.post("/check-token", headers=challenge_headers).json()["valid"] is False

    verified = client.post("/2fa/verify", json=payload, headers=challenge_headers)
    assert verified.status_code == 200
    assert verified.json()["userID"] == account["userID"]
    assert client.post("/2fa/verify", json=payload, headers=challenge_headers).status_code == 401


def test_old_access_tokens_keep_working(client, create_account):
    from datetime import datetime, timedelta, timezone
    from auth.accountManagment import ALGORITHM, SECRET_KEY
    from jose import jwt

    account = create_account()
    expires = datetime.now(timezone.utc) + timedelta(minutes=1)
    token = jwt.encode({"sub": f"{account['userID']}a", "exp": expires}, SECRET_KEY, algorithm=ALGORITHM)
    assert client.post("/check-token", headers={"Authorization": f"Bearer {token}"}).json() == {"valid": True}


def test_reset_token_changes_password_once(client, create_account, monkeypatch):
    from misc import email

    create_account()
    sent_tokens = []
    monkeypatch.setattr(email, "email_enabled", True)
    monkeypatch.setattr(email, "send_password_reset_email", lambda address, token: sent_tokens.append(token))

    address = "rider@example.com"
    started = client.post("/password-reset/initiate", params={"email": address})
    assert started.status_code == 200
    password = "another-local-test-password"
    reset = {"email": address, "password": password, "token": sent_tokens[0]}
    assert client.post("/password-reset/confirm", json=reset).status_code == 200
    assert client.post("/password-reset/confirm", json=reset).status_code == 400
    assert client.post("/login", json={"email": address, "password": password}).status_code == 200


def test_long_password_receives_validation_error(client):
    response = client.post("/register", json={
        "email": "rider@example.com",
        "password": "ä" * 37,
        "name": "Rider",
        "username": "rider",
        "phonenumber": "",
        "address": "",
    })
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "password"]


def test_leaderboard_counts_completed_rides_by_period(client, create_account):
    from datetime import datetime, timedelta
    from misc import db, models

    leader = create_account("daily-leader")["userID"]
    rider = create_account("legacy-rider")["userID"]
    now = datetime.utcnow()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def ride(user_id, timestamp, seconds):
        return models.TravelHistory(
            user_id=user_id,
            timestamp=timestamp,
            startLatitude=48.2,
            startLongitude=16.4,
            listLatitude=[48.2],
            listLongitude=[16.4],
            distance=1,
            duration=seconds,
        )

    with db.get_session() as session:
        active = ride(rider, midnight, 36000)
        session.add_all([
            models.UserHours(user_id=rider, hoursTotal=4, bus_hoursTotal=1),
            ride(rider, midnight, 1800),
            ride(rider, now - timedelta(days=3), 3600),
            ride(rider, now - timedelta(days=20), 3600),
            ride(rider, now - timedelta(days=40), 1800),
            ride(leader, midnight, 3600),
            active,
        ])
        session.flush()
        session.add(models.ActiveTravel(user_id=rider, travel_id=active.id))
        session.commit()

    total = client.get("/stats/leaderboard").json()["leaderboard"]
    assert [row["username"] for row in total] == ["legacy-rider", "daily-leader"]
    assert total[0]["hoursTotal"] == 4
    assert total[0]["bus_hoursTotal"] == 1
    assert total[0]["hoursDaily"] == 0.5
    assert total[0]["hoursWeekly"] == 1.5
    assert total[0]["hoursMonthly"] == 2.5
    assert total[1]["hoursTotal"] == 1
    assert "email" not in total[0]

    daily = client.get("/stats/leaderboard", params={"types": "daily"}).json()["leaderboard"]
    assert daily[0]["username"] == "daily-leader"
    assert client.get("/stats/leaderboard", params={"types": "unknown"}).status_code == 400
