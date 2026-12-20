/** Who did what, newest first. Administrators only; the server enforces it. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Ban,
  Check,
  CircleHelp,
  Eraser,
  Gauge,
  KeyRound,
  LogIn,
  LogOut,
  type LucideIcon,
  RotateCw,
  ShieldCheck,
  Trash2,
  UserCog,
  Zap,
} from "lucide-react";
import { useState } from "react";

import { AdminOnly } from "../components/AdminOnly";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Notice } from "../components/Notice";
import { api, ApiError, type AuditEntry, type AuditView } from "../lib/api";
import { useMe } from "../lib/session";

const VIEWS: { view: AuditView; label: string }[] = [
  { view: "all", label: "Everything" },
  { view: "questions", label: "Questions" },
  { view: "blocked", label: "Blocked" },
  { view: "flagged", label: "Flagged" },
  { view: "sign_ins", label: "Sign-ins" },
  { view: "admin", label: "Admin actions" },
];

type Happened = { label: string; icon: LucideIcon; tone: string };

const PLAIN = "bg-paper text-muted";
const ALARM = "bg-warn-bg text-warn";

const EVENTS: Partial<Record<AuditEntry["event"], Happened>> = {
  login: { label: "Signed in", icon: LogIn, tone: PLAIN },
  logout: { label: "Signed out", icon: LogOut, tone: PLAIN },
  login_failed: { label: "Failed sign-in", icon: Ban, tone: ALARM },
  password_changed: { label: "Changed password", icon: KeyRound, tone: PLAIN },
  user_added: { label: "Added a person", icon: UserCog, tone: PLAIN },
  user_changed: { label: "Changed a person", icon: UserCog, tone: PLAIN },
  password_reset: { label: "Reset a password", icon: KeyRound, tone: PLAIN },
  audit_cleared: { label: "Cleared history", icon: Eraser, tone: ALARM },
  lens: { label: "Compared people", icon: ShieldCheck, tone: PLAIN },
  evals_run: { label: "Ran the search check", icon: Check, tone: PLAIN },
};

function happened(entry: AuditEntry): Happened {
  const other = EVENTS[entry.event];
  if (other) return other;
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
  return (
    <AdminOnly path="/audit">
      <Log />
    </AdminOnly>
  );
}

function Log() {
  const client = useQueryClient();
  const { data: me } = useMe();
  const [view, setView] = useState<AuditView>("all");
  const [clearing, setClearing] = useState(false);
  const [removed, setRemoved] = useState<number | null>(null);
  const [days, setDays] = useState("90");
  const { data, error, isPending, isFetching, refetch } = useQuery({
    queryKey: ["audit", view],
    queryFn: () => api.audit(view),
    staleTime: 0,
  });
  const clear = useMutation({
    mutationFn: () => api.clearAudit(days === "all" ? null : Number(days)),
    onSuccess: ({ removed: count }) => {
      setRemoved(count);
      setClearing(false);
      void client.invalidateQueries({ queryKey: ["audit"] });
    },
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
        <button
          type="button"
          disabled={me?.is_demo}
          title={me?.is_demo ? "Switched off in the read-only demo" : undefined}
          onClick={() => setClearing(true)}
          className="btn-quiet disabled:opacity-50 lg:ml-auto"
        >
          <Trash2 aria-hidden className="size-4" />
          Clear history
        </button>
      </div>

      {removed !== null && (
        <p role="status" className="mt-4 rounded-lg bg-paper px-4 py-3 text-sm font-medium">
          Removed {removed} {removed === 1 ? "entry" : "entries"}. A note that you did this stays in the log.
        </p>
      )}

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

      {clearing && (
        <ConfirmDialog
          title="Clear audit history"
          confirm="Clear history"
          busy={clear.isPending}
          onConfirm={() => clear.mutate()}
          onClose={() => setClearing(false)}
        >
          <label className="block">
            <span className="mb-1.5 block text-sm font-semibold">What to remove</span>
            <select value={days} onChange={(e) => setDays(e.target.value)} className="field">
              <option value="90">Entries older than 90 days</option>
              <option value="30">Entries older than 30 days</option>
              <option value="7">Entries older than 7 days</option>
              <option value="all">Everything</option>
            </select>
          </label>
          <p className="text-sm">
            This cannot be undone. It also removes the record of what people asked and which documents they were given.
            One entry saying that you cleared the history, and when, always stays.
          </p>
          {clear.error && (
            <Notice>{clear.error instanceof ApiError ? clear.error.message : "Something went wrong. Try again."}</Notice>
          )}
        </ConfirmDialog>
      )}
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
        {entry.detail && <p className="wrap-anywhere">{entry.detail}</p>}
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
