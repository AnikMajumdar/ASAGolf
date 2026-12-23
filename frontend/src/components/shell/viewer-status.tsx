import { viewerSummary } from "@/lib/access";
import { api } from "@/lib/api";
import { attempt } from "@/lib/load";

import { Skeleton } from "../ui/states";

/** Who the API takes the viewer to be (from /me), so the shell can say why something is not available. */
export async function ViewerStatus() {
  const loaded = await attempt(() => api.me());
  if (!loaded.ok) {
    const title = loaded.error.status === 401 ? "Not signed in" : "Account unknown";
    return (
      <div className="rounded-xl border border-line bg-white/[0.02] p-3.5">
        <p className="eyebrow">Account</p>
        <p className="mt-1.5 text-[12.5px] text-text">{title}</p>
      </div>
    );
  }
  const { title, detail } = viewerSummary(loaded.data);
  return (
    <div className="rounded-xl border border-line bg-white/[0.02] p-3.5" data-testid="viewer-status">
      <p className="eyebrow">Account</p>
      <p className="mt-1.5 text-[12.5px] capitalize text-text">{title}</p>
      <p className="mt-1 text-[11.5px] text-text-faint">{detail}</p>
    </div>
  );
}

export function ViewerStatusSkeleton() {
  return <Skeleton className="h-[74px]" />;
}
