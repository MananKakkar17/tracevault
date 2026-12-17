/** Who did what, newest first. Administrators only; the server enforces it. */

import { useQuery } from "@tanstack/react-query";
import { Ban, Check, CircleHelp, Gauge, LogIn, LogOut, type LucideIcon, RotateCw, Zap } from "lucide-react";
import { useState } from "react";

import { Notice } from "../components/Notice";
import { api, type AuditEntry, type AuditView } from "../lib/api";
import { allowed, FEATURES } from "../lib/nav";
import { useMe } from "../lib/session";
import { Upcoming } from "./Upcoming";

const FEATURE = FEATURES.find((f) => f.path === "/audit")!;

const VIEWS: { view: AuditView; label: string }[] = [
  { view: "all", label: "Everything" },
  { view: "questions", label: "Questions" },
  { view: "blocked", label: "Blocked" },
  { view: "flagged", label: "Flagged" },
  { view: "sign_ins", label: "Sign-ins" },
];

type Happened = { label: string; icon: LucideIcon; tone: string };

const PLAIN = "bg-paper text-muted";
const ALARM = "bg-warn-bg text-warn";

function happened(entry: AuditEntry): Happened {
  if (entry.event === "login") return { label: "Signed in", icon: LogIn, tone: PLAIN };
  if (entry.event === "logout") return { label: "Signed out", icon: LogOut, tone: PLAIN };
  if (entry.event === "login_failed") return { label: "Failed sign-in", icon: Ban, tone: ALARM };
  return {
    answered: { label: "Answered", icon: Check, tone: PLAIN },
    cached: { label: "Answered from memory", icon: Zap, tone: PLAIN },
    not_found: { label: "Not found", icon: CircleHelp, tone: PLAIN },
    blocked: { label: "Blocked", icon: Ban, tone: ALARM },
    limited: { label: "Daily limit reached", icon: Gauge, tone: ALARM },
    error: { label: "Failed", icon: RotateCw, tone: ALARM },
  }[entry.outcome ?? "error"];
}

/** A security note in words. */
function explain(flag: string): string {
  const [kind, detail] = flag.split(":");
  if (kind === "rule") return `Matched an attack rule (${detail.replace(/_/g, " ")})`;
  if (kind === "classifier") return `Prompt Guard suspects an attack (score ${detail}). It was not blocked.`;
  if (kind === "planted_text") return `Removed planted instructions from ${detail}`;
  if (kind === "output") return `The answer was withheld (${detail.replace(/_/g, " ")})`;
  return flag;
}

export default function Audit() {
  const { data: me } = useMe();
  if (me && !allowed(me.role, FEATURE)) return <Upcoming feature={FEATURE} />;
  return <Log />;
}

function Log() {
  const [view, setView] = useState<AuditView>("all");
  const { data, error, isPending, isFetching, refetch } = useQuery({
    queryKey: ["audit", view],
    queryFn: () => api.audit(view),
    staleTime: 0,
  });

  return (
    <div className="p-5 lg:p-8">
      <title>Audit log in TraceVault</title>
      <h1 className="text-2xl font-bold">Audit log</h1>
      <p className="mt-1 text-muted">The latest 200 events. Answers are not stored, only which documents were read.</p>

      <div className="mt-6 flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Show" className="flex flex-wrap gap-1">
          {VIEWS.map((v) => (
            <button
              key={v.view}
              type="button"
              aria-pressed={view === v.view}
              onClick={() => setView(v.view)}
              className={view === v.view ? "btn bg-ink text-paper" : "btn-quiet"}
            >
              {v.label}
            </button>
          ))}
        </div>
        <button type="button" onClick={() => refetch()} disabled={isFetching} className="btn-quiet">
          <RotateCw aria-hidden className={`size-4 ${isFetching ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      <div className="mt-5">
        {error && <Notice>{error.message}</Notice>}
        {isPending && <p className="text-muted">Loading the log</p>}
        {data?.length === 0 && <p className="text-muted">Nothing of this kind has happened yet.</p>}
        {data && data.length > 0 && (
          <ul className="divide-y divide-line rounded-xl border border-line bg-white">
            {data.map((entry, index) => (
              <Row key={`${entry.at}-${index}`} entry={entry} />
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function Row({ entry }: { entry: AuditEntry }) {
  const { label, icon: Icon, tone } = happened(entry);
  return (
    <li className="grid gap-x-6 gap-y-2 px-4 py-3 text-sm lg:grid-cols-[11rem_1fr_13rem]">
      <div>
        <p className="font-semibold wrap-anywhere">{entry.user_id}</p>
        <p className="text-muted tabular-nums">{new Date(entry.at).toLocaleString()}</p>
      </div>
      <div className="min-w-0 space-y-1">
        {entry.question && <p className="wrap-anywhere">{entry.question}</p>}
        {entry.documents.length > 0 && (
          <p className="text-muted tabular-nums wrap-anywhere">Read {entry.documents.join(", ")}</p>
        )}
        {entry.flags.map((flag) => (
          <p key={flag} className="font-medium text-warn wrap-anywhere">
            {explain(flag)}
          </p>
        ))}
      </div>
      <p className="lg:justify-self-end">
        <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${tone}`}>
          <Icon aria-hidden className="size-3.5" />
          {label}
        </span>
      </p>
    </li>
  );
}
