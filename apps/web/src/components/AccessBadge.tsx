import { Building2, Globe, ShieldCheck, UserRoundCog } from "lucide-react";

import type { DocumentInfo } from "../lib/api";

const LEVELS = {
  all_staff: { label: "All staff", icon: Globe, tone: "bg-paper text-muted" },
  department: { label: "Department", icon: Building2, tone: "bg-ember/15 text-warn" },
  managers: { label: "Managers", icon: UserRoundCog, tone: "bg-crimson/10 text-crimson-deep" },
  admin_only: { label: "Admin only", icon: ShieldCheck, tone: "bg-ink text-paper" },
} as const;

export function AccessBadge({ level }: { level: DocumentInfo["access_level"] }) {
  const { label, icon: Icon, tone } = LEVELS[level];
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold whitespace-nowrap ${tone}`}
    >
      <Icon aria-hidden className="size-3.5" />
      {label}
    </span>
  );
}
