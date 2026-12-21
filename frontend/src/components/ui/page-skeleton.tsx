import { Skeleton } from "./states";

export function PageSkeleton({ table = true }: { table?: boolean }) {
  return (
    <div aria-busy className="space-y-6">
      <Skeleton className="h-16 w-80" />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-[120px]" />)}
      </div>
      {table ? <Skeleton className="h-[420px]" /> : <Skeleton className="h-[300px]" />}
    </div>
  );
}
