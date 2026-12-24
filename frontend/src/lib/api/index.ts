import { cache } from "react";

import { apiGet, apiJson, type Query, type Schemas } from "./client";

export { ApiError, type Envelope, type Schemas } from "./client";

type S = Schemas;
const seasonQuery = (season?: string): Query => ({ season });

/** Typed API endpoints. React `cache` dedupes identical calls within one server render. */
export const api = {
  me: cache(() => apiJson<S["Me"]>("/me")),
  dataset: cache(() => apiGet<S["DatasetStatus"]>("/dataset")),
  seasons: cache(() => apiGet<S["SeasonItem"][]>("/seasons")),
  timeline: cache((season?: string, dataset?: "hole_level" | "round_totals", order: "asc" | "desc" = "asc") =>
    apiGet<S["TeamTimeline"]>("/team/timeline", { season, dataset, order, limit: 500 })),
  tournaments: cache((season?: string) => apiGet<S["TournamentItem"][]>("/tournaments", { ...seasonQuery(season), limit: 500 })),
  tournamentTeam: cache((id: string) => apiGet<S["TeamTournamentResult"]>(`/tournaments/${encodeURIComponent(id)}/team-results`)),
  scorecards: cache((id: string) => apiGet<S["Scorecard"][]>(`/tournaments/${encodeURIComponent(id)}/scorecards`)),
  tournamentHoles: cache((id: string) => apiGet<S["HoleReport"]>(`/tournaments/${encodeURIComponent(id)}/holes`)),
  players: cache((season?: string) => apiGet<S["PlayerList"]>("/players", seasonQuery(season))),
  playerSummary: cache((id: number) => apiGet<S["PlayerSummaryOut"]>(`/players/${id}/summary`)),
  playerTrends: cache((id: number) => apiGet<S["PlayerTrend"]>(`/players/${id}/trends`)),
  historicalEvents: cache((season?: string) =>
    apiGet<S["HistoricalEventItem"][]>("/historical/events", { ...seasonQuery(season), limit: 500 })),
  historicalEvent: cache((id: string) => apiGet<S["HistoricalEventDetail"]>(`/historical/events/${encodeURIComponent(id)}`)),
  historicalPlayers: cache((season?: string) =>
    apiGet<S["HistoricalPlayerItem"][]>("/historical/players", { ...seasonQuery(season), limit: 500 })),
  historicalPlayer: cache((id: number) => apiGet<S["HistoricalPlayerOut"]>(`/historical/players/${id}`)),
};
