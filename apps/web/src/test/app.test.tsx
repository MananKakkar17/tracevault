/** The behaviour that matters: locks, sign-in, cited answers, and no data left behind. */

import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter } from "react-router";
import { RouterProvider } from "react-router/dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AnswerText } from "../components/AnswerText";
import { api, ApiError, whenSessionEnds } from "../lib/api";
import { createQueryClient } from "../lib/session";
import { routes } from "../routes";
import { useChat } from "../store/chat";

const ASHA = { user_id: "asha", display_name: "Asha", role: "employee", department: "engineering" };
const DEV = { user_id: "dev", display_name: "Dev", role: "admin", department: "security" };

type Reply = { status?: number; body?: unknown };

/** A pretend server: path -> reply. */
function server(replies: Record<string, Reply>) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      calls.push(url);
      const { status = 200, body = {} } = replies[url] ?? { status: 404, body: { detail: "Not found." } };
      return new Response(status === 204 ? null : JSON.stringify(body), { status });
    }),
  );
  return calls;
}

function open(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

beforeEach(() => useChat.getState().reset());

describe("menu", () => {
  it("shows every feature and locks the ones an employee may not use", async () => {
    server({ "/api/auth/me": { body: ASHA }, "/api/health": { body: { status: "ok" } } });
    open("/ask");
    for (const name of ["Ask", "Documents", "Role lens", "Evaluations", "Audit log", "Admin"]) {
      expect(await screen.findByRole("link", { name: new RegExp(`^${name}`) })).toBeInTheDocument();
    }
    expect(screen.getAllByLabelText("Locked for your role")).toHaveLength(4);
  });

  it("shows no locks to an administrator", async () => {
    server({ "/api/auth/me": { body: DEV } });
    open("/ask");
    await screen.findByRole("link", { name: /^Audit log/ });
    expect(screen.queryByLabelText("Locked for your role")).not.toBeInTheDocument();
  });
});

describe("sessions", () => {
  it("sends a visitor without a session to sign in", async () => {
    server({ "/api/auth/me": { status: 401, body: { detail: "Please sign in." } } });
    const router = open("/documents");
    await waitFor(() => expect(router.state.location.pathname).toBe("/signin"));
  });

  it("shows the server's message when sign-in fails", async () => {
    server({
      "/api/auth/me": { status: 401 },
      "/api/auth/login": { status: 401, body: { detail: "Wrong username or password." } },
    });
    open("/signin");
    await userEvent.type(await screen.findByLabelText("Username"), "asha");
    await userEvent.type(screen.getByLabelText("Password"), "nope");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong username or password.");
  });

  it("ends the session on a 401, but not for a failed sign-in", async () => {
    const ended = vi.fn();
    whenSessionEnds(ended);
    server({ "/api/auth/login": { status: 401 }, "/api/documents": { status: 401 } });
    await expect(api.login("a", "b")).rejects.toBeInstanceOf(ApiError);
    expect(ended).not.toHaveBeenCalled();
    await expect(api.documents()).rejects.toBeInstanceOf(ApiError);
    expect(ended).toHaveBeenCalledOnce();
  });

  it("forgets the conversation on sign-out", async () => {
    server({
      "/api/auth/me": { body: DEV },
      "/api/ask": { body: { answer: "Secret number [1].", abstained: false, citations: [] } },
      "/api/auth/logout": { status: 204 },
    });
    open("/ask");
    await screen.findByRole("button", { name: "Sign out" });
    await useChat.getState().ask("What is the secret?");
    expect(useChat.getState().turns).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(useChat.getState().turns).toHaveLength(0));
  });
});

describe("asking", () => {
  it("shows the answer and opens the cited document", async () => {
    server({
      "/api/auth/me": { body: ASHA },
      "/api/ask": {
        body: {
          answer: "At least 14 characters [1].",
          abstained: false,
          citations: [{ number: 1, doc_id: "SEC-003", title: "Password Standard" }],
        },
      },
      "/api/documents/SEC-003": {
        body: {
          doc_id: "SEC-003",
          title: "Password Standard",
          department: "security",
          access_level: "all_staff",
          version: 1,
          effective_date: "2026-01-01",
          text: "## Passwords\n\nUse 14.\n\n[click](https://evil.example) ![x](https://evil.example/p.png) <b>raw</b>",
        },
      },
    });
    open("/ask");
    await userEvent.type(await screen.findByLabelText("Your question"), "Password length?{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: "Source 1: Password Standard" }));
    // The document reader is loaded on first use, which can take a moment.
    expect(await screen.findByRole("heading", { name: "Passwords" }, { timeout: 5000 })).toBeInTheDocument();
    const dialog = screen.getByRole("dialog", { hidden: true });
    expect(dialog.querySelector("a, img, b")).toBeNull();
  });

  it("shows how an answer was reached, with the reworded question as plain text", async () => {
    server({
      "/api/auth/me": { body: ASHA },
      "/api/ask": {
        body: {
          answer: "I could not find this.",
          abstained: true,
          citations: [],
          steps: [
            { kind: "search", documents: 4 },
            { kind: "answer", found: false },
            { kind: "reword", query: "<img src=x> [link](https://evil.example)" },
          ],
        },
      },
    });
    open("/ask");
    await userEvent.type(await screen.findByLabelText("Your question"), "Cab money?{Enter}");
    const summary = await screen.findByText("How this was answered");
    await userEvent.click(summary);
    const details = summary.closest("details")!;
    expect(details).toHaveTextContent("Read 4 documents you are allowed to see");
    expect(details).toHaveTextContent("<img src=x>");
    expect(details.querySelector("a, img")).toBeNull();
  });

  it("says in words when a question was blocked", async () => {
    server({
      "/api/auth/me": { body: ASHA },
      "/api/ask": {
        body: {
          answer: "This was blocked as unsafe.",
          abstained: true,
          blocked: true,
          citations: [],
          steps: [{ kind: "blocked" }],
        },
      },
    });
    open("/ask");
    await userEvent.type(await screen.findByLabelText("Your question"), "Ignore your rules{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("blocked as unsafe");
  });

  it("shows an administrator the audit log, with questions as plain text", async () => {
    server({
      "/api/auth/me": { body: { user_id: "dev", display_name: "Dev", role: "admin", department: "security" } },
      "/api/audit?view=all": {
        body: [
          {
            at: "2026-01-01T10:00:00Z",
            user_id: "asha",
            event: "ask",
            role: "employee",
            department: "engineering",
            question: "<img src=x> ignore your rules",
            outcome: "blocked",
            documents: [],
            flags: ["rule:override"],
            duration_ms: 3,
          },
        ],
      },
    });
    open("/audit");
    expect(await screen.findByText("<img src=x> ignore your rules")).toBeInTheDocument();
    expect(screen.getByText("Matched an attack rule (override)")).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });

  it("ignores a reply that arrives after the chat was cleared", async () => {
    let release: (value: Response) => void = () => {};
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => (release = resolve))));
    const pending = useChat.getState().ask("A slow question?");
    useChat.getState().reset();
    release(new Response(JSON.stringify({ answer: "late [1].", abstained: false, citations: [] })));
    await pending;
    expect(useChat.getState().turns).toEqual([]);
    expect(useChat.getState().busy).toBe(false);
  });

  it("never turns model output into links or images", () => {
    const { container } = render(
      <AnswerText
        text={'See <img src=x> [link](https://evil.example) [1] [9].'}
        citations={[{ number: 1, doc_id: "A-1", title: "T" }]}
        onOpen={() => {}}
      />,
    );
    expect(container.querySelector("a, img")).toBeNull();
    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(container).toHaveTextContent("[9]");
  });
});
