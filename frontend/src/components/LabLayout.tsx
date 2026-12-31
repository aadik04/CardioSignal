import type { ReactNode } from "react";

/** Configuration on the left, results on the right; stacked on narrow screens. */
export function LabLayout({ controls, children }: { controls: ReactNode; children: ReactNode }) {
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
      <div className="min-w-0 space-y-4">{controls}</div>
      <div className="min-w-0 space-y-4">{children}</div>
    </div>
  );
}
