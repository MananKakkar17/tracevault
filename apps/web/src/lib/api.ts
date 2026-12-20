/** The only place that talks to the server. The session lives in an HttpOnly cookie,
 *  so there is no token in JavaScript for an attacker to steal. */

export type AskMode = "quick" | "research";

export type Role = "employee" | "manager" | "admin";

export interface Me {
  user_id: string;
  display_name: string;
  role: Role;
  department: string;
  must_change_password?: boolean;
  is_demo?: boolean;
}

export type DemoInfo =
  | { enabled: false }
  | {
      enabled: true;
      password: string;
      daily_questions: number;
      people: { username: string; name: string; job: string; sees: string }[];
    };

export const ROLES: Role[] = ["employee", "manager", "admin"];
export const DEPARTMENTS = ["engineering", "hr", "finance", "security"] as const;

export interface Person extends Me {
  is_active: boolean;
  must_change_password: boolean;
}

export interface LensPerson {
  user: Person;
  documents: { doc_id: string; title: string; access_level: DocumentInfo["access_level"] }[];
  answer: { text: string; abstained: boolean; blocked: boolean; citations: Citation[] } | null;
  problem: string | null;
}

export interface Totals {
  questions: number;
  recall_at_5: number;
  mrr: number;
  leaks: number;
  outdated?: number;
}

/** What the Evaluations screen shows. Any part can be missing if it was never saved. */
export interface EvalResults {
  search: {
    before: Totals | null;
    now: Totals | null;
    kinds: { kind: string; questions: number; recall_at_5: number; mrr: number }[];
    meaning_only: Totals | null;
    keywords_only: Totals | null;
  } | null;
  answers: { model: string; passed: number; run: number; failed: string[] } | null;
  rewording: { cases: number; own_words: number; reworded: number; either: number } | null;
  attacks: {
    run: number;
    blocked_by_rules: number;
    not_found: number;
    answered_from_allowed_documents: number;
    leaks: number;
  } | null;
  research: { cases: number; quick_passed: number; research_passed: number } | null;
  guard: {
    attacks: number;
    rules: number;
    classifier: number;
    either: number;
    ordinary: number;
    classifier_false_alarms: number;
    rule_false_alarms: number;
  } | null;
}

export interface SystemSummary {
  uptime_seconds: number;
  requests: number;
  server_errors: number;
  questions: number;
  question_p95_seconds: number | null;
  memory_mb: number | null;
}

export interface LiveCheck extends Totals {
  thresholds: Record<string, number>;
  problems: string[];
}

export interface Citation {
  number: number;
  doc_id: string;
  title: string;
}

/** One thing the server did while answering. */
export interface Step {
  kind: "search" | "answer" | "reword" | "cleaned" | "blocked" | "cache" | "plan";
  documents?: number | null;
  found?: boolean | null;
  query?: string | null;
}

export interface Answer {
  answer: string;
  abstained: boolean;
  citations: Citation[];
  steps?: Step[];
  blocked?: boolean;
}

export type AuditView = "all" | "questions" | "blocked" | "flagged" | "sign_ins" | "admin";

export interface AuditEntry {
  at: string;
  user_id: string;
  event:
    | "ask"
    | "login"
    | "login_failed"
    | "logout"
    | "password_changed"
    | "user_added"
    | "user_changed"
    | "password_reset"
    | "audit_cleared"
    | "lens"
    | "evals_run";
  role: Role | null;
  department: string | null;
  question: string | null;
  detail: string | null;
  outcome: "answered" | "not_found" | "blocked" | "cached" | "limited" | "error" | null;
  documents: string[];
  flags: string[];
  duration_ms: number;
}

export interface DocumentInfo {
  doc_id: string;
  title: string;
  department: string;
  access_level: "all_staff" | "department" | "managers" | "admin_only";
  version: number;
  effective_date: string;
}

export interface DocumentDetail extends DocumentInfo {
  text: string;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type SessionEnded = () => void;
let onSessionEnded: SessionEnded = () => {};

/** Called when the server says the session is no longer valid. */
export function whenSessionEnds(handler: SessionEnded): void {
  onSessionEnded = handler;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      credentials: "same-origin",
      headers: init.body ? { "Content-Type": "application/json" } : undefined,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
  }
  if (response.ok) {
    return (response.status === 204 ? undefined : await response.json()) as T;
  }
  const body = await response.json().catch(() => null);
  const detail = typeof body?.detail === "string" ? body.detail : null;
  // A failed sign-in is also a 401, but it does not end any session.
  if (response.status === 401 && path !== "/auth/login") onSessionEnded();
  throw new ApiError(
    response.status,
    detail ?? (response.status >= 500 ? "The server had a problem. Try again." : "That did not work."),
  );
}

export const api = {
  me: () => request<Me>("/auth/me"),
  login: (username: string, password: string) =>
    request<Me>("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  ask: (question: string, signal?: AbortSignal, mode: AskMode = "quick") =>
    request<Answer>("/ask", { method: "POST", body: JSON.stringify({ question, mode }), signal }),
  documents: () => request<DocumentInfo[]>("/documents"),
  document: (id: string) => request<DocumentDetail>(`/documents/${encodeURIComponent(id)}`),
  audit: (view: AuditView) => request<AuditEntry[]>(`/audit?view=${view}`),
  clearAudit: (olderThanDays: number | null) =>
    request<{ removed: number }>("/audit/clear", {
      method: "POST",
      body: JSON.stringify({ older_than_days: olderThanDays }),
    }),
  changePassword: (current_password: string, new_password: string) =>
    request<Me>("/auth/password", { method: "POST", body: JSON.stringify({ current_password, new_password }) }),
  users: () => request<Person[]>("/admin/users"),
  addUser: (body: { user_id: string; display_name: string; role: Role; department: string }) =>
    request<{ user: Person; temporary_password: string }>("/admin/users", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  changeUser: (id: string, body: { role?: Role; department?: string; is_active?: boolean }) =>
    request<Person>(`/admin/users/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  resetPassword: (id: string) =>
    request<{ temporary_password: string }>(`/admin/users/${encodeURIComponent(id)}/reset-password`, {
      method: "POST",
    }),
  lens: (question: string, user_ids: string[], answers: boolean) =>
    request<LensPerson[]>("/admin/lens", { method: "POST", body: JSON.stringify({ question, user_ids, answers }) }),
  system: () => request<SystemSummary>("/admin/system"),
  evalResults: () => request<EvalResults>("/admin/evals"),
  runSearchCheck: () => request<LiveCheck>("/admin/evals/run", { method: "POST" }),
  demo: () => request<DemoInfo>("/demo"),
  health: () => request<{ status: string }>("/health"),
};
