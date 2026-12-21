import type { TimelinePoint } from "@/components/charts/team-timeline-chart";

import type { Schemas } from "./api";
import { monthYear, shortDate, shortSeason } from "./format";

type Event = Schemas["TimelineEvent"];

export function eventHref(event: Pick<Event, "dataset" | "event_id">): string {
  return event.dataset === "hole_level" ? `/tournaments/${event.event_id}` : `/historical/${event.event_id}`;
}

/**
 * Chart points in date order. With coverage, every season from the first event's season to the current season
 * appears: seasons without events become explicit gap points, so the chart never joins across missing data.
 */
export function timelinePoints(events: Event[], coverage?: Schemas["Coverage"]): TimelinePoint[] {
  const point = (e: Event): TimelinePoint => ({
    key: e.event_id, tick: monthYear(e.start_date), name: e.name, season: e.season, date: shortDate(e.start_date),
    dataset: e.dataset, finish: e.finish_label, fieldSize: e.field_size, percentile: e.finish_percentile,
    vsField: e.average_strokes_vs_field,
  });
  const ordered = [...events].sort((a, b) => a.start_date.localeCompare(b.start_date) || a.event_id.localeCompare(b.event_id));
  if (!coverage || ordered.length === 0) return ordered.map(point);
  const first = ordered[0].season;
  const points: TimelinePoint[] = [];
  let gap: string[] = [];
  const closeGap = () => {
    if (!gap.length) return;
    const [from, to] = [gap[0], gap[gap.length - 1]];
    points.push({ key: `gap-${from}`, tick: gap.length === 1 ? shortSeason(from) : `${from.slice(2, 4)}–${to.slice(5)}`,
      name: null, season: gap.length === 1 ? from : `${from} to ${to}`, date: null, dataset: null, finish: null, fieldSize: null,
      percentile: null, vsField: null });
    gap = [];
  };
  for (const season of coverage.seasons) {
    if (season.label < first) continue;
    const inSeason = ordered.filter((e) => e.season === season.label);
    if (inSeason.length) {
      closeGap();
      points.push(...inSeason.map(point));
    } else {
      gap.push(season.label); // consecutive seasons without data share one gap marker
    }
  }
  closeGap();
  return points;
}
