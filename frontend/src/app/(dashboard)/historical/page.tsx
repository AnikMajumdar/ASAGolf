import type { Metadata } from "next";
import Link from "next/link";

import { describeEstimate, LimitedSampleBadge } from "@/components/estimate";
import { SeasonFilter } from "@/components/season-filter";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { ApiErrorState, EmptyState } from "@/components/ui/states";
import { Table, Td, Th } from "@/components/ui/table";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateRange, fixed, percent, plural, reviewDecisions, signed, toPar, tone } from "@/lib/format";
import { attempt, seasonParam } from "@/lib/load";

export const metadata: Metadata = { title: "Historical results" };

const TONE_TEXT = { better: "text-fairway-400", worse: "text-clay-400", neutral: "text-text" } as const;

export default async function HistoricalPage({ searchParams }: PageProps<"/historical">) {
  const season = seasonParam((await searchParams).season);
  const loaded = await attempt(() => Promise.all([
    api.timeline(season, "round_totals"), api.historicalEvents(season), api.historicalPlayers(season), api.dataset()]));
  if (!loaded.ok) return <ApiErrorState {...loaded.error} />;
  const [{ data: timeline }, { data: events }, { data: players }, { data: status }] = loaded.data;
  const seasons = status.coverage.seasons.filter((s) => s.data_granularity === "round_totals" || s.data_granularity === "both").map((s) => s.label);
  const byEvent = new Map(timeline.events.map((e) => [e.event_id, e]));

  return (
    <div className="fade-in space-y-6">
      <PageHeader eyebrow="Official results, 2021–23" title="Historical results"
        description="Round totals from the official UC Davis result PDFs. There are no hole scores for these seasons, so this data is kept apart from the 2024–25 hole-by-hole analytics. Values are exactly as printed."
        actions={<SeasonFilter seasons={seasons} current={season} basePath="/historical" />} />

      {timeline.seasons.length ? (
        <section aria-label="Season comparison" className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {timeline.seasons.map((s) => {
            const finish = describeEstimate(s.average_finish_percentile, (v) => percent(v), "event");
            const vs = describeEstimate(s.average_round_vs_field, (v) => signed(v), "event");
            return (
              <div key={s.period} className="surface rounded-2xl p-5">
                <div className="flex items-center justify-between">
                  <p className="num text-[16px] font-medium">{s.period}</p>
                  <p className="text-[12px] text-text-faint">{plural(s.n_events, "event")} · best {s.best_finish ?? "—"}</p>
                </div>
                <dl className="mt-4 grid grid-cols-2 gap-4">
                  <div><dt className="eyebrow">Avg finish percentile</dt><dd className="num mt-1 text-[22px]">{finish.value}</dd><dd className="mt-1 text-[12px] text-text-faint">{finish.detail}</dd></div>
                  <div><dt className="eyebrow">Strokes vs field / rd</dt><dd className={cn("num mt-1 text-[22px]", TONE_TEXT[tone(s.average_round_vs_field.mean)])}>{vs.value}</dd><dd className="mt-1 text-[12px] text-text-faint">{vs.detail}</dd></div>
                </dl>
                {finish.limited ? <div className="mt-3"><LimitedSampleBadge /></div> : null}
              </div>
            );
          })}
        </section>
      ) : null}
      {!season && status.coverage.missing_seasons.includes("2023-24") ? (
        <p className="text-[12.5px] text-text-faint">2023-24 has no stored results: it is missing, not empty. Official PDFs could not fill it (coverage audit in docs/data-sources.md).</p>
      ) : null}

      <Card>
        <CardHeader title="Events" description="UC Davis team result in each event. ‘Reviewed’ events needed a documented decision before loading, such as a weather-shortened event or a printed total that differs from its rounds; point at the badge to read it." />
        <CardBody>
          {events.length === 0 ? <EmptyState title="No historical events in this season" /> : (
            <Table>
              <thead><tr><Th>Date</Th><Th>Event</Th><Th numeric>Finish</Th><Th numeric>Rounds</Th><Th numeric>Total</Th><Th numeric>To par</Th><Th>Status</Th></tr></thead>
              <tbody>
                {events.map((e) => (
                  <tr key={e.event_id} className="transition-colors hover:bg-white/[0.02]">
                    <Td className="num whitespace-nowrap text-text-dim">{dateRange(e.start_date, e.end_date)}</Td>
                    <Td>
                      <Link href={`/historical/${e.event_id}`} className="font-medium text-text hover:text-gold-300">{e.name}</Link>
                      <p className="mt-0.5 truncate text-[11.5px] text-text-faint">{e.course ?? e.venue ?? ""}</p>
                    </Td>
                    <Td numeric>{e.uc_davis_finish ?? "—"}<span className="text-text-faint"> / {e.field_size}</span></Td>
                    <Td numeric className="text-text-dim">{e.uc_davis_round_strokes.map((s) => s ?? "—").join(" · ")}</Td>
                    <Td numeric>{e.uc_davis_total_strokes ?? "—"}</Td>
                    <Td numeric className="text-text-dim">{toPar(e.uc_davis_total_to_par)}</Td>
                    <Td>
                      <div className="flex flex-wrap gap-1">
                        <Badge tone={e.review_status === "validated" ? "green" : "neutral"} title={e.review_note ? reviewDecisions(e.review_note).map((d) => d.text).join(" ") : undefined}>{e.review_status === "validated" ? "Validated" : "Reviewed"}</Badge>
                        {e.unresolved_entry_count ? <Badge tone="amber" title="UC Davis results whose identity is held">{e.unresolved_entry_count} held</Badge> : null}
                        {byEvent.get(e.event_id)?.data_quality.length ? <Badge tone="amber">Data note</Badge> : null}
                      </div>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Players" description="Recorded round totals of roster players. Each event is one independent unit; held identities are never included." />
        <CardBody>
          {players.length === 0 ? <EmptyState title="No round totals in this season" /> : (
            <Table>
              <thead><tr><Th>Player</Th><Th numeric>Events</Th><Th numeric>Rounds</Th><Th numeric>Scoring avg</Th><Th>Interval</Th><Th numeric>Avg to par</Th></tr></thead>
              <tbody>
                {players.map((p) => {
                  const average = describeEstimate(p.summary.scoring_average, (v) => fixed(v), "event");
                  return (
                    <tr key={p.player_id} className="hover:bg-white/[0.02]">
                      <Td><Link href={`/players/${p.player_id}`} className="text-text hover:text-gold-300">{p.name}</Link></Td>
                      <Td numeric className="text-text-dim">{p.events}</Td>
                      <Td numeric className="text-text-dim">{p.rounds}</Td>
                      <Td numeric>{average.value}</Td>
                      <Td className="text-[12px] text-text-faint">{average.limited ? <LimitedSampleBadge /> : average.detail.replace(/ · .*$/, "")}</Td>
                      <Td numeric className="text-text-dim">{signed(p.summary.average_to_par.mean)}</Td>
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
