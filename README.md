# TraceVault

A permission-aware enterprise knowledge copilot. Answers come from company
documents with verified citations, and access rules are enforced before the AI
reads anything, so a user can never receive content their role may not see.

Status: Phase 1 (setup, data and ingestion) in progress.

## Run the local services

1. Copy `.env.example` to `.env` and replace every `change-me`.
2. Start Docker Desktop, then run:

```powershell
docker compose up -d
docker compose ps
```

| Service | Address (this laptop only) |
|---|---|
| Postgres | `127.0.0.1:5432` |
| Qdrant | `127.0.0.1:6333` (dashboard at `/dashboard`) |
