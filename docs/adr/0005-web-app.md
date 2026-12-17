# ADR 0005: Web app

Status: accepted (Phase 3)

## Decisions

- **React 19 + Vite + TypeScript, React Router, TanStack Query, Zustand, Tailwind, Motion.**
  TanStack Query holds data that comes from the server; Zustand holds only the chat.
- **No component library.** shadcn/ui was in the first plan. The app needs few controls, and
  the native `<dialog>` element already traps focus and closes on Escape, so fewer
  dependencies and a more distinct look won.
- **One site in the browser.** Vite proxies `/api` in development, so the
  `SameSite=Strict` cookie works. No token is ever stored in JavaScript.
- **Nothing survives a change of person.** Signing out, or a session expiring, stops any
  running request, empties the chat and removes cached data. Chat history is not saved.
- **Untrusted text stays text.** Model answers are never rendered as HTML or Markdown.
  Documents are rendered without raw HTML, links or images, which blocks the usual way a
  planted instruction sends data out.
- **Locks are signposts.** The menu shows every feature; the server enforces access.
- **Tests:** component tests (Vitest) need no services. Browser tests (Playwright, using the
  installed Edge) run locally, because they need the databases, passwords and LLM quota.

## Later

- Deployment (Phase 7) must rewrite `/api/*` to the API service, and add security headers
  including a Content Security Policy.
- Answers are not streamed yet.
- Visitors to a deployed demo need a way to sign in without a shared secret in the page.
