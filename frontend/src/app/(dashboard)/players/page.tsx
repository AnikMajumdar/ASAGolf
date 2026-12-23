import type { Metadata } from "next";
import Link from "next/link";

import { describeEstimate } from "@/components/estimate";
import { SeasonFilter } from "@/components/season-filter";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { ApiErrorState, EmptyState } from "@/components/ui/states";
import { Table, Td, Th } from "@/components/ui/table";
import { api } from "@/lib/api";
import { fixed, signed } from "@/lib/format";
import { attempt, seasonParam } from "@/lib/load";

export const metadata: Metadata = { title: "Players" };

export default async function PlayersPage({ searchParams }: PageProps<"/players">) {
  const season = seasonParam((await searchParams).season);
  const loaded = await attempt(() => Promise.all([api.players(season), api.historicalPlayers(season), api.seasons()]));
  if (!loaded.ok) return <ApiErrorState {...loaded.error} />;
  const [{ data: list }, { data: historical }, { data: seasons }] = loaded.data;
  const holeLevel = new Map(list.comparison.players.map((p) => [p.player_id, p]));
  const totals = new Map(historical.map((p) => [p.player_id, p]));

  return (
    <div className="fade-in space-y-6">
      <PageHeader eyebrow="Roster" title="Players"
        description="UC Davis roster players, identified by the official roster. The two datasets are measured differently, so they are shown side by side and never combined."
        actions={<SeasonFilter seasons={seasons.filter((s) => s.roster_players > 0).map((s) => s.label)} current={season} basePath="/players" />} />
      <Card>
        <CardHeader title={season ? `Players on the ${season} roster` : "Every roster player"}
          description="Round totals: strokes per round from the official PDFs (2021–23), each event one unit. Hole-by-hole: Clippd rounds (2024–25)." />
        <CardBody>
          {list.players.length === 0 ? <EmptyState title="No players in this season" /> : (
            <Table>
              <thead>
                <tr>
                  <Th>Player</Th><Th>Roster seasons</Th>
                  <Th numeric>Round-total events</Th><Th numeric>Avg (round totals)</Th>
                  <Th numeric>Hole-by-hole rounds</Th><Th numeric>Avg (hole-by-hole)</Th><Th numeric>To par</Th>
                </tr>
              </thead>
              <tbody>
                {list.players.map((p) => {
                  const hole = holeLevel.get(p.player_id);
                  const total = totals.get(p.player_id);
                  const totalAvg = total ? describeEstimate(total.summary.scoring_average, (v) => fixed(v), "event") : null;
                  return (
                    <tr key={p.player_id} className="transition-colors hover:bg-white/[0.02]">
                      <Td><Link href={`/players/${p.player_id}`} className="font-medium text-text hover:text-gold-300">{p.name}</Link></Td>
                      <Td><div className="flex flex-wrap gap-1">{p.roster_seasons.map((s) => <Badge key={s}><span className="num">{s}</span></Badge>)}</div></Td>
                      <Td numeric className="text-text-dim">{p.historical_events || "—"}</Td>
                      <Td numeric title={totalAvg?.detail}>{totalAvg ? totalAvg.value : "—"}</Td>
                      <Td numeric className="text-text-dim">{p.rounds || "—"}</Td>
                      <Td numeric>{hole && hole.n_rounds ? fixed(hole.scoring_average.mean) : "—"}</Td>
                      <Td numeric className="text-text-dim">{hole && hole.n_rounds ? signed(hole.average_to_par.mean) : "—"}</Td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
