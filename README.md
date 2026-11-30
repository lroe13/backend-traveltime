# TravelTime API

TravelTime rewards riders for time spent on public transport. The FastAPI backend accepts GPS observations, matches them against cached transit routes, and turns completed rides into trip history and points. The [Expo app](https://github.com/lucasroeder13/travletime) includes an interactive demo with sample trips.

## Run locally

From the repository root with Python 3.11:

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

- [Health endpoint](http://127.0.0.1:8000/ping)
- [Interactive OpenAPI docs](http://127.0.0.1:8000/docs)

The API creates its local SQLite database and config on first run. Email is disabled by default. See [`.env.example`](.env.example) for environment overrides. To load a local `.env` file, add `--env-file .env` to the Uvicorn command.

For a networked Expo device, bind Uvicorn to `0.0.0.0` on your development network and set the app's API URL to your computer's LAN address. Keep local development instances on trusted networks.

## How a ride is recorded

1. The client signs in and submits GPS observations to `POST /gps/track/{user_id}` with a bearer token.
2. The route matcher compares the observation with nearby transit geometry. A matching observation starts or extends a ride.
3. A ride ends after an off-route observation or when the rider stops tracking. Stopping tracking settles the duration already recorded. Completed rides of at least two minutes earn one point per whole minute. Session completion and balance updates share a SQLite transaction.
4. The rider can retrieve their own history, travel statistics, and points balance. Manual rides are stored separately and can earn XP.

Route matching estimates proximity to public transport. It can also match movement near a transit line. Live matching depends on the configured route sources and cache availability.

## Project layout

| Path | Responsibility |
| --- | --- |
| `main.py` | Application lifecycle and router registration |
| `routes/` | HTTP endpoints and authorization |
| `travel/` | Transit geometry, ride state, and travel statistics |
| `auth/` | Account and token lifecycle |
| `misc/` | SQLModel models, SQLite sessions, and configuration |

## Run the tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
```

The suite uses temporary SQLite databases and a sample route cache. It exercises account creation, login, token validation, manual rides, ride completion, and access control without requiring SMTP or a live transit provider.
