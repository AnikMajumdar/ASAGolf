import type { Schemas } from "@/lib/api";

import { Badge } from "./ui/badge";

export type Estimate = Schemas["Estimate"];

/**
 * How a statistic should be described. An interval is shown only when the API says the estimate is `ok`
 * (at least three independent clusters); otherwise the sample is called out instead.
 */
export function describeEstimate(estimate: Estimate, format: (value: number) => string, unit: string) {
  const clusters = estimate.n_clusters;
  if (estimate.status === "no_data" || estimate.mean === null || estimate.mean === undefined) {
    return { value: "—", detail: "No data", limited: false };
  }
  const sample = `${clusters} ${clusters === 1 ? unit : `${unit}s`}`;
  if (estimate.status !== "ok" || !estimate.ci) {
    return { value: format(estimate.mean), detail: `${sample} · too few for an interval`, limited: true };
  }
  return { value: format(estimate.mean), detail: `95% CI ${format(estimate.ci.low)} to ${format(estimate.ci.high)} · ${sample}`, limited: false };
}

export function LimitedSampleBadge() {
  return <Badge tone="amber" title="Fewer than three independent events: no interval, read with care">Limited sample</Badge>;
}
