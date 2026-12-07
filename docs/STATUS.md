# Honest status (nothing here has been run against real services)

Written inside a sandbox with NO network: PostgreSQL, Redis, Ollama, Gemini, LangSmith and npm were not reachable.
What WAS executed: Python byte-compilation of every backend file, and a real run of the chunking/file-validation logic.
Everything else is **Implemented (not yet tested)** until you run the tests and confirm.

| Area | Status |
|---|---|
| FastAPI app, auth (register/login/refresh/logout), conversations, documents, memory, feedback, health | Implemented, untested |
| SQLAlchemy models (25 tables), Alembic migration 0001 | Implemented, untested |
| LLM Gateway + Ollama + Gemini (REST), privacy gate, opt-in fallback, structured output | Implemented, untested |
| Embedding Gateway (Ollama /api/embed, Gemini batchEmbedContents), dimension validation | Implemented, untested |
| Embedding spaces + admin re-embedding migration (old space serves until activate) | Implemented, untested |
| Hybrid RAG: pgvector cosine + PG full-text + RRF + lexical rerank | Implemented, untested |
| 24 agents, registry/factory/config, DB-synced prompts | Implemented, untested |
| LangGraph orchestrator (single/sequential/parallel+synthesis), hybrid router | Implemented, untested |
| Guardrails (injection scan, data/instruction separation, emergency notices, output redaction) | Implemented, untested |
| Tool registry + confirmation gate | Calculator implemented; all other tools registered as NOT configured |
| LangSmith / OpenTelemetry wiring | Implemented, NOT verified (needs your key and a real trace) |
| React frontend | Implemented, never built/run |
| Web research engine | **Not implemented**: no search provider chosen |
| MCP integrations | **Not implemented**: none approved |
| Celery | Not used; background work = FastAPI BackgroundTasks + persistent `agent_tasks` rows (no automatic restart recovery) |
| Image upload, OCR for scanned PDFs, cross-encoder reranker, PostgreSQL RLS (optional SQL only) | Not implemented |
| Backups / recovery | Not configured |

## Known limitations / decisions to review
- Embedding dimension fixed at 384 (all-minilm). Gemini embeddings are requested at 384 via `outputDimensionality`; a model with a different native size needs a new table/column.
- Relevance thresholds (`MIN_SIMILARITY`, router `EMBED_MIN_SIM`) are untuned guesses; use `scripts/eval_routing.py` and your own data.
- llama3 on CPU is slow; parallel multi-agent requests queue inside Ollama, so a 3-agent answer can take minutes.
- The first registered account becomes admin.
- Ingestion tasks interrupted by a restart stay `pending/running`; re-upload or add a recovery sweep.
- Claim-level LLM verification exists (`intelligence/validation.verify_claims`) but is not wired in by default (cost on CPU).
