import json
import time
from datetime import datetime, timedelta, timezone

import pytest


def bearer(account):
    return {"Authorization": f"Bearer {account['access_token']}"}


@pytest.mark.parametrize("finish", ["off-route", "stop"])
def test_gps_ride_adds_points_once(client, create_account, monkeypatch, tmp_path, finish):
    import travel

    cache = tmp_path / travel.CACHE_FILE
    cache.write_text(json.dumps({
        "cache_created": time.time(),
        "routes": [[[48.20, 16.37], [48.21, 16.38]]],
    }))
    manager = travel.RouteManager()
    monkeypatch.setattr(manager, "_cache_file", cache)
    monkeypatch.setattr(travel, "route_manager", manager)
    monkeypatch.setattr(travel, "get_all_routes", lambda: pytest.fail("Test must use cached routes"))
    account = create_account()
    user_id = account["userID"]
    headers = bearer(account)
    start = datetime.now(timezone.utc) - timedelta(minutes=5)

    def ping(minutes, latitude, longitude):
        response = client.post(
            f"/gps/track/{user_id}",
            headers=headers,
            json={
                "user_id": str(user_id),
                "latitude": latitude,
                "longitude": longitude,
                "timestamp": (start + timedelta(minutes=minutes)).isoformat(),
            },
        )
        assert response.status_code == 200, response.text
        assert response.json().get("success") is True, response.text
        return response.json()["data"]

    assert ping(0, 48.20, 16.37)["session_info"]["type"] == "new"
    continuing = ping(3, 48.21, 16.38)
    assert continuing["session_info"]["type"] == "continuing"
    assert continuing["session_info"]["distance_km"] > 0

    state = client.get(f"/gps/status/{user_id}", headers=headers).json()["data"]
    assert state["tracking_status"]["is_active_session"]
    history = client.get(f"/travel/history/{user_id}", headers=headers)
    assert history.json()["data"]["total_count"] == 0

    stop_url = f"/gps/stop/{user_id}"
    if finish == "off-route":
        ended = ping(4, 48.30, 16.38)
        assert ended["session_info"]["type"] == "ended"
        assert ended["points_awarded"] == 4
        assert ping(4, 48.30, 16.38)["session_info"]["type"] == "none"
        expected = 4
    else:
        stopped = client.post(stop_url, headers=headers)
        assert stopped.json()["data"]["points_awarded"] == 3
        expected = 3

    assert client.post(stop_url, headers=headers).json()["data"]["points_awarded"] == 0
    points = client.get(f"/user/{user_id}/points", headers=headers)
    assert points.json()["points"] == expected
    state = client.get(f"/gps/status/{user_id}", headers=headers).json()["data"]
    assert not state["tracking_status"]["is_active_session"]
    history = client.get(f"/travel/history/{user_id}", headers=headers)
    assert history.json()["data"]["travels"][0]["route_points"] == 2
    insights = client.get(f"/analytics/user/{user_id}/travel-insights", headers=headers)
    summary = insights.json()["data"]["travel_insights"]["travel_summary"]
    assert summary["total_trips"] == 1


@pytest.mark.parametrize(
    "path",
    [
        "/gps/status/{user_id}",
        "/travel/stats/{user_id}",
        "/travel/history/{user_id}",
        "/analytics/user/{user_id}/travel-insights",
        "/rides/manual/{user_id}",
    ],
)
def test_travel_data_is_private(client, create_account, path):
    rider = create_account("rider")
    other = create_account("other")
    path = path.format(user_id=rider["userID"])

    assert client.get(path).status_code == 401
    assert client.get(path, headers=bearer(other)).status_code == 403
    assert client.get(path, headers=bearer(rider)).status_code == 200


def test_route_cache_controls_require_admin(client, create_account):
    headers = bearer(create_account())
    assert client.get("/admin/routes/status", headers=headers).status_code == 403
    assert client.post("/admin/routes/refresh", headers=headers).status_code == 403


def test_manual_ride_rolls_back_if_xp_update_fails(client, create_account, monkeypatch):
    from routes import travel as travel_routes

    monkeypatch.setattr(travel_routes, "award_ride", lambda *_: False)
    account = create_account()
    headers = bearer(account)
    response = client.post(
        "/rides/manual",
        headers=headers,
        json={
            "transport_type": "tram",
            "start_location": "Schottentor",
            "end_location": "Praterstern",
            "duration_minutes": 8,
            "date": "2026-06-17",
            "time": "09:00",
            "manual_entry": True,
        },
    )
    assert response.json()["success"] is False
    rides = client.get(f"/rides/manual/{account['userID']}", headers=headers)
    assert rides.json()["data"]["rides"] == []
