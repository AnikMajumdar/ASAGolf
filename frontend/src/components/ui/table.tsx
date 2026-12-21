import type { ComponentProps } from "react";

import { cn } from "@/lib/cn";

/** A quiet data table: hairline rows, small caps headers, tabular numbers in numeric cells. */
export function Table({ className, ...props }: ComponentProps<"table">) {
  return (
    <div className="-mx-5 overflow-x-auto px-5">
      <table className={cn("w-full min-w-[560px] border-collapse text-[13px]", className)} {...props} />
    </div>
  );
}

export function Th({ className, numeric, ...props }: ComponentProps<"th"> & { numeric?: boolean }) {
  return <th scope="col" className={cn("whitespace-nowrap border-b border-line py-2.5 pr-4 text-left text-[11px] font-medium uppercase tracking-[0.12em] text-text-faint last:pr-0", numeric && "text-right", className)} {...props} />;
}

export function Td({ className, numeric, ...props }: ComponentProps<"td"> & { numeric?: boolean }) {
  return <td className={cn("border-b border-line/60 py-2.5 pr-4 align-middle last:pr-0", numeric && "num text-right", className)} {...props} />;
}
