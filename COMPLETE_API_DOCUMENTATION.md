# TravelTime API reference

Start the API using the [local setup instructions](README.md), then open its interactive Swagger reference at [http://localhost:8000/docs](http://localhost:8000/docs). The same running server exposes the machine-readable contract at [http://localhost:8000/openapi.json](http://localhost:8000/openapi.json).

Register or sign in with a development account to get an access token. Use it as a bearer token on authenticated requests.

| Resource | Endpoints |
| --- | --- |
| Service health | `GET /ping` |
| Accounts | `POST /register`, `POST /login`, `POST /check-token`, `POST /logout` |
| Profiles | `GET /user/{user_id}/profile`, `PUT /user/{user_id}/profile` |
| GPS tracking | `POST /gps/track/{user_id}`, `GET /gps/status/{user_id}` |
| Ride history | `GET /travel/history/{user_id}`, `GET /travel/stats/{user_id}` |
| Manual rides | `POST /rides/manual`, `GET /rides/manual/{user_id}` |
| Leaderboard | `GET /stats/leaderboard` with optional `types=total\|daily\|weekly\|monthly` |

GPS tracking uses approximate route matches. A qualifying completed tracked ride contributes to travel time and earns points. Manual rides are self-reported and award experience points.
