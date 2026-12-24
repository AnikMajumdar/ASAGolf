import type { Metadata } from "next";
import Link from "next/link";

import { TeamTimelineChart } from "@/components/charts/team-timeline-chart";
import { CoverageStrip } from "@/components/coverage-strip";
import { describeEstimate, LimitedSampleBadge } from "@/components/estimate";
import { SeasonFilter } from "@/components/season-filter";
import { Badge, DatasetBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Stat } from "@/components/ui/stat";
import { ApiErrorState, EmptyState } from "@/components/ui/states";
import { api, type Schemas } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateTime, fixed, percent, plural, shortDate, signed, tone } from "@/lib/format";
import { attempt, seasonParam } from "@/lib/load";
import { eventHref, timelinePoints } from "@/lib/timeline";

export const metadata: Metadata = { title: "Overview" };

const TONE_TEXT = { better: "text-fairway-400", worse: "text-clay-400", neutral: "text-text-dim" } as const;

export default async function OverviewPage({ searchParams }: PageProps<"/">) {
  const season = seasonParam((await searchParams).season);
  const loaded = await attempt(() =>
    Promise.all([api.timeline(season), api.dataset(), api.players(season), api.historicalPlayers(season)]));
  if (!loaded.ok) return <ApiErrorState {...loaded.error} />;
  const [{ data: timeline }, { data: dataset }, { data: players }, { data: historicalPlayers }] = loaded.data;

  const withData = dataset.coverage.seasons.filter((s) => s.data_granularity !== "none").map((s) => s.label);
  const overall = timeline.overall;
  const events = timeline.events;
  const counts = { round_totals: events.filter((e) => e.dataset === "round_totals").length, hole_level: events.filter((e) => e.dataset === "hole_level").length };
  const finish = describeEstimate(overall.average_finish_percentile, (v) => percent(v), "event");
  const vsField = describeEstimate(overall.average_round_vs_field, (v) => signed(v), "event");
  const recent = [...events].sort((a, b) => b.start_date.localeCompare(a.start_date)).slice(0, 6);

  return (
    <div className="fade-in space-y-6">
      <PageHeader
        eyebrow="UC Davis Women’s Golf"
        title="Team overview"
        description={season
          ? <>Season <span className="num text-text">{season}</span>. Team results are compared with each event’s field at team level.</>
          : <>Every season with data, 2021–22 to {dataset.coverage.latest_season_with_data ?? "—"}. Round totals come from official result PDFs; 2024–25 is hole by hole.</>}
        actions={<SeasonFilter seasons={withData} current={season} basePath="/" />}
      />

      {events.length === 0 ? (
        <>
          <EmptyState title={season ? `No tournament data for ${season}` : "No tournament data yet"}>
            {season ? "This season has no stored events. It is shown as missing, not as zero." : "Load data with the ingest or historical loaders."}
          </EmptyState>
          <Card>
            <CardHeader eyebrow="Data" title="Coverage" description="Seasons without data are shown as missing. Nothing is filled in." />
            <CardBody><CoverageStrip coverage={dataset.coverage} /></CardBody>
          </Card>
        </>
      ) : (
        <>
          <section aria-label="Key figures" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="Events" value={overall.n_events}
              detail={[counts.round_totals && plural(counts.round_totals, "round-total event"), counts.hole_level && plural(counts.hole_level, "hole-by-hole event")].filter(Boolean).join(" · ")} />
            <Stat label="Avg finish percentile" value={finish.value} detail={finish.detail}
              badge={finish.limited ? <LimitedSampleBadge /> : undefined} />
            <Stat label="Strokes vs field / round" value={vsField.value} tone={tone(overall.average_round_vs_field.mean)} detail={vsField.detail}
              badge={vsField.limited ? <LimitedSampleBadge /> : undefined} />
            <Stat label="Best finish" value={overall.best_finish ?? "—"}
              detail={`${plural(overall.wins, "win")} · ${overall.top_three} top-3 ${overall.top_three === 1 ? "finish" : "finishes"}`} />
          </section>

          <Card>
            <CardHeader eyebrow="Team level" title="Team results over time"
              description="Each point is one event. Strokes versus the field compare team totals with the other teams’ average, not individual players." />
            <CardBody>
              <TeamTimelineChart points={timelinePoints(events, season ? undefined : dataset.coverage)} />
            </CardBody>
          </Card>
        </>
      )}

      {events.length === 0 ? null : <>
      {!season ? (
        <section aria-label="Seasons" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {dataset.coverage.seasons.map((s) => {
            const summary = timeline.seasons.find((p) => p.period === s.label);
            return summary ? <SeasonCard key={s.label} summary={summary} /> : <MissingSeasonCard key={s.label} label={s.label} current={s.label === dataset.coverage.current_season} />;
          })}
        </section>
      ) : null}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader title="Recent results" description="Newest first. Finish is the team’s position in the field." />
          <CardBody className="pt-2">
            {recent.length === 0 ? <EmptyState title="No events" /> : (
              <ul className="divide-y divide-line">
                {recent.map((e) => (
                  <li key={e.event_id}>
                    <Link href={eventHref(e)} className="group -mx-2 flex items-center gap-4 rounded-lg px-2 py-3 transition-colors hover:bg-white/[0.025]">
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[13.5px] font-medium text-text group-hover:text-gold-300">{e.name}</p>
                        <p className="mt-0.5 flex flex-wrap items-center gap-2 text-[12px] text-text-faint">
                          <span className="num">{shortDate(e.start_date)}</span><DatasetBadge dataset={e.dataset} />
                          {e.data_quality.length ? <Badge tone="amber" title={e.data_quality.map((n) => n.message).join(" ")}>Data note</Badge> : null}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="num text-[15px] text-text">{e.finish_label ?? "—"}<span className="text-[12px] text-text-faint"> / {e.field_size}</span></p>
                        <p className={cn("num text-[12px]", TONE_TEXT[tone(e.average_strokes_vs_field)])}>{signed(e.average_strokes_vs_field)} vs field</p>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader eyebrow="Data" title="Coverage and freshness"
            description="Seasons without data are shown as missing. Nothing is filled in." />
          <CardBody className="space-y-5">
            <CoverageStrip coverage={dataset.coverage} />
            <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-[12.5px]">
              <div><dt className="text-text-faint">Data last changed</dt><dd className="num mt-0.5 text-text">{dateTime(dataset.data_version)}</dd></div>
              <div><dt className="text-text-faint">Current season</dt><dd className="num mt-0.5 text-text">{dataset.coverage.current_season}</dd></div>
              <div className="col-span-2"><dt className="text-text-faint">Seasons with no data</dt>
                <dd className="num mt-0.5 text-text-dim">{dataset.coverage.missing_seasons.join(", ") || "None"}</dd></div>
              <div className="col-span-2"><dt className="text-text-faint">Load history</dt>
                <dd className="mt-0.5 text-text-dim">{dataset.load_history_available ? `${plural(dataset.recent_loads.length, "recent load")} recorded` : "Not available on this database yet; the version comes from ingestion times."}</dd></div>
            </dl>
          </CardBody>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <PlayersCard title="Round totals" description="Official PDFs, 2021–23. Strokes per round; each event is one unit."
          rows={historicalPlayers.map((p) => ({ id: p.player_id, name: p.name, sample: `${plural(p.events, "event")} · ${p.rounds} rds`, average: p.summary.scoring_average, toPar: p.summary.average_to_par.mean, n: p.rounds }))} />
        <PlayersCard title="Hole-by-hole rounds" description="Clippd, 2024–25. Strokes per round and average to par."
          rows={players.comparison.players.map((p) => ({ id: p.player_id, name: p.player_name, sample: `${p.n_rounds} rds`, average: p.scoring_average, toPar: p.average_to_par.mean, n: p.n_rounds }))} />
      </div>
      </>}
    </div>
  );
}

function SeasonCard({ summary }: { summary: Schemas["TeamPeriodSummary"] }) {
  const finish = describeEstimate(summary.average_finish_percentile, (v) => percent(v), "event");
  const vs = describeEstimate(summary.average_round_vs_field, (v) => signed(v), "event");
  return (
    <Link href={`/?season=${summary.period}`} scroll={false} className="surface group block rounded-2xl p-5 transition-colors hover:border-line-strong">
      <div className="flex items-center justify-between gap-2">
        <p className="num text-[15px] font-medium text-text group-hover:text-gold-300">{summary.period}</p>
        <div className="flex gap-1">{summary.datasets.map((d) => <DatasetBadge key={d} dataset={d} />)}</div>
      </div>
      <dl className="mt-4 grid grid-cols-3 gap-3">
        <div><dt className="eyebrow">Events</dt><dd className="num mt-1 text-[18px] text-text">{summary.n_events}</dd></div>
        <div><dt className="eyebrow">Finish pct</dt><dd className="num mt-1 text-[18px] text-text">{finish.value}</dd></div>
        <div><dt className="eyebrow">Vs field</dt><dd className={cn("num mt-1 text-[18px]", TONE_TEXT[tone(summary.average_round_vs_field.mean)])}>{vs.value}</dd></div>
      </dl>
      <p className="mt-3 flex flex-wrap items-center gap-2 text-[12px] text-text-faint">
        Best {summary.best_finish ?? "—"} · {plural(summary.top_three, "top-3 finish", "top-3 finishes")}
        {finish.limited ? <LimitedSampleBadge /> : null}
      </p>
    </Link>
  );
}

function MissingSeasonCard({ label, current }: { label: string; current: boolean }) {
  return (
    <div className="rounded-2xl border border-dashed border-line p-5">
      <p className="num text-[15px] font-medium text-text-dim">{label}</p>
      <p className="mt-4 text-[13px] text-text-faint">{current ? "Current season. No results loaded yet." : "No data for this season."}</p>
      <p className="mt-1 text-[12px] text-text-faint">No results from an approved official source are loaded for it. Shown as missing, not as zero.</p>
    </div>
  );
}

type PlayerRow = { id: number; name: string; sample: string; average: Schemas["Estimate"]; toPar: number | null | undefined; n: number };

function PlayersCard({ title, description, rows }: { title: string; description: string; rows: PlayerRow[] }) {
  const sorted = [...rows].sort((a, b) => b.n - a.n || a.name.localeCompare(b.name));
  return (
    <Card>
      <CardHeader eyebrow="Players" title={title} description={description} />
      <CardBody className="pt-2">
        {sorted.length === 0 ? <EmptyState title="No rounds in this scope" /> : (
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-left text-[11px] uppercase tracking-[0.12em] text-text-faint">
                <th className="py-2 font-medium">Player</th><th className="hidden py-2 font-medium sm:table-cell">Sample</th>
                <th className="py-2 text-right font-medium">Avg</th><th className="py-2 text-right font-medium">To par</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {sorted.map((p) => (
                <tr key={p.id}>
                  <td className="py-2.5"><Link href={`/players/${p.id}`} className="text-text hover:text-gold-300">{p.name}</Link></td>
                  <td className="num hidden py-2.5 text-text-dim sm:table-cell">{p.sample}</td>
                  <td className="num py-2.5 text-right text-text">{fixed(p.average.mean)}</td>
                  <td className={cn("num py-2.5 text-right", TONE_TEXT[tone(p.toPar)])}>{p.toPar === null || p.toPar === undefined ? "—" : signed(p.toPar)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </CardBody>
    </Card>
  );
}
