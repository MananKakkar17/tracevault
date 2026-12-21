# ADR 0010: Research mode, demo accounts and Kubernetes

## Research mode

**Why.** A question with several parts ("the password rule, and the leave days, and the hotel
limit") might need several searches. The normal flow does one search and, if it finds nothing,
rewords once.

**What it is.** A small LangGraph workflow: screen, plan, gather, write. A small model splits the
question into up to three searches (it sees only the question). The searches run through the same
access filter, planted text is cleaned from each source, and the strong model writes one answer.
It is bounded on purpose: at most four searches and two model requests, so cost and time are known.
It is not a free-roaming agent, because an agent that decides its own next step is harder to limit,
test and audit, and the access rules must hold on every step.

**What it costs.** Two requests instead of one, so it counts as two questions against the daily
limit. Research answers are not cached. The audit log marks them "research mode".

**What measuring showed.** On 8 questions (4 with two parts, 4 with three parts, spread across
distant documents) normal mode and research mode both passed 7. The one miss was casual wording
("buy a new tool") that finds the wrong documents in both modes. So on this 49-document library
research mode has **not** been shown to help. It stays as an opt-in switch, and the Evaluations
screen reports the result as it is. A larger library is where one search covers less.

## Demo accounts

Visitors such as recruiters need accounts without anyone creating them by hand. Three demo accounts
exist when `DEMO_PASSWORD` is set. The password is published on the sign-in page on purpose, so the
accounts are limited: no password change, nobody can edit or reset them, the demo administrator can
look at everything but change nothing, no AI answers in its role lens, and each account has
10 questions a day (so three accounts cannot drain the free quota). The sign-in page says why.
The same rules are enforced by the server, not only hidden in the screens.

## Embedded search index

Free vector-database hosting now asks for a payment card, and the whole library is only 91 chunks.
With `EMBEDDED_INDEX=true` the server builds the index in its own memory at start-up from
`data/corpus` (about 3 seconds with the local model) using Qdrant's in-process mode, behind the same
`ChunkStore` code. Measured on the 58 golden questions it returns the same results as the server
(Recall@5 0.979, MRR 0.894, 0 leaks). A lock serialises calls, because the in-process mode has none.
Trade-offs: a slower start by those seconds, a library that changes only with a redeploy, and a
single process (no sharing between replicas). The Qdrant server mode is unchanged and still works.

## Kubernetes

Optional, local, for learning. Manifests are in `infra/k8s` (kustomize, built into kubectl): a
non-root, read-only container with a 512 MB limit and three probes, one replica (limits are
counted in memory), a config map, and a script that builds the secret from `.env` without printing
it. Verified: the files render, tests check the safety rules and that every setting name is real,
and the image ran under the same restrictions with Docker. Not verified: a live `apply`, because no
cluster was available.
