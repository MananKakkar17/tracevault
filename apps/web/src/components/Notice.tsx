import { TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

/** Problems and blocked states: amber with a warning icon. */
export function Notice({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg bg-warn-bg px-4 py-3 text-warn">
      <TriangleAlert aria-hidden className="mt-0.5 size-4.5 shrink-0" />
      <div className="min-w-0 flex-1 text-sm">{children}</div>
      {action}
    </div>
  );
}
