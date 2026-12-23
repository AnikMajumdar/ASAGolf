import type { Metadata } from "next";
import Link from "next/link";

import { FilterPills } from "@/components/filter-pills";
import { SeasonFilter } from "@/components/season-filter";
import { Badge, DatasetBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { ApiErrorState, EmptyState } from "@/components/ui/states";
import { Table, Td, Th } from "@/components/ui/table";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateRange, signed, toPar, tone } from "@/lib/format";
import { attempt, seasonParam } from "@/lib/load";
import { eventHref } from "@/lib/timeline";

export const metadata: Metadata = { title: "Tournaments" };

const TONE_TEXT = { better: "text-fairway-400", worse: "text-clay-400", neutral: "text-text-dim" } as const;

export default async function TournamentsPage({ searchParams }: PageProps<"/tournaments">) {
  const query = await searchParams;
  const season = seasonParam(query.season);
  const raw = Array.isArray(query.data) ? query.data[0] : query.data;
  const dataset = raw === "hole_level" || raw === "round_totals" ? raw : undefined;
  const loaded = await attempt(() => Promise.all([api.timeline(season, dataset, "desc"), api.dataset()]));
  if (!loaded.ok) return <ApiErrorState {...loaded.error} />;
  const [{ data: timeline }, { data: status }] = loaded.data;
  const seasons = status.coverage.seasons.filter((s) => s.data_granularity !== "none").map((s) => s.label);

  return (
    <div className="fade-in space-y-6">
      <PageHeader eyebrow="Results" title="Tournaments"
        description="Every UC Davis team result, newest first. Hole-by-hole events link to scorecards; round-total events link to the official result."
        actions={<>
          <FilterPills name="data" label="Data filter" basePath="/tournaments" params={{ season }} current={dataset}
            options={[{ label: "All data" }, { value: "hole_level", label: "Hole-by-hole" }, { value: "round_totals", label: "Round totals" }]} />
          <SeasonFilter seasons={seasons} current={season} basePath="/tournaments" params={{ data: dataset }} />
        </>} />
      <Card>
        <CardHeader title={`${timeline.events.length} ${timeline.events.length === 1 ? "event" : "events"}`}
          description="Finish is the team’s position in the field. Strokes vs field: team strokes per round minus the other teams’ average." />
        <CardBody>
          {timeline.events.length === 0 ? (
            <EmptyState title="No events match these filters">{season ? `${season} has no stored events of this kind.` : null}</EmptyState>
          ) : (
            <Table>
              <thead>
                <tr><Th>Date</Th><Th>Event</Th><Th>Data</Th><Th numeric>Finish</Th><Th numeric>Total</Th><Th numeric>To par</Th><Th numeric>Vs field / rd</Th></tr>
              </thead>
              <tbody>
                {timeline.events.map((e) => (
                  <tr key={e.event_id} className="transition-colors hover:bg-white/[0.02]">
                    <Td className="num whitespace-nowrap text-text-dim">{dateRange(e.start_date, e.end_date)}</Td>
                    <Td>
                      <Link href={eventHref(e)} className="font-medium text-text hover:text-gold-300">{e.name}</Link>
                      <p className="mt-0.5 flex flex-wrap items-center gap-2 text-[11.5px] text-text-faint">
                        <span className="num">{e.season}</span>{e.venue ? <span className="truncate">{e.venue}</span> : null}
                        {e.data_quality.length ? <Badge tone="amber" title={e.data_quality.map((n) => n.message).join(" ")}>Data note</Badge> : null}
                      </p>
                    </Td>
                    <Td><DatasetBadge dataset={e.dataset} /></Td>
                    <Td numeric>{e.finish_label ?? "—"}<span className="text-text-faint"> / {e.field_size}</span></Td>
                    <Td numeric>{e.total_strokes ?? "—"}</Td>
                    <Td numeric className="text-text-dim">{toPar(e.total_to_par)}</Td>
                    <Td numeric className={cn(TONE_TEXT[tone(e.average_strokes_vs_field)])}>{signed(e.average_strokes_vs_field)}</Td>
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
