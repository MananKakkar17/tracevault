# Putting TraceVault online (free)

Everything below is free. Two services hold the parts, and Render runs the app:

| Part | Service | What it holds |
|---|---|---|
| The app (web and API in one container) | Render, free web service | Nothing saved: it can restart any time |
| Accounts, audit log, daily counts | Neon, free Postgres | Your data |
| The searchable documents | Built inside the app at every start (`EMBEDDED_INDEX=true`) | The 91 chunks, in memory |
| The AI | Groq (you already have a key) | Nothing |

You create the accounts yourself, and the values go into Render's settings page, never into
the repository. Do these in order.

## 1. Neon (database)

1. Sign up at neon.com and create a project (any region close to you).
2. Open the project, press **Connect**, and copy the connection string that starts with
   `postgresql://`. Keep it for step 4 (`DATABASE_URL`). It contains the password.

The app creates its own tables the first time it starts.

## 2. The search index (nothing to create)

The app builds its own search index from the documents in `data/corpus` every time it starts
(about 3 seconds, `EMBEDDED_INDEX=true` in `render.yaml`). There is no vector database to sign up
for, and nothing to fill from your laptop. Measured on the 58 test questions it gives exactly the
same results as the Qdrant server (Recall@5 0.979, MRR 0.894).

Trade-off: the index lives in memory, so documents change only by changing the files in
`data/corpus` and deploying again. That is already how documents work here.

*Prefer a real Qdrant server?* Create a free cluster at cloud.qdrant.io, set `QDRANT_URL` and
`QDRANT_API_KEY` in Render instead of `EMBEDDED_INDEX`, and fill it once from your laptop with
`uv run python -m tracevault.indexing.cli sync` (with those two values set in the same PowerShell window).

## 3. GitHub

Render builds from your repository, so the repo must contain `Dockerfile` and `render.yaml`
(it does). Commit and push as usual. The repository does not contain `.env`.

## 4. Render (the app)

1. Sign up at render.com with GitHub, choose **New, Blueprint**, and pick the repository.
   Render reads `render.yaml`.
2. It asks for the values marked "sync: false":

   | Name | Value |
   |---|---|
   | `DATABASE_URL` | the Neon string from step 1 |
   | `GROQ_API_KEY` | your Groq key |
   | `DEMO_PASSWORD` | a phrase of 12+ characters for the demo accounts (see below) |
   | `BOOTSTRAP_ADMIN_USER` | the username you want, e.g. `manan` |
   | `BOOTSTRAP_ADMIN_PASSWORD` | a temporary phrase of 12+ characters |
   | `ALLOWED_ORIGINS` | leave blank for now |

3. Wait for the first build (about 5 to 10 minutes). Render gives the service an address like
   `https://tracevault-xxxx.onrender.com`.

## 5. First sign-in

1. Open the address and sign in with `BOOTSTRAP_ADMIN_USER` and the temporary password. You are
   asked to choose your own password straight away.
2. In Render, delete `BOOTSTRAP_ADMIN_USER` and `BOOTSTRAP_ADMIN_PASSWORD` (Environment tab).
   They are only used to create the first account.
3. **Demo accounts for visitors.** `DEMO_PASSWORD` creates three accounts: `demo_employee`,
   `demo_manager` and `demo_admin`. The sign-in page shows them and fills the form when a visitor
   clicks one. The password is public by design, so the accounts are read-only: they cannot change
   their password (otherwise the next visitor would be locked out), the demo administrator can
   look at every screen but change nothing, and each account has 10 questions a day. Keep this
   phrase different from your real passwords. Remove `DEMO_PASSWORD` to switch the demo off.
4. **Your own account and real people** come from **Admin, Add employee**. There is no public
   sign-up, by design.

## 6. Check it works

- `https://<your address>/api/health` says `{"status":"ok"}`.
- `https://<your address>/api/ready` says `ready` (database and index both answer).
- Ask a question as an employee, then open **Audit log** as the administrator.
- In Admin, the **System** section shows uptime, requests, errors and memory. Memory should stay
  well under 512 MB (the free limit).

## Things to know about the free plan

- **It sleeps after 15 minutes without a visit.** The next visit waits about a minute while it
  starts. Open the link before a recruiter does, or accept the delay.
- **The files on the server disappear on every restart.** That is fine here: nothing is stored
  there. Accounts and the audit log are in Neon, and the documents are rebuilt from the repository at every start.
- **Groq allows about 100 AI requests a day per model.** The per-person limit of 40 a day keeps
  one visitor from using it all.

## Optional: watching it

- Logs: Render's **Logs** tab. Each line is JSON with a request id, the path (never the query
  or a password), the status and the time taken.
- Metrics: set `METRICS_TOKEN` (the blueprint generates one). A monitoring service such as Grafana
  Cloud can read `https://<your address>/api/metrics` with the header
  `Authorization: Bearer <token>`. Without the token the address does not exist.
- Uptime: a free service such as UptimeRobot can call `/api/health` every 5 minutes, which also
  keeps the app awake during the day.

## If something goes wrong

| Sign | Likely cause |
|---|---|
| Build fails | Open the build log in Render; a typo in `render.yaml` is the usual cause |
| `/api/ready` says "not ready: search index" | `EMBEDDED_INDEX` is not `true`, or (with a Qdrant server) the index was never filled or the address is wrong |
| `/api/ready` says "not ready: database" | The Neon string was copied without the password, or Neon is waking up (wait and retry) |
| Sign-in says "Too many attempts" for everyone | `PROXY_HOPS` is wrong. Set it to `0`, redeploy, and read the access log: if every request shows the same address, the proxy is hiding it |
| Redeploy asks for the bootstrap values | You deleted them: fine, the first account already exists |
