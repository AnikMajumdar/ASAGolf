import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { RoundFieldChart } from "@/components/charts/round-field-chart";
import { DataQualityNotes } from "@/components/data-quality";
import { Badge, DatasetBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Stat } from "@/components/ui/stat";
import { ApiErrorState, EmptyState } from "@/components/ui/states";
import { Table, Td, Th } from "@/components/ui/table";
import { api, type Schemas } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateRange, signed, toPar, tone } from "@/lib/format";
import { attempt } from "@/lib/load";

export const metadata: Metadata = { title: "Tournament" };

type Card_ = Schemas["Scorecard"];

export default async function TournamentPage({ params }: PageProps<"/tournaments/[tournamentId]">) {
  const { tournamentId } = await params;
  if (!/^[A-Za-z0-9:_-]{1,40}$/.test(tournamentId)) notFound();
  const loaded = await attempt(() => Promise.all([api.tournaments(), api.tournamentTeam(tournamentId), api.scorecards(tournamentId)]));
  if (!loaded.ok) {
    if (loaded.error.status === 404) notFound();
    return <ApiErrorState {...loaded.error} />;
  }
  const [{ data: tournaments }, { data: team }, { data: cards }] = loaded.data;
  const tournament = tournaments.find((t) => t.tournament_id === tournamentId);
  if (!tournament) notFound();

  const rounds = [...new Set(team.field.flatMap((f) => Object.keys(f.round_strokes).map(Number)))].sort((a, b) => a - b);
  const courses = [...new Map(tournament.rounds.map((r) => [r.course_id, r])).values()];
  const players = groupByPlayer(cards);

  return (
    <div className="fade-in space-y-6">
      <div>
        <Link href="/tournaments" className="text-[12.5px] text-text-faint hover:text-text">← Tournaments</Link>
        <div className="mt-3">
          <PageHeader eyebrow={<span className="inline-flex items-center gap-2"><span className="num">{tournament.season}</span><DatasetBadge dataset="hole_level" /></span>}
            title={tournament.name}
            description={<>{dateRange(tournament.start_date, tournament.end_date)} · {tournament.venue}<br />
              {courses.map((c) => <span key={c.course_id} className="mr-3">{c.course_name}: par <span className="tabular-nums">{c.par}</span>, <span className="tabular-nums">{c.yards.toLocaleString("en-US")}</span> yards</span>)}</>} />
        </div>
      </div>

      <DataQualityNotes notes={tournament.data_quality ?? []} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Finish" value={team.finish_label ?? "—"} unit={`of ${team.field_size}`} detail={`${team.teams_beaten ?? "—"} teams finished behind UC Davis`} />
        <Stat label="Team total" value={team.total_strokes ?? "—"} unit={toPar(team.total_to_par)} detail={`${team.rounds_counted} rounds`} />
        <Stat label="Vs field (total)" value={signed(team.strokes_vs_field_total)} tone={tone(team.strokes_vs_field_total)}
          detail={`Field average ${team.field_average_total === null || team.field_average_total === undefined ? "—" : team.field_average_total.toFixed(1)} (other teams)`} />
        <Stat label="Behind the winner" value={team.strokes_behind_winner ?? "—"} unit="strokes" detail="Total against the lowest team total" />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader eyebrow="Team level" title="Round by round" description="UC Davis team strokes against the other teams’ average." />
          <CardBody>
            <RoundFieldChart points={team.rounds.map((r) => ({ round: `Round ${r.round_number}`, ucd: r.strokes ?? null, field: r.field_average ?? null, rank: r.round_rank ?? null, teams: r.n_teams }))} />
          </CardBody>
        </Card>
        <Card className="lg:col-span-3">
          <CardHeader eyebrow="Team level" title="Field" description="Every team, as reported. Other schools appear only as teams." />
          <CardBody>
            <Table>
              <thead><tr><Th numeric>Pos</Th><Th>Team</Th>{rounds.map((r) => <Th key={r} numeric>R{r}</Th>)}<Th numeric>Total</Th><Th numeric>To par</Th></tr></thead>
              <tbody>
                {team.field.map((f) => (
                  <tr key={`${f.school_id}-${f.team_label}`} className={cn(f.is_focus_team && "bg-gold-500/[0.06]")}>
                    <Td numeric className="text-text-dim">{f.position === null || f.position === undefined ? "—" : `${f.is_tied ? "T" : ""}${f.position}`}</Td>
                    <Td className={cn(f.is_focus_team ? "font-medium text-gold-300" : "text-text")}>{f.school_name}</Td>
                    {rounds.map((r) => <Td key={r} numeric className="text-text-dim">{f.round_strokes[String(r)] ?? "—"}</Td>)}
                    <Td numeric>{f.total_strokes ?? "—"}</Td>
                    <Td numeric className="text-text-dim">{toPar(f.total_to_par)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="UC Davis players" description="Score to par in each round. Lineup players count toward the team score; individuals play on their own." />
        <CardBody>
          {players.length === 0 ? <EmptyState title="No UC Davis rounds stored for this tournament" /> : (
            <Table>
              <thead><tr><Th>Player</Th><Th>Entry</Th>{rounds.map((r) => <Th key={r} numeric>R{r}</Th>)}<Th numeric>Strokes</Th><Th numeric>To par</Th></tr></thead>
              <tbody>
                {players.map((p) => (
                  <tr key={p.player_id} className="hover:bg-white/[0.02]">
                    <Td><Link href={`/players/${p.player_id}`} className="text-text hover:text-gold-300">{p.player_name}</Link></Td>
                    <Td><Badge tone={p.entry_type === "team" ? "gold" : "neutral"}>{p.entry_type === "team" ? "Lineup" : "Individual"}</Badge></Td>
                    {rounds.map((r) => {
                      const card = p.rounds.get(r);
                      return <Td key={r} numeric className={cn(card ? (card.to_par < 0 ? "text-fairway-400" : card.to_par > 0 ? "text-text" : "text-text-dim") : "text-text-faint")}>
                        {card ? toPar(card.to_par) : "—"}{card && !card.complete ? "*" : ""}
                      </Td>;
                    })}
                    <Td numeric>{p.strokes}</Td>
                    <Td numeric className="text-text-dim">{toPar(p.toPar)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

function groupByPlayer(cards: Card_[]) {
  const players = new Map<number, { player_id: number; player_name: string; entry_type: string; rounds: Map<number, Card_>; strokes: number; toPar: number }>();
  for (const card of cards) {
    const entry = players.get(card.player_id) ?? { player_id: card.player_id, player_name: card.player_name, entry_type: card.entry_type, rounds: new Map(), strokes: 0, toPar: 0 };
    entry.rounds.set(card.round_number, card);
    entry.strokes += card.strokes;
    entry.toPar += card.to_par;
    players.set(card.player_id, entry);
  }
  return [...players.values()].sort((a, b) => a.toPar - b.toPar || a.player_name.localeCompare(b.player_name));
}
