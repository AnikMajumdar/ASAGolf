"""Time every API route against the configured database (read only).

    uv run --env-file .env python scripts/bench_api.py OUT.json [RUNS]

Uses ASA_GOLF_API_DATABASE_URL (the read-only role), falling back to DATABASE_URL. Prints, per route, the median
time over RUNS requests (default 7) after one warm-up request, and the most SQL statements one request issued
(the connection pre-ping, BEGIN and ROLLBACK are not counted). Writes the same numbers to OUT.json.
"""

import json
import statistics
import sys
import time
from dataclasses import replace

from fastapi.testclient import TestClient
from sqlalchemy import event

from asa_golf.api import create_app
from asa_golf.api.settings import ApiSettings, RateLimitSettings


def main() -> None:
    out, runs = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 7
    # Rate limits off: the benchmark sends many requests as one user on purpose.
    app = create_app(settings=replace(ApiSettings.from_env(), rate_limits=RateLimitSettings(enabled=False)))
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
    client.get("/api/v1/health")
    counter = {"n": 0}
    event.listen(app.state.engine, "before_cursor_execute", lambda *args, **kwargs: counter.update(n=counter["n"] + 1))

    def data(path: str):
        return client.get(path).json()["data"]

    tournament = data("/api/v1/tournaments")[0]
    tid, course = tournament["tournament_id"], tournament["rounds"][0]["course_id"]
    players = data("/api/v1/players")["players"]
    pid = next(p["player_id"] for p in players if p["rounds"])
    hpid = next(p["player_id"] for p in players if p["historical_events"])
    eid = data("/api/v1/historical/events")[0]["event_id"]
    paths = ["/api/v1/health", "/api/v1/seasons", "/api/v1/dataset", "/api/v1/tournaments", "/api/v1/players",
             f"/api/v1/players/{pid}/summary", f"/api/v1/players/{pid}/trends", f"/api/v1/players/{pid}/scoring",
             "/api/v1/team/results", "/api/v1/team/timeline", "/api/v1/team/scoring", "/api/v1/team/segments",
             f"/api/v1/tournaments/{tid}/team-results", f"/api/v1/tournaments/{tid}/segments",
             f"/api/v1/tournaments/{tid}/holes", f"/api/v1/tournaments/{tid}/scorecards", f"/api/v1/courses/{course}/holes",
             "/api/v1/historical/events", f"/api/v1/historical/events/{eid}", "/api/v1/historical/players",
             f"/api/v1/historical/players/{hpid}"]
    results = {}
    for path in paths:
        client.get(path)
        times, counts = [], []
        for _ in range(runs):
            counter["n"] = 0
            start = time.perf_counter()
            response = client.get(path)
            times.append((time.perf_counter() - start) * 1000)
            counts.append(counter["n"])
            if response.status_code != 200:
                raise SystemExit(f"{path}: HTTP {response.status_code}")
        results[path] = {"median_ms": round(statistics.median(times), 1), "statements": max(counts)}
        print(f"{results[path]['median_ms']:8.1f} ms  {results[path]['statements']:3d} statements  {path}")
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(results, handle, indent=1)


if __name__ == "__main__":
    main()
