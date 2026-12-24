import { Skeleton } from "@/components/ui/states";

export default function Loading() {
  return (
    <div aria-busy className="space-y-6">
      <Skeleton className="h-16 w-72" />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-[132px]" />)}
      </div>
      <Skeleton className="h-[380px]" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-[260px]" />
        <Skeleton className="h-[260px]" />
      </div>
    </div>
  );
}
