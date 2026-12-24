import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { Badge, DatasetBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Stat } from "@/components/ui/stat";
import { ApiErrorState, EmptyState } from "@/components/ui/states";
import { Table, Td, Th } from "@/components/ui/table";
import { api, type Schemas } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateRange, plural, reviewDecisions, toPar } from "@/lib/format";
import { attempt } from "@/lib/load";

export const metadata: Metadata = { title: "Historical event" };

type Round = Schemas["HistoricalRound"];

function roundCell(rounds: Round[], number: number) {
  const round = rounds.find((r) => r.round_number === number);
  if (!round) return "—";
  return round.strokes ?? (round.status === "missing" ? "—" : round.status.slice(0, 2).toUpperCase());
}

export default async function HistoricalEventPage({ params }: PageProps<"/historical/[eventId]">) {
  const { eventId } = await params;
  if (!/^\d{4}-\d{2}-\d{2}-[a-z0-9-]{1,100}$/.test(eventId)) notFound();
  const loaded = await attempt(() => api.historicalEvent(eventId));
  if (!loaded.ok) {
    if (loaded.error.status === 404) notFound();
    return <ApiErrorState {...loaded.error} />;
  }
  const event = loaded.data.data;
  const numbers = Array.from({ length: event.rounds }, (_, i) => i + 1);
  const ucd = event.teams.find((t) => t.is_uc_davis);
  const discrepancies = event.teams.filter((t) => t.review_status === "source_discrepancy");

  return (
    <div className="fade-in space-y-6">
      <div>
        <Link href="/historical" className="text-[12.5px] text-text-faint hover:text-text">← Historical results</Link>
        <div className="mt-3">
          <PageHeader
            eyebrow={<span className="inline-flex items-center gap-2"><span className="num">{event.season}</span><DatasetBadge dataset="round_totals" />
              <Badge tone={event.review_status === "validated" ? "green" : "neutral"}>{event.review_status === "validated" ? "Validated" : "Reviewed"}</Badge></span>}
            title={event.name}
            description={<>{dateRange(event.start_date, event.end_date)}{event.venue ? ` · ${event.venue}` : ""}{event.course ? <><br />{event.course}</> : null}</>}
            actions={<a href={event.source_url} target="_blank" rel="noreferrer" className="rounded-full border border-line px-3 py-1.5 text-[12.5px] text-text-dim transition-colors hover:border-line-strong hover:text-text">Official result PDF ↗</a>} />
        </div>
      </div>

      {event.review_note ? (
        <div className="rounded-2xl border border-line bg-white/[0.02] px-5 py-4 text-[13px] leading-5 text-text-dim">
          <p className="eyebrow mb-1">Why this event needed a decision</p>
          {reviewDecisions(event.review_note).map((d, i) => (
            <p key={i} className={i ? "mt-2" : undefined}>{d.text}{d.decidedOn ? <span className="text-text-faint"> Decided <span className="num">{d.decidedOn}</span>.</span> : null}</p>
          ))}
        </div>
      ) : null}
      {discrepancies.length ? (
        <div role="note" className="rounded-2xl border border-amber-300/20 bg-amber-300/[0.04] px-5 py-4 text-[13px] leading-5 text-text-dim">
          <p className="eyebrow mb-1 text-amber-300">Source discrepancy, kept as printed</p>
          {discrepancies.map((t) => (
            <p key={t.listing_order}>{t.school_name}: printed total <span className="num text-text">{t.total_strokes}</span>, printed rounds add up to <span className="num text-text">{t.rounds_sum}</span>. Nothing is corrected.</p>
          ))}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="UC Davis finish" value={event.uc_davis_finish ?? "—"} unit={`of ${event.field_size}`} />
        <Stat label="Team total" value={event.uc_davis_total_strokes ?? "—"} unit={toPar(event.uc_davis_total_to_par)}
          detail={event.uc_davis_total_strokes === null ? "No total printed for this event" : "As printed"} />
        <Stat label="Rounds" value={event.rounds} detail={event.par_per_round ? `Par ${event.par_per_round} per round (${event.par_source})` : "No usable par"} />
        <Stat label="UC Davis results" value={event.players.length} detail={event.unresolved_entries.length ? `${plural(event.unresolved_entries.length, "more")} with identity held` : "All matched to the roster"} />
      </div>

      <Card>
        <CardHeader eyebrow="Team level" title="Team results" description="Every team row in the order printed. Other schools appear only as teams." />
        <CardBody>
          <Table>
            <thead><tr><Th numeric>Pos</Th><Th>Team</Th>{numbers.map((n) => <Th key={n} numeric>R{n}</Th>)}<Th numeric>Total</Th><Th numeric>To par</Th><Th /></tr></thead>
            <tbody>
              {event.teams.map((t) => (
                <tr key={t.listing_order} className={cn(t.is_uc_davis && "bg-gold-500/[0.06]")}>
                  <Td numeric className="text-text-dim">{t.finish_label ?? "—"}</Td>
                  <Td className={cn(t.is_uc_davis ? "font-medium text-gold-300" : "text-text")}>{t.school_name}</Td>
                  {numbers.map((n) => <Td key={n} numeric className="text-text-dim">{roundCell(t.rounds, n)}</Td>)}
                  <Td numeric>{t.total_strokes ?? "—"}</Td>
                  <Td numeric className="text-text-dim">{toPar(t.total_to_par)}</Td>
                  <Td>{t.total_minus_rounds ? <Badge tone="amber" title={t.review_note ?? undefined}>Rounds sum {t.rounds_sum}</Badge> : null}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          {ucd === undefined ? <p className="mt-3 text-[12px] text-text-faint">UC Davis has no team row in this event.</p> : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="UC Davis players" description="Matched to the official roster by name or by an approved alias." />
        <CardBody>
          {event.players.length === 0 ? <EmptyState title="No roster players in this event" /> : (
            <Table>
              <thead><tr><Th>Player</Th><Th numeric>Pos</Th>{numbers.map((n) => <Th key={n} numeric>R{n}</Th>)}<Th numeric>Total</Th><Th numeric>To par</Th></tr></thead>
              <tbody>
                {event.players.map((p) => (
                  <tr key={p.player_id} className="hover:bg-white/[0.02]">
                    <Td>
                      <Link href={`/players/${p.player_id}`} className="text-text hover:text-gold-300">{p.player_name}</Link>
                      {p.identity_basis === "alias" ? <p className="text-[11.5px] text-text-faint">Printed as “{p.name_as_printed}”</p> : null}
                    </Td>
                    <Td numeric className="text-text-dim">{p.position_text ?? "—"}</Td>
                    {numbers.map((n) => <Td key={n} numeric className="text-text-dim">{roundCell(p.rounds, n)}</Td>)}
                    <Td numeric>{p.total_strokes ?? "—"}</Td>
                    <Td numeric className="text-text-dim">{toPar(p.total_to_par)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </CardBody>
      </Card>

      {event.unresolved_entries.length ? (
        <Card>
          <CardHeader title="Results with identity held"
            description="Printed for UC Davis but not on that season’s official roster, so the identity is unconfirmed: shown as printed, never attributed to a player, and never in player statistics." />
          <CardBody>
            <Table>
              <thead><tr><Th>Name as printed</Th><Th>Status</Th><Th numeric>Pos</Th>{numbers.map((n) => <Th key={n} numeric>R{n}</Th>)}<Th numeric>Total</Th></tr></thead>
              <tbody>
                {event.unresolved_entries.map((h) => (
                  <tr key={h.name_as_printed}>
                    <Td className="text-text-dim">{h.name_as_printed}</Td>
                    <Td><Badge tone="amber" title={h.hold_reason}>Identity held</Badge></Td>
                    <Td numeric className="text-text-dim">{h.position_text ?? "—"}</Td>
                    {numbers.map((n) => <Td key={n} numeric className="text-text-dim">{roundCell(h.rounds, n)}</Td>)}
                    <Td numeric className="text-text-dim">{h.total_strokes ?? "—"}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}
