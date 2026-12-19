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
    about: "Ask one question and compare what an employee, a manager and an admin would get.",
  },
  {
    path: "/evals",
    label: "Evaluations",
    icon: ChartNoAxesColumn,
    minRole: "admin",
    about: "Search quality, answer checks and attack test results.",
  },
  {
    path: "/audit",
    label: "Audit log",
    icon: ScrollText,
    minRole: "admin",
    about: "Who asked what, which documents were used, and what was blocked.",
  },
  {
    path: "/admin",
    label: "Admin",
    icon: Users,
    minRole: "admin",
    about: "Add people, change their role and department, and reset passwords.",
  },
];

export function allowed(role: Role, feature: Feature): boolean {
  return RANK[role] >= RANK[feature.minRole];
}
