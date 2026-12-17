# ADR 0003: LLM provider and models

Status: accepted (Phase 2, step 2.1)

## Context

Everything must be free. On Groq's free plan each model allows **100 requests a day** and
**8,000 tokens a minute** (read from the response headers with our key, 2026-12-16; the
console also lists 10 requests a minute and 200,000 tokens a day).

## Decision

| Job | Model | Why |
|---|---|---|
| Write answers | `openai/gpt-oss-120b` | Strongest of the available models at following instructions and reasoning |
| Helper jobs (grading, query rewriting) | `openai/gpt-oss-20b` | Fast, enough for short judgements, and has its **own** daily quota |
| Prompt injection check (Phase 5) | `meta-llama/llama-prompt-guard-2-86m` | Purpose-built classifier |

`qwen/qwen3.8-27b` is not used: it is a preview model and may be withdrawn.

All calls go through the `LLMProvider` interface (`llm/client.py`), so a different
provider or model is a small change.

## Consequences for the design

- **Automated tests never call Groq.** Retrieval metrics (Recall@5, MRR) need no LLM; unit tests use
  `FakeLLM`. Answer-quality evals run by hand on a small set, and their results are saved.
- **8,000 tokens a minute** limits how much context one question can carry, so the context
  sent to the model has a token budget.
- About 100 answers a day is enough to develop and demo, not to serve real traffic. The
  semantic cache (Phase 5) and per-user rate limits protect the quota.
- `python -m tracevault.llm.check` shows whether the models still exist and what is left.
