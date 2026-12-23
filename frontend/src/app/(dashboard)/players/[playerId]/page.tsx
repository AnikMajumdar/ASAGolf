import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { RoundsChart, type RoundPoint } from "@/components/charts/rounds-chart";
import { describeEstimate, LimitedSampleBadge } from "@/components/estimate";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Stat } from "@/components/ui/stat";
import { ApiErrorState, EmptyState } from "@/components/ui/states";
import { Table, Td, Th } from "@/components/ui/table";
import { api } from "@/lib/api";
import { fixed, monthYear, plural, shortDate, signed, toPar, tone } from "@/lib/format";
import { attempt } from "@/lib/load";

export const metadata: Metadata = { title: "Player" };

export default async function PlayerPage({ params }: PageProps<"/players/[playerId]">) {
  const { playerId } = await params;
  const id = Number(playerId);
  if (!Number.isInteger(id) || id < 1) notFound();
  const loaded = await attempt(() => Promise.all([api.playerSummary(id), api.playerTrends(id), api.historicalPlayer(id)]));
  if (!loaded.ok) {
    if (loaded.error.status === 404) notFound();
    return <ApiErrorState {...loaded.error} />;
  }
  const [{ data: summary }, { data: trend }, { data: historical }] = loaded.data;

  return (
    <div className="fade-in space-y-8">
      <div>
        <Link href="/players" className="text-[12.5px] text-text-faint hover:text-text">← Players</Link>
        <div className="mt-3">
          <PageHeader eyebrow="UC Davis roster" title={summary.name}
            description={<span className="flex flex-wrap items-center gap-1.5">Roster seasons {summary.roster_seasons.map((s) => <Badge key={s}><span className="num">{s}</span></Badge>)}</span>} />
        </div>
      </div>

      {historical.events.length === 0 && summary.n_rounds === 0 ? (
        <EmptyState title="No results stored for this player">No hole-by-hole rounds and no official round totals are in the database.</EmptyState>
      ) : null}

      {historical.events.length > 0 ? <RoundTotals data={historical} /> : null}
      {summary.n_rounds > 0 ? <HoleByHole summary={summary} trend={trend} /> : null}
    </div>
  );
}

function RoundTotals({ data }: { data: Awaited<ReturnType<typeof api.historicalPlayer>>["data"] }) {
  const s = data.summary;
  const average = describeEstimate(s.scoring_average, (v) => fixed(v), "event");
  const vsPar = describeEstimate(s.average_to_par, (v) => signed(v), "event");
  const points: RoundPoint[] = data.events.flatMap((e) => e.rounds.filter((r) => r.strokes !== null).map((r) => ({
    key: `${e.event_id}-${r.round_number}`, tick: monthYear(e.start_date), title: `${e.event_name}, round ${r.round_number}`,
    value: r.strokes as number, detail: `${r.strokes}${e.par_per_round ? ` (${toPar((r.strokes as number) - e.par_per_round)})` : ""}`,
  })));
  return (
    <section aria-labelledby="round-totals" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="round-totals" className="text-[17px] font-semibold tracking-tight">Round totals <span className="font-normal text-text-faint">· official PDFs, 2021–23</span></h2>
        <p className="text-[12px] text-text-faint">Each event is one independent unit. No hole data exists for these rounds.</p>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Events" value={s.n_events} detail={plural(s.n_rounds, "recorded round")} />
        <Stat label="Scoring average" value={average.value} unit="strokes" detail={average.detail} badge={average.limited ? <LimitedSampleBadge /> : undefined} />
        <Stat label="Average to par" value={vsPar.value} tone={tone(s.average_to_par.mean)} detail={`${vsPar.detail}${s.n_rounds_with_par < s.n_rounds ? ` · ${s.n_rounds - s.n_rounds_with_par} rounds without par` : ""}`} />
        <Stat label="Best round" value={points.length ? Math.min(...points.map((p) => p.value)) : "—"} unit="strokes" detail="Lowest recorded round total" />
      </div>
      <Card>
        <CardHeader title="Every round, in date order" description="Strokes per round. The dashed line is her scoring average over these events." />
        <CardBody><RoundsChart points={points} valueLabel="Strokes" reference={s.scoring_average.mean} referenceLabel="Average" format="strokes" /></CardBody>
      </Card>
      <Card>
        <CardHeader title="Events" description="As printed in each official result. Names printed differently from the roster are matched only through approved aliases." />
        <CardBody>
          <Table>
            <thead><tr><Th>Date</Th><Th>Event</Th><Th>Finish</Th><Th numeric>Rounds</Th><Th numeric>Total</Th><Th numeric>To par</Th></tr></thead>
            <tbody>
              {data.events.map((e) => (
                <tr key={e.event_id} className="hover:bg-white/[0.02]">
                  <Td className="num whitespace-nowrap text-text-dim">{shortDate(e.start_date)}</Td>
                  <Td>
                    <Link href={`/historical/${e.event_id}`} className="text-text hover:text-gold-300">{e.event_name}</Link>
                    {e.identity_basis === "alias" ? <p className="mt-0.5 text-[11.5px] text-text-faint">Printed as “{e.name_as_printed}” (approved alias)</p> : null}
                  </Td>
                  <Td className="num text-text-dim">{e.position_text ?? "—"}</Td>
                  <Td numeric className="text-text-dim">{e.rounds.map((r) => r.strokes ?? r.status.slice(0, 2).toUpperCase()).join(" · ")}</Td>
                  <Td numeric>{e.total_strokes ?? "—"}</Td>
                  <Td numeric className="text-text-dim">{toPar(e.total_to_par)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </CardBody>
      </Card>
    </section>
  );
}

function HoleByHole({ summary, trend }: {
  summary: Awaited<ReturnType<typeof api.playerSummary>>["data"];
  trend: Awaited<ReturnType<typeof api.playerTrends>>["data"];
}) {
  const average = describeEstimate(summary.scoring_average, (v) => fixed(v), "round");
  const vsPar = describeEstimate(summary.average_to_par, (v) => signed(v), "round");
  const proxy = describeEstimate(summary.average_strokes_vs_field, (v) => signed(v), "round");
  const points: RoundPoint[] = trend.rounds.map((r) => ({
    key: `${r.tournament_id}-${r.round_number}`, tick: `${monthYear(r.tournament_start)} R${r.round_number}`,
    title: `${r.tournament_name}, round ${r.round_number}`, value: r.to_par, detail: `${toPar(r.to_par)} (${r.strokes})`,
  }));
  return (
    <section aria-labelledby="hole-by-hole" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="hole-by-hole" className="text-[17px] font-semibold tracking-tight">Hole-by-hole rounds <span className="font-normal text-text-faint">· Clippd, {summary.seasons_with_rounds.join(", ")}</span></h2>
        <p className="text-[12px] text-text-faint">{plural(summary.n_rounds, "round")} in {plural(summary.n_tournaments, "tournament")}.</p>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Scoring average" value={average.value} unit="strokes" detail={average.detail} />
        <Stat label="Average to par" value={vsPar.value} tone={tone(summary.average_to_par.mean)} detail={vsPar.detail} />
        <Stat label="Vs field (proxy)" value={proxy.value} tone={tone(summary.average_strokes_vs_field.mean)}
          detail="Team-score proxy: her score against the other teams’ average counting score. Not a true field scoring average." />
        <Stat label="Best / worst round" value={`${toPar(summary.consistency.best_round_to_par)} / ${toPar(summary.consistency.worst_round_to_par)}`}
          detail={summary.consistency.mean_absolute_change === null || summary.consistency.mean_absolute_change === undefined ? "—" : `Average change between rounds ${fixed(summary.consistency.mean_absolute_change)}`} />
      </div>
      <Card>
        <CardHeader title="Score to par by round" description="Lower is better; the axis is inverted so better rounds sit higher." />
        <CardBody><RoundsChart points={points} valueLabel="To par" reference={0} referenceLabel="Par" format="toPar" /></CardBody>
      </Card>
      {summary.warnings.length ? (
        <ul className="space-y-1 text-[12px] text-text-faint">{summary.warnings.map((w) => <li key={w}>• {w}</li>)}</ul>
      ) : null}
      <Card>
        <CardHeader title="Tournaments" />
        <CardBody>
          <Table>
            <thead><tr><Th>Date</Th><Th>Tournament</Th><Th numeric>Rounds</Th><Th numeric>Avg</Th><Th numeric>Total to par</Th></tr></thead>
            <tbody>
              {trend.tournaments.map((t) => (
                <tr key={t.tournament_id} className="hover:bg-white/[0.02]">
                  <Td className="num whitespace-nowrap text-text-dim">{shortDate(t.tournament_start)}</Td>
                  <Td><Link href={`/tournaments/${t.tournament_id}`} className="text-text hover:text-gold-300">{t.tournament_name}</Link></Td>
                  <Td numeric className="text-text-dim">{t.n_rounds}</Td>
                  <Td numeric>{fixed(t.scoring_average.mean)}</Td>
                  <Td numeric>{toPar(t.total_to_par)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </CardBody>
      </Card>
    </section>
  );
}
