# Legacy diagnostics

These standalone scripts document earlier versions of the API. The supported test command is `python -m pytest` from the repository root. It uses temporary SQLite databases and does not send HTTP requests to a deployment.

Run the scripts only against disposable development data. Some create accounts, edit profiles, or refresh the route cache. Scripts that require credentials read `TRAVELTIME_TEST_TOKEN`, `TRAVELTIME_TEST_USER_ID`, `TRAVELTIME_TEST_EMAIL`, or `TRAVELTIME_TEST_PASSWORD` from the environment. `TRAVELTIME_API_URL` defaults to `http://localhost:8000`.

Use the running server’s `/docs` to check current endpoints and request shapes.
