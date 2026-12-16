# ADR 0004: Login and sessions

Status: accepted (Phase 2, step 2.4)

## Decision

- **Accounts in Postgres**, passwords hashed with Argon2id. Plain SQL through psycopg with
  parameters; one short connection per call (a pool is a later improvement).
- **Session = signed JWT (HS256) in a cookie** that is `HttpOnly`, `Secure` and
  `SameSite=Strict`, limited to `/api`, valid for 60 minutes.
- **The token only names the user.** Role, department and active flag are read from the
  database on every request, so a demotion takes effect at once.
- **Real logout:** each account has a `token_version`; logout raises it, so a copied token
  stops working. Updating an account raises it too.
- **Abuse limits (in memory):** 5 login attempts per address and username in 5 minutes,
  8 questions per user per minute.
- **No information leaks:** the same reply for unknown user, wrong password and disabled
  account (with similar timing); validation errors never echo what was sent; the API does not
  return why it abstained or which documents it looked at.
- **Cross-site requests** that change something are refused unless the `Origin` is this
  server or an allowed web address.

## Consequences

- The web app and the API must appear as **one site** to the browser, or the Strict cookie is
  not sent. In development the Vite server will proxy `/api`. On Render the static site must
  rewrite `/api/*` to the API service (two `onrender.com` addresses count as different sites).
  Settle this in Phase 7.
- Behind Render's proxy the client address is the proxy's, so the login limit needs the
  forwarded address there.
- Limits reset when the server restarts and are per process. Redis replaces them in Phase 5.
