import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { attempt } from "@/lib/load";

import { Skeleton } from "../ui/states";

const BASIS = {
  load_history: "From the load history",
  source_documents: "From ingestion times",
  none: "No data loaded",
} as const;

/** The dataset version in the sidebar, so every view states how current its data is. */
export async function DataStatus() {
  const loaded = await attempt(() => api.dataset());
  if (!loaded.ok) {
    const denied = loaded.error.status === 401 || loaded.error.status === 403;
    return (
      <div className={denied ? "rounded-xl border border-line bg-white/[0.02] p-3.5" : "rounded-xl border border-clay-400/20 bg-clay-400/[0.04] p-3.5"}>
        <p className={denied ? "eyebrow" : "eyebrow text-clay-300"}>{denied ? "Data status" : "API offline"}</p>
        <p className="mt-1.5 text-[12px] text-text-dim">{denied ? "Not available for this account." : "Data cannot be loaded."}</p>
      </div>
    );
  }
  const data = loaded.data.data;
  return (
    <div className="rounded-xl border border-line bg-white/[0.02] p-3.5">
      <p className="eyebrow">Data last changed</p>
      <p className="num mt-1.5 text-[12.5px] text-text">{dateTime(data.data_version)}</p>
      <p className="mt-1 text-[11.5px] text-text-faint">{BASIS[data.version_basis]}</p>
      {data.coverage.latest_season_with_data ? (
        <p className="mt-2 text-[11.5px] leading-4 text-text-faint">
          Latest season with data: <span className="num text-text-dim">{data.coverage.latest_season_with_data}</span>
        </p>
      ) : null}
    </div>
  );
}

export function DataStatusSkeleton() {
  return <Skeleton className="h-[92px]" />;
}
