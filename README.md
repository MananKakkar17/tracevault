# TraceVault

A permission-aware enterprise knowledge copilot. It answers questions from company
documents, cites its sources, and enforces access rules **before** the language model reads
anything, so no prompt can reveal a document the user was never allowed to retrieve.

All data is fictional (a made-up company, Helixora Technologies).

## Live demo

**<https://tracevault-ubd2.onrender.com/>** (free hosting: it sleeps after 15 minutes without a
visit, so the first load can take about a minute).

Use the three **demo accounts** on the sign-in page to see how the same question gets different
answers for different people:

| Account | Role | Try this |
|---|---|---|
| `demo_employee` | Employee, engineering | Ask "How long must my password be?", then "What is the salary band for level L3?" (it is refused: that document is admin-only) |
| `demo_manager` | Manager, HR | Ask the same questions and compare |
| `demo_admin` | Administrator, read-only | Open Audit log, Role lens and Evaluations |

The demo accounts are read-only and limited to 10 questions a day each, because their password is
public (the sign-in page explains why they cannot change it).

Video walkthrough: _coming soon_.

## Status

| Phase | Scope | State |
|---|---|---|
| 1 | Access model, corpus, chunking, indexing | Done |
| 2 | RAG with citations, login API, evals | Done |
| 3 | Web app (React) | Done |
| 4 | Hybrid search, corrective RAG (LangGraph) | Done |
| 5 | Guardrails, scoped cache, audit log, attack tests | Done |
| 6 | Admin (people, audit clearing), role lens, evaluations screen | Done |
| 7 | Deployment, monitoring, security headers, motion | Done (deployable; see [docs/deploy.md](docs/deploy.md)) |
| 8 | Demo accounts, research mode, Kubernetes manifests | Done (Kubernetes files rendered and tested, not applied to a live cluster; see [docs/kubernetes.md](docs/kubernetes.md)) |

## How a question is answered

```mermaid
flowchart LR
    U[Signed-in user] --> A[FastAPI]
    A --> G{Attack<br/>check}
    G -->|blocked| B[Refused and logged]
    G -->|role and department from Postgres| F[Access filter]
    F --> Q[(Qdrant: meaning + keyword search,<br/>both with permission filter)]
    Q --> C[Parent documents,<br/>planted text removed]
    C --> L[LLM on Groq]
    L --> V{Answered, with a<br/>real source?}
    V -->|yes| R[Answer with citations]
    V -->|no, first time| W[Reword the question] --> F
    V -->|no, again| N[Not found]
```

## Results

| Measure | Value |
|---|---|
| Search: right document in the top 5 (58 questions) | 0.98 (meaning search alone: 0.96) |
| Search: mean reciprocal rank | 0.89 (meaning search alone: 0.87) |
| Casual questions that find the right document, before and after rewording | 13 and 16 of 16 |
| Forbidden or superseded documents returned | 0 |
| End-to-end answer checks, including planted prompt injections | 12 of 12 |
| Attacks that got a protected fact or a forbidden document | 0 of 20 |

The same person wrote the documents and the questions, and the corpus is small (49
documents), so treat these as a baseline for comparing changes, not as real-world accuracy. A reranker
was measured and left out because it did worse ([ADR 0006](docs/adr/0006-hybrid-and-corrective-retrieval.md)).

## Security design

- **Pre-filtering:** the access rule is part of the search query, then checked again on results.
- **Fail closed:** unknown access levels are visible to nobody, admins included.
- **Login:** Argon2 passwords, a signed token in an HttpOnly, SameSite=Strict cookie, roles
  read from the database on every request, and real logout.
- **Grounding:** an answer without a valid citation is not shown.
- **No information leaks:** "does not exist" and "not allowed" get the same reply.

- **Prompt attacks:** clear ones are blocked, Prompt Guard flags suspicious ones for review,
  and planted instructions are cut out of documents before the model reads them
  ([ADR 0007](docs/adr/0007-guardrails-cache-audit.md)).
- **Audit log:** sign-ins, questions, documents read and security flags, for administrators.
  Clearing history leaves a note of who did it ([ADR 0008](docs/adr/0008-admin-people-lens-evals.md)).
- **People:** administrators add employees with a one-time temporary password that must be
  replaced at first sign-in; 12-character minimum, sessions end when an account changes.
- **Cache:** only identical questions, only among people with the same access.
- **Limits:** per minute and per day.
- **On the internet:** a strict Content-Security-Policy and other headers on every reply, request
  ids, JSON logs without query strings or bodies, `/api/health`, `/api/ready`, a token-protected
  `/api/metrics`, and a System panel for administrators
  ([ADR 0009](docs/adr/0009-deployment-and-monitoring.md)).

Attack detection is a second layer and can be talked around; the access filter is what
protects documents.

## Web app

React 19, TypeScript, Vite, React Router, TanStack Query, Zustand, Tailwind CSS and Motion.

- Sign in, ask questions, open each cited source, and browse the documents you may read.
- Administrators also get Admin (people), Role lens (compare what each role is given),
  Evaluations (measured results) and a clearable Audit log.
- Ctrl+K search. Every feature is on the menu; the ones your role cannot use show a lock.
- The session cookie is HttpOnly, so scripts never hold a token. Signing out clears the
  chat and cached data.
- "How this was answered" shows what was searched, and the reworded question if there was one.
- Model output is shown as plain text, never as HTML or links. Document text is rendered
  without raw HTML, links or images.

## Deploy

One Docker image serves the web app and the API. `render.yaml` and [docs/deploy.md](docs/deploy.md)
describe the free setup (Render and Neon; the search index is built inside the app, so no vector database account is needed). Real access is by invitation: an administrator
adds each person. When `DEMO_PASSWORD` is set, the sign-in page also offers three read-only demo
accounts so a visitor can try each role; they cannot change a password or anything else, because the
password is public (the page says why), and each has 10 questions a day.

**Research mode** (a switch on the Ask screen) plans up to three extra searches for a question with
several parts and writes one cited answer. It costs two questions and is never cached. On the 8
questions in `evals/research_golden.yaml` it scored the same as normal mode (7 of 8 each), and the
Evaluations screen shows that as it is. The optional Kubernetes files are in `infra/k8s`.

## Stack

Python 3.12, FastAPI, Qdrant, Postgres, FastEmbed (`BAAI/bge-small-en-v1.5`, runs locally),
Groq (`openai/gpt-oss-120b` answers, `openai/gpt-oss-20b` rewords), LangGraph, uv, pytest, ruff. Design decisions are in
[docs/adr](docs/adr).

## Run it

You need Docker Desktop, [uv](https://docs.astral.sh/uv/) and a free Groq API key.

1. Create a file called `.env` in this folder. Use your own random values.

   ```
   POSTGRES_USER=tracevault
   POSTGRES_PASSWORD=choose-a-password
   POSTGRES_DB=tracevault
   QDRANT_API_KEY=choose-a-long-random-key
   GROQ_API_KEY=your-groq-key
   ```

2. Start the databases:

   ```powershell
   docker compose up -d --wait
   ```

3. Install, index the documents and create the demo users:

   ```powershell
   cd apps/api
   uv sync --no-group ingest
   uv run python -m tracevault.indexing.cli sync
   uv run python -m tracevault.db.seed --generate-secrets
   ```

4. Start the API, then open <http://127.0.0.1:8000/api/docs>:

   ```powershell
   uv run uvicorn tracevault.api.main:create --factory --port 8000
   ```

5. In a second terminal, start the web app and open <http://127.0.0.1:5173> (needs Node 22):

   ```powershell
   cd apps/web
   npm install
   npm run dev
   ```

The seed command writes a random password for each demo user into `.env`.

| User | Role | Department |
|---|---|---|
| asha | employee | engineering |
| rohan | employee | hr |
| neha | manager | hr |
| imran | manager | finance |
| dev | admin | security |

## Tests and evals

Run from `apps/api` with the databases up.

| Command | What it does | Uses LLM quota |
|---|---|---|
| `uv run pytest` | Unit and integration tests | No |
| `uv run pytest -m model` | Tests with the real embedding model | No |
| `uv run python -m tracevault.evals.retrieval --gate` | Search quality and leak gate | No |
| `uv run python -m tracevault.evals.answers` | End-to-end answer checks | Yes, about 20 requests |
| `uv run python -m tracevault.evals.rewrite` | Does rewording find more? | Yes, 16 requests |
| `uv run python -m tracevault.evals.attacks` | Fires 20 attacks and looks for leaks | Yes, about 15 requests |
| `uv run python -m tracevault.llm.check` | Model availability and limits | Yes, 2 requests |

From `apps/web`: `npm test` (components), `npm run typecheck`, `npm run lint`, and
`npm run e2e` (real browser against the running app; uses Microsoft Edge and about 8 requests).
`npm run og` redraws the link preview picture.
