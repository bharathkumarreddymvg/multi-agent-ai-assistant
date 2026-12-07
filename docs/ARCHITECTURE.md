# Architecture

Request -> FastAPI (request/trace ids, rate limit via Redis) -> Orchestrator (LangGraph):
`guard -> route -> retrieve -> execute -> validate`

- **guard**: input validation, emergency notices.
- **route**: rules -> (if ambiguous) embedding similarity of agent descriptions -> structured LLM classification. Output: general | single | sequential | parallel_synthesis, max `MAX_AGENTS_PER_REQUEST`.
- **retrieve**: only if the user has ready documents. Query embedded in the ACTIVE embedding space; vector + full-text -> RRF -> lexical rerank. Weak evidence is never injected as an answer. If the user asked about their documents and nothing relevant exists, the answer is a fixed "couldn't find it" message (no LLM guess).
- **execute**: agents run through the LLM Gateway only (no provider-specific code). Timeouts per agent; no agent-to-agent loops; synthesis merges parallel drafts.
- **validate**: citation validation, knowledge-gap list, emergency prefix, secret redaction.

## Gateways
LLM Gateway and Embedding Gateway are independent. Cloud providers (Gemini) are refused unless the user enabled "allow cloud processing". Fallback happens only if `LLM_FALLBACK_PROVIDER` is set AND (for cloud) consent exists.

## Embedding spaces
`embedding_models` -> `embedding_spaces` (status building/active/retired) -> `chunk_embeddings(chunk, space, vector(384))`. Retrieval filters on the active space. Migration: `POST /embeddings/migrate` builds a new space; `/activate` succeeds only if every chunk is embedded with zero failures.

## Data
PostgreSQL holds everything persistent (including document bytes). Redis only caches (agent vectors), rate-limits. No local upload/log directories; logs go to stdout.

## Security
PBKDF2 passwords, JWT access + rotating hashed refresh tokens, ownership + tenant checks on every query (404 for foreign resources), untrusted-content wrapping, audit log. RLS is provided as optional SQL (scripts/optional_rls.sql), not enabled.
