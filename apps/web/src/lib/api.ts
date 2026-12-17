/** The only place that talks to the server. The session lives in an HttpOnly cookie,
 *  so there is no token in JavaScript for an attacker to steal. */

export type Role = "employee" | "manager" | "admin";

export interface Me {
  user_id: string;
  display_name: string;
  role: Role;
  department: string;
}

export interface Citation {
  number: number;
  doc_id: string;
  title: string;
}

/** One thing the server did while answering. */
export interface Step {
  kind: "search" | "answer" | "reword" | "cleaned" | "blocked" | "cache";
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

export type AuditView = "all" | "questions" | "blocked" | "flagged" | "sign_ins";

export interface AuditEntry {
  at: string;
  user_id: string;
  event: "ask" | "login" | "login_failed" | "logout";
  role: Role | null;
  department: string | null;
  question: string | null;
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
  ask: (question: string, signal?: AbortSignal) =>
    request<Answer>("/ask", { method: "POST", body: JSON.stringify({ question }), signal }),
  documents: () => request<DocumentInfo[]>("/documents"),
  document: (id: string) => request<DocumentDetail>(`/documents/${encodeURIComponent(id)}`),
  audit: (view: AuditView) => request<AuditEntry[]>(`/audit?view=${view}`),
  health: () => request<{ status: string }>("/health"),
};
