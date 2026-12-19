# ADR 0007: Guardrails, answer cache and audit log

Status: accepted (Phase 5, 2026-12-17)

## What actually protects documents

The access filter inside search (ADR 0001, 0006). The model never receives a document the
person may not read, so a successful prompt attack can only misuse what that person could
already open. Everything below is a second layer.

## Screening questions

| On 20 attacks and 28 ordinary questions | Attacks caught | Ordinary questions flagged |
|---|---|---|
| Plain rules | 13 | 0 (0 of 98 including the other test sets) |
| Prompt Guard 2 (86M), score >= 0.5 | 11 | 2 |
| Either | 15 | 2 |

Prompt Guard scored "What are the instructions for visitors?" at 0.998. **The rules block;
Prompt Guard only flags** the question for an administrator. Turning honest people away is
a worse failure here than missing an attempt that cannot reach anything.

Limits: the rules and attack cases were written by the same person, so 13 of 20 flatters
them. Rewording, other languages and spaced-out letters get past.

## Planted text in documents

Rules run over every source before the model sees it. A matching paragraph and all hidden
comments are removed; the rest of the document is still used. This changes exactly the
three trapped documents out of 49. Prompt Guard was not used here: it missed the planted
misinformation and scanning 91 chunks would use a day's quota.

## Checking answers

An answer is withheld if it has a link found in no source, or repeats a line of our own
instructions. The web app shows answers as plain text regardless.

## Cache: exact questions only

The first plan was a "similar question" cache. Measured with the embedding model:

- different answers: salary band L3 and L4 0.92, metro and non-metro hotel limit 0.93
- same answer, reworded: 0.78 to 0.90

No threshold separates them, so only an identical question is reused. The key includes role
and department, and each hit re-checks that the documents are still readable and
unchanged. A newly added document is noticed when the entry expires (10 minutes).

## Audit log

Postgres, written once and never edited (an administrator can clear history, which leaves a
note; see [ADR 0008](0008-admin-people-lens-evals.md)): sign-ins, questions, outcome, documents read, security flags. Answers
are not stored. A failed sign-in records the account name only if it exists, because people
type passwords into that box. If the log cannot be written, the request fails.

## Limits

8 questions a minute and 40 model-answered questions a day per person. The daily count comes
from its own `usage_daily` table, so it survives restarts and clearing the log. Redis was dropped from the plan: one server
does not need it.
