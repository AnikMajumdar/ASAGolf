import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Schemas } from "@/lib/api";
import { percent } from "@/lib/format";

import { CoverageStrip } from "./coverage-strip";
import { describeEstimate } from "./estimate";
import { SeasonFilter } from "./season-filter";
import { ApiErrorState, EmptyState } from "./ui/states";

const estimate = (status: "ok" | "insufficient" | "no_data", extra: Partial<Schemas["Estimate"]> = {}) =>
  ({ n: 10, n_clusters: 2, mean: 0.625, sd: null, se: null, df: null, ci: null, status, warnings: [], ...extra }) as Schemas["Estimate"];

describe("estimates", () => {
  it("shows an interval only when the API says the estimate is ok", () => {
    expect(describeEstimate(estimate("ok", { n_clusters: 10, ci: { low: 0.12, high: 0.43, level: 0.95 } }), (v) => percent(v), "event"))
      .toEqual({ value: "63%", detail: "95% CI 12% to 43% · 10 events", limited: false });
    expect(describeEstimate(estimate("insufficient"), (v) => percent(v), "event"))
      .toEqual({ value: "63%", detail: "2 events · too few for an interval", limited: true });
    expect(describeEstimate(estimate("no_data", { mean: null }), (v) => percent(v), "event").value).toBe("—");
  });
});

describe("states", () => {
  it("tells a local developer how to start an unreachable API", () => {
    render(<ApiErrorState status={503} code="api_unreachable" message="The ASA Golf API could not be reached." mode="none" />);
    expect(screen.getByRole("alert")).toHaveTextContent("API unavailable");
    expect(screen.getByRole("alert")).toHaveTextContent("python -m asa_golf.api");
  });

  it("never shows commands or internal messages on a deployed dashboard", () => {
    const { rerender } = render(<ApiErrorState status={503} code="api_unreachable" message="The ASA Golf API could not be reached." mode="clerk" />);
    expect(screen.getByRole("alert")).toHaveTextContent("reload the page in a few seconds");
    expect(screen.getByRole("alert")).not.toHaveTextContent("uv run");
    rerender(<ApiErrorState status={500} code="internal_error" message="an unexpected error occurred" requestId="abc123" mode="clerk" />);
    expect(screen.getByRole("alert")).toHaveTextContent("The data could not be loaded.");
    expect(screen.getByRole("alert")).toHaveTextContent("Reference abc123");
    expect(screen.getByRole("alert")).not.toHaveTextContent("internal_error");
  });

  it("sends a signed-out user back to sign-in, and explains a refused view", () => {
    const { rerender } = render(<ApiErrorState status={401} code="not_signed_in" message="Sign in to see this page." mode="clerk" />);
    expect(screen.getByRole("link", { name: "Sign in again" })).toHaveAttribute("href", "/sign-in");
    rerender(<ApiErrorState status={403} code="forbidden" message="this route needs the read:team permission" mode="clerk" />);
    expect(screen.getByRole("alert")).toHaveTextContent("contact the club’s ASA Golf administrator");
    expect(screen.getByRole("alert")).not.toHaveTextContent("read:team");
    rerender(<ApiErrorState status={503} code="sign_in_not_configured" message="Sign-in is not configured on this dashboard." mode="clerk" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Sign-in is not configured");
  });

  it("shows other API errors with their code", () => {
    render(<ApiErrorState status={422} code="unknown_parameter" message="unknown query parameter: seson" mode="none" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Error 422");
    expect(screen.getByRole("alert")).toHaveTextContent("unknown_parameter");
  });

  it("explains sign-in, access and rate-limit problems", () => {
    const { rerender } = render(<ApiErrorState status={401} code="invalid_token" message="the access token is invalid or has expired" mode="none" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Sign-in required");
    rerender(<ApiErrorState status={403} code="forbidden" message="athlete access to the API is not enabled yet" mode="none" />);
    expect(screen.getByRole("alert")).toHaveTextContent("No access");
    expect(screen.getByRole("alert")).toHaveTextContent("athlete access to the API is not enabled yet");
    rerender(<ApiErrorState status={429} code="rate_limited" message="too many requests" retryAfter={20} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Try again in 20 seconds.");
  });

  it("renders an empty state as a status message", () => {
    render(<EmptyState title="No events">Nothing stored.</EmptyState>);
    expect(screen.getByRole("status")).toHaveTextContent("No eventsNothing stored.");
  });
});

describe("coverage", () => {
  it("shows seasons without data instead of hiding them", () => {
    render(<CoverageStrip coverage={{ first_season_with_data: "2021-22", latest_season_with_data: "2021-22", current_season: "2022-23",
      missing_seasons: ["2022-23"], seasons: [{ label: "2021-22", data_granularity: "round_totals", in_database: true },
        { label: "2022-23", data_granularity: "none", in_database: false }] }} />);
    expect(screen.getByTitle("2022-23: No data")).toBeInTheDocument();
    expect(screen.getByTitle("2021-22: Round totals")).toBeInTheDocument();
  });
});

describe("season filter", () => {
  it("keeps the filter in the URL and marks the current season", () => {
    render(<SeasonFilter seasons={["2021-22", "2024-25"]} current="2024-25" basePath="/tournaments" params={{ data: "hole_level" }} />);
    expect(screen.getByRole("link", { name: "All seasons" })).toHaveAttribute("href", "/tournaments?data=hole_level");
    const current = screen.getByRole("link", { name: "2024-25" });
    expect(current).toHaveAttribute("href", "/tournaments?data=hole_level&season=2024-25");
    expect(current).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "2021-22" })).not.toHaveAttribute("aria-current");
  });
});
