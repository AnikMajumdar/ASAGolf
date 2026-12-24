// Load test for the ASA Golf API (k6). Run it only against a controlled test environment, never against Neon or a
// shared deployment: see docs/performance.md for the set-up, the scenarios and the recorded results.
//
//   k6 run -e API_URL=http://127.0.0.1:8765 -e VUS=5 -e DURATION=60s -e THINK=1 scripts/load/api-load.js
//
// Each virtual user browses like a dashboard user: it requests a weighted mix of the routes the dashboard calls, then
// waits about THINK seconds (0 for a throughput test). A second scenario samples the database pool through
// /api/v1/admin/runtime once a second (the local developer has the admin role).
import { check, sleep } from "k6";
import http from "k6/http";
import { Counter, Rate, Trend } from "k6/metrics";

const BASE = __ENV.API_URL || "http://127.0.0.1:8765";
const VUS = Number(__ENV.VUS || 5);
const DURATION = __ENV.DURATION || "60s";
const THINK = Number(__ENV.THINK ?? 1);

const poolCheckedOut = new Trend("db_pool_checked_out");
const poolOverflow = new Trend("db_pool_overflow");
const ok = new Rate("ok_responses");
const limited = new Rate("rate_limited_responses");
const unavailable = new Rate("unavailable_responses");
const unexpected = new Counter("unexpected_statuses");

export const options = {
  scenarios: {
    traffic: { executor: "constant-vus", vus: VUS, duration: DURATION, exec: "traffic" },
    pool: { executor: "constant-vus", vus: 1, duration: DURATION, exec: "samplePool" },
  },
  summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"],
};

// [path, weight]. {player} is replaced by a player with hole-level rounds.
const ROUTES = [
  ["/api/v1/me", 3], ["/api/v1/dataset", 3], ["/api/v1/seasons", 2], ["/api/v1/team/timeline?limit=500", 2],
  ["/api/v1/tournaments?limit=500", 2], ["/api/v1/players", 2], ["/api/v1/players/{player}/summary", 1],
  ["/api/v1/players/{player}/trends", 1], ["/api/v1/historical/events?limit=500", 2],
  ["/api/v1/historical/events/2022-02-28-gunrock-invitational", 1], ["/api/v1/historical/players?limit=500", 1],
  ["/api/v1/tournaments/234273/holes", 1], ["/api/v1/tournaments/232994/scorecards", 1],
];
const WEIGHTED = ROUTES.flatMap(([path, weight]) => Array(weight).fill(path));

export function setup() {
  const players = http.get(`${BASE}/api/v1/players`).json("data.players");
  const player = players.find((p) => p.rounds > 0);
  if (!player) throw new Error("no player with hole-level rounds: build the test database first");
  return { player: player.player_id };
}

export function traffic(data) {
  const template = WEIGHTED[Math.floor(Math.random() * WEIGHTED.length)];
  const path = template.replace("{player}", String(data.player));
  const response = http.get(`${BASE}${path}`, {
    tags: { route: template.split("?")[0] },
    responseCallback: http.expectedStatuses(200, 429, 503),
  });
  ok.add(response.status === 200);
  limited.add(response.status === 429);
  unavailable.add(response.status === 503);
  if (![200, 429, 503].includes(response.status)) unexpected.add(1, { status: String(response.status) });
  check(response, { "429 carries Retry-After": (r) => r.status !== 429 || Number(r.headers["Retry-After"]) >= 1 });
  if (THINK > 0) sleep(THINK * (0.5 + Math.random()));
}

export function samplePool() {
  const response = http.get(`${BASE}/api/v1/admin/runtime`, {
    tags: { route: "sampler" }, responseCallback: http.expectedStatuses(200, 429, 503),
  });
  if (response.status === 200) {
    const pool = response.json("database_pool");
    if (pool) {
      poolCheckedOut.add(pool.checked_out);
      poolOverflow.add(Math.max(0, pool.overflow));
    }
  }
  sleep(1);
}
