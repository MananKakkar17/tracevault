/** Every feature of the app, visible to everyone. A role that may not use one sees a lock.
 *  The lock is only a signpost: the server enforces the rules. */

import {
  ChartNoAxesColumn,
  Files,
  type LucideIcon,
  MessageSquareText,
  ScrollText,
  Users,
  VenetianMask,
} from "lucide-react";

import type { Role } from "./api";

export type Feature = {
  path: string;
  label: string;
  icon: LucideIcon;
  minRole: Role;
  about: string;
  phase?: number; // set while the feature is still to be built
};

const RANK: Record<Role, number> = { employee: 0, manager: 1, admin: 2 };

export const FEATURES: Feature[] = [
  { path: "/ask", label: "Ask", icon: MessageSquareText, minRole: "employee", about: "Ask questions and get cited answers." },
  { path: "/documents", label: "Documents", icon: Files, minRole: "employee", about: "Browse everything you are allowed to read." },
  {
    path: "/role-lens",
    label: "Role lens",
    icon: VenetianMask,
    minRole: "admin",
    phase: 6,
    about: "Ask one question and compare what an employee, a manager and an admin would get.",
  },
  {
    path: "/evals",
    label: "Evaluations",
    icon: ChartNoAxesColumn,
    minRole: "admin",
    phase: 6,
    about: "Search quality and leak test scores over time.",
  },
  {
    path: "/audit",
    label: "Audit log",
    icon: ScrollText,
    minRole: "admin",
    phase: 5,
    about: "Who asked what, which documents were used, and what was blocked.",
  },
  {
    path: "/admin",
    label: "Admin",
    icon: Users,
    minRole: "admin",
    phase: 6,
    about: "Upload documents, set who may read them and manage people.",
  },
];

export function allowed(role: Role, feature: Feature): boolean {
  return RANK[role] >= RANK[feature.minRole];
}
