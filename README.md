# Multi-Agent AI Assistant

A multi-agent personal-life assistant. One **Master Orchestrator** (LangGraph) receives every message, decides whether a specialist is needed, retrieves evidence from your uploaded documents and, when the question is time-sensitive, from the internet, then returns a single cited answer.

- **24 specialist agents** (fitness, nutrition, finance, legal, coding, agriculture, and more)
- **General-knowledge fallback**: when no specialist matches, the Orchestrator answers directly (this is not a 25th agent)
- **Local-first LLM**: Ollama (`llama3`) for chat and `all-minilm` for embeddings, with optional Google Gemini
- **RAG over your documents**: PDF, TXT, DOCX and Markdown, stored in PostgreSQL with pgvector
- **Live web search** through DuckDuckGo for current events, scores, prices and other fresh facts
- **Privacy controls**: cloud models are blocked unless the user opts in; retrieved text is treated as untrusted data

> **Status:** developed and run locally on Windows 11 (CPU only, no GPU). An automated pytest suite is included, but no published test results exist yet. See [Known limitations](#known-limitations).

---

## Table of contents

1. [Architecture](#architecture)
2. [How a request flows](#how-a-request-flows)
3. [The 24 agents](#the-24-agents)
4. [How routing works](#how-routing-works)
5. [How internet search works](#how-internet-search-works)
6. [How document retrieval (RAG) works](#how-document-retrieval-rag-works)
7. [Databases and storage](#databases-and-storage)
8. [Security and privacy](#security-and-privacy)
9. [Tech stack](#tech-stack)
10. [Project structure](#project-structure)
11. [Setup (Windows / PowerShell)](#setup-windows--powershell)
12. [Configuration](#configuration)
13. [API overview](#api-overview)
14. [Testing](#testing)
15. [Known limitations](#known-limitations)

---

## Architecture

```mermaid
flowchart TD
    UI[React + TypeScript frontend] -->|REST + SSE streaming| API[FastAPI backend]
    API --> RL[Redis: rate limiting and cache]
    API --> ORCH

    subgraph ORCH[Master Orchestrator - LangGraph]
        G[guard] --> R[route] --> RT[retrieve documents] --> WS[web research] --> EX[execute agents] --> V[validate and cite]
    end

    RT -->|vector + full-text search| PG[(PostgreSQL + pgvector)]
    WS -->|redacted query| DDG[DuckDuckGo]
    EX --> LLMGW[LLM Gateway]
    RT --> EMBGW[Embedding Gateway]
    LLMGW --> OLL[Ollama: llama3]
    LLMGW -.optional, needs user consent.-> GEM[Google Gemini]
    EMBGW --> OLLE[Ollama: all-minilm]
    EMBGW -.optional.-> GEME[Gemini embeddings]
    API --> PG
    ORCH -.traces.-> LS[LangSmith]
```

Key design rules:

- **Agents never call a model provider directly.** They go through a provider-independent **LLM Gateway**; document retrieval goes through a separate **Embedding Gateway**. Either can be switched between Ollama and Gemini without touching agent code.
- **All persistent data lives in PostgreSQL**, including document files and vectors. Redis is only a cache and rate limiter, so losing it never deletes user data.
- **No agent-to-agent loops.** Each agent runs at most once per request, with per-agent timeouts.

---

## How a request flows

The orchestrator is a LangGraph state machine with six steps:

| Step | What it does |
|---|---|
| `guard` | Validates the message, detects emergency language (self-harm, medical emergency, immediate danger) and prepares a safety notice, and detects whether the user is asking about their own documents |
| `route` | Chooses `general`, `single`, `sequential` or `parallel_synthesis` execution and the agents involved (see [routing](#how-routing-works)) |
| `retrieve` | If the user has indexed documents, runs hybrid search and builds numbered, quoted sources |
| `research` | If the question needs fresh information, searches the web and adds numbered web sources |
| `execute` | Runs the chosen agent(s) through the LLM Gateway; streams tokens to the UI; merges multi-agent drafts into one answer |
| `validate` | Removes invalid citation markers, builds the citation list, records knowledge gaps, adds the emergency notice, and redacts secrets from the output |

Streaming uses Server-Sent Events: the UI shows which agents were chosen, then the answer as it is generated.

---

## The 24 agents

Each agent has its own system prompt, safety rules, allowed tools and knowledge namespace. All run on the same configured LLM; they differ in instructions and guardrails.

| # | Agent | Scope |
|---|---|---|
| 1 | Fitness & Exercise | Workouts, training plans, strength, cardio, recovery |
| 2 | Nutrition & Food | Diet, calories, macros, healthy eating, meal planning |
| 3 | Mental Wellness | Stress, anxiety, sleep, mindfulness, coping skills |
| 4 | Healthcare | General health information (no diagnosis, no prescribing) |
| 5 | Family & Parenting | Parenting, child development, pregnancy, elder care |
| 6 | Relationships & Communication | Dating, marriage, friendships, conflict |
| 7 | Personal Finance | Budgeting, saving, debt, loans, insurance |
| 8 | Investment & Wealth | Stocks, funds, retirement, allocation (no guaranteed returns) |
| 9 | Career & Job | Resumes, interviews, job search, negotiation |
| 10 | Legal & Government Services | Legal information, ID and government procedures |
| 11 | Shopping & Product Research | Comparisons, buying guides, deals |
| 12 | Cooking & Recipe | Recipes, techniques, substitutions |
| 13 | Fashion & Personal Grooming | Outfits, skincare, haircare, grooming |
| 14 | Travel & Trip Planning | Itineraries, visas, packing, budgets |
| 15 | Local Discovery & Events | Restaurants, places, events nearby |
| 16 | Personal Safety & Emergency | Scams, preparedness, first-response guidance |
| 17 | Real Estate & Property | Renting, buying, mortgages, tenancy |
| 18 | Technology & Digital Help | Phones, PCs, Wi-Fi, accounts, troubleshooting |
| 19 | News & Daily Information | Current events, headlines, sports scores |
| 20 | Entertainment & Hobbies | Movies, music, books, games, hobbies |
| 21 | Agriculture | Crops, gardening, soil, irrigation, pests |
| 22 | Education & Learning | Study strategies, exam prep, school and college subjects |
| 23 | Coding & Software Development | Programming, debugging, APIs, architecture |
| 24 | Pet Care | Pet health basics, training, feeding |

Domain boundaries: **Coding** handles programming; **Technology** handles consumer-device troubleshooting; **Education** handles study help and non-programming subjects; **Career** handles employment.

Built-in domain safety rules include: no diagnosis or prescribing (Healthcare), crisis guidance (Mental Wellness), no guaranteed returns (Investment), jurisdiction and "not legal advice" (Legal), and no claim that code was executed unless a sandbox actually ran it (Coding).

---

## How routing works

Routing is hybrid. Each stage only runs if the previous one was not confident enough.

```mermaid
flowchart TD
    M[User message] --> K[1. Keyword rules<br/>score every agent]
    K -->|clear winner, or 2+ keyword hits| S[Use matching specialist agents<br/>max 3]
    K -->|ambiguous or no match| E[2. Embedding similarity<br/>message vs agent descriptions]
    E --> L[3. LLM classification<br/>structured JSON, shortlist only]
    L -->|specialist chosen| S
    L -->|general knowledge or nothing fits| GEN[General: Orchestrator answers directly]
    S --> MODE{How many agents?}
    MODE -->|1| SINGLE[single]
    MODE -->|2+, dependent steps| SEQ[sequential]
    MODE -->|2+| PAR[parallel + synthesis]
```

1. **Keyword rules.** Every agent has a keyword list. A message that clearly matches one or more specialists goes straight to them, with no extra LLM call.
2. **Embedding similarity.** For ambiguous messages, the message is compared with each agent's description using the active embedding model (available once the embedding space exists, which is created on the first document upload).
3. **LLM classification.** The LLM picks from a shortlist and returns validated JSON.
4. **General fallback.** If no specialist applies, the Orchestrator answers with the shared LLM. If the classifier fails, the best shortlist match is used, otherwise general.

**Execution modes**

| Mode | When | Behaviour |
|---|---|---|
| `general` | No specialist matches | Orchestrator answers directly |
| `single` | One agent matches | That agent answers, streamed live |
| `parallel_synthesis` | Several domains in one request (for example "workout and diet plan within my budget") | Agents draft in parallel; the Orchestrator merges them into one answer |
| `sequential` | Wording such as "then" or "based on that" | Agents run in order, each seeing the previous notes |

At most `MAX_AGENTS_PER_REQUEST` (default 3) agents run per message, each with a timeout.

---

## How internet search works

Web search is a dedicated step in the pipeline, not something agents can trigger freely.

**When it runs:** the message contains time-sensitive wording (for example *latest, today, current, news, recent, price of, this week*), or the News agent was selected. It is skipped when the user asks about their own documents.

**What happens:**

1. The message is **redacted** (email addresses and long digit strings removed, trimmed to 200 characters).
2. It is sent to **DuckDuckGo** through the `ddgs` package, news results first (they carry dates), then general web results.
3. Results (title, URL, snippet, date) are added as numbered `<source kind="web">` blocks. Each snippet is scanned for instruction-like text and quoted as inert data.
4. The agent is instructed to answer **only from those sources**, mention their dates, and say so if they don't contain the answer.
5. The UI shows citations with clickable links and dates.

**Failure behaviour:** if the search fails or returns nothing, the answer says current information could not be verified instead of guessing, and a note is attached to the response.

**Limits:** results are search snippets, not full pages, and DuckDuckGo is accessed through an unofficial scraper, so it can be rate limited or change without notice. For minute-accurate live scores, a dedicated sports API would be needed. Search can be turned off with `WEB_SEARCH_ENABLED=false`.

---

## How document retrieval (RAG) works

Documents are **indexed for lookup**, not used to fine-tune the model. The model's weights never change.

**Ingestion** (the **+** button in the chat box, formats: PDF, TXT, DOCX, Markdown):

1. File type and content are validated; duplicates are detected by SHA-256 and re-uploads of the same name become new versions.
2. The file bytes are stored in PostgreSQL.
3. Text is extracted with page and heading metadata.
4. Text is split into structure-aware chunks of about 800 characters that never cross a page or heading boundary.
5. Each chunk is embedded (default `all-minilm`, 384 dimensions) and stored with pgvector. Status moves `pending` → `processing` → `ready`.

**Retrieval** at question time:

1. The question is embedded in the **same embedding space** used at ingestion.
2. **Vector search** (pgvector cosine distance, HNSW index) and **PostgreSQL full-text search** both run, always scoped to the current user.
3. Results are merged with **Reciprocal Rank Fusion** and re-ranked by lexical coverage.
4. The top chunks are passed to the agent as numbered sources and cited in the answer.
5. If you ask about "my document" and nothing relevant is found, the app replies that it could not find the answer rather than guessing. Weak matches are never presented as answers.

**Changing embedding models** is a controlled admin migration: a new embedding space is built in the background while the old one keeps serving, and it is only activated when every chunk has been re-embedded without failures. Vectors from different models are never mixed.

---

## Databases and storage

| Store | Used for |
|---|---|
| **PostgreSQL** | Users, sessions, conversations, messages, agent configs and prompt versions, execution and task records, uploaded files (as `BYTEA`), chunks, memories, feedback, audit logs, model usage, events |
| **pgvector** (inside PostgreSQL) | Chunk embeddings (`vector(384)`), HNSW cosine index, embedding model/space metadata |
| **Redis** | Rate limiting and short-lived cache only; losing it never deletes data |

There is no SQLite, MongoDB or separate vector database, and no uploads or logs are written to the local filesystem (logs go to stdout).

Main tables: `users`, `tenants`, `user_profiles`, `conversations`, `messages`, `agents`, `agent_executions`, `agent_tasks`, `documents`, `document_chunks`, `chunk_embeddings`, `embedding_models`, `embedding_spaces`, `evidence_records`, `source_registry`, `tool_registry`, `user_memories`, `agent_memories`, `retrieval_logs`, `evaluation_results`, `feedback`, `audit_logs`, `model_usage_logs`, `application_events`, `refresh_tokens`. Schema changes are managed with Alembic.

---

## Security and privacy

- **Authentication:** registration and login with PBKDF2-hashed passwords, short-lived JWT access tokens, rotating hashed refresh tokens, logout revocation. The first registered account becomes admin.
- **Authorization:** every query is scoped by user and tenant; accessing another user's resource returns 404.
- **Prompt-injection defence:** documents, web results and tool output are untrusted. They are wrapped as quoted data, scanned for instruction-like text, and the system prompt forbids following instructions found inside them.
- **Cloud privacy gate:** Gemini is refused unless the user enables "Allow cloud processing". Fallback to another provider happens only if explicitly configured and, for cloud, only with consent.
- **Memory consent:** nothing is remembered unless the user enables memory and adds items.
- **Redaction:** logs redact keys, tokens and passwords; output is checked for leaked secrets.
- **Emergency handling:** crisis, medical-emergency and danger phrases add an immediate-help notice (the numbers shown are India-specific defaults).
- **Tools:** high-risk tools (purchase, booking, messaging, transactions, code sandbox) require explicit confirmation and are registered but **not connected** to any real service.
- **Audit log:** logins, chats, uploads, deletions and settings changes are recorded.
- **Data rights:** per-user data export and full account deletion endpoints.

---

## Tech stack

**Backend:** Python 3.10, FastAPI, Pydantic, SQLAlchemy 2, Alembic, LangGraph, LangChain Core, HTTPX, PyJWT, pypdf, python-docx, `ddgs`
**Frontend:** React, TypeScript, Vite, Tailwind CSS
**Data:** PostgreSQL + pgvector, Redis
**Models:** Ollama (`llama3:latest`, `all-minilm:latest`); optional Google Gemini
**Observability:** LangSmith tracing, OpenTelemetry (optional), structured JSON logs
**Tests:** pytest

---

## Project structure

```text
.
├── backend/
│   ├── app/
│   │   ├── main.py              FastAPI app, middleware, error handlers
│   │   ├── config.py            settings from .env
│   │   ├── api/                 auth, chat, documents, memory, settings, health routes
│   │   ├── orchestrator/        LangGraph graph and hybrid router
│   │   ├── agents/              24 agent specs, BaseAgent, registry and factory
│   │   ├── llm/                 LLM Gateway, Ollama and Gemini providers
│   │   ├── embeddings/          Embedding Gateway and embedding spaces
│   │   ├── rag/                 extraction, chunking, ingestion, retrieval, migration
│   │   ├── intelligence/        web research, DuckDuckGo provider, validation, gap detection
│   │   ├── tools/               tool registry with confirmation gates
│   │   ├── memory/              consent-based memory
│   │   ├── guardrails/          injection scan, emergency notices, output guard
│   │   ├── database/            SQLAlchemy models and sessions
│   │   ├── cache/               Redis client and rate limiter
│   │   └── logging/             JSON logging, redaction, LangSmith and OpenTelemetry setup
│   ├── alembic/                 migrations
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
├── frontend/                    React + TypeScript + Tailwind UI
├── scripts/                     setup and utility scripts
└── docs/                        architecture notes and status
```

---

## Setup (Windows / PowerShell)

**Prerequisites:** Python 3.10, Node.js 18+, PostgreSQL with the **pgvector** extension, Redis (Docker, WSL2 or Memurai on Windows), and [Ollama](https://ollama.com).

```powershell
# 1. Models
ollama pull llama3:latest
ollama pull all-minilm:latest

# 2. Backend
cd backend
python -m venv .venv            # or use a conda environment
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env     # then edit .env (see Configuration)

# 3. Database (pgvector must be available on the server)
alembic upgrade head

# 4. Run the backend
uvicorn app.main:app --reload --port 8000

# 5. Frontend (new terminal)
cd ..\frontend
npm install
npm run dev                     # http://localhost:5173
```

Health check: `http://localhost:8000/api/v1/ready` reports PostgreSQL, pgvector, Redis, Ollama and (optional) Gemini. Interactive API docs: `http://localhost:8000/docs`.

If your database password contains special characters (`@`, `#`, `/`, `:`, `%`), URL-encode it in `DATABASE_URL` (for example `@` becomes `%40`).

---

## Configuration

Copy `backend/.env.example` to `backend/.env`. **Never commit `.env`.**

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Required. Random string of 32+ characters (`python -c "import secrets;print(secrets.token_urlsafe(48))"`) |
| `DATABASE_URL` | Required. `postgresql+psycopg://USER:ENCODED_PASSWORD@localhost:5432/DBNAME` |
| `REDIS_URL` | Default `redis://localhost:6379/0` |
| `OLLAMA_BASE_URL`, `OLLAMA_CHAT_MODEL`, `OLLAMA_EMBED_MODEL` | Ollama endpoint and models (`llama3:latest`, `all-minilm:latest`) |
| `EMBEDDING_DIM` | Must match the embedding model (384 for `all-minilm`) |
| `DEFAULT_LLM_PROVIDER`, `DEFAULT_EMBED_PROVIDER` | `ollama` or `gemini` |
| `GEMINI_API_KEY`, `GEMINI_CHAT_MODEL`, `GEMINI_EMBED_MODEL` | Optional Gemini; model names must come from Google's current model list |
| `LLM_FALLBACK_PROVIDER` | Empty by default, so no silent fallback to another provider |
| `WEB_SEARCH_ENABLED`, `SEARCH_MAX_RESULTS`, `SEARCH_REGION`, `SEARCH_TIMELIMIT` | DuckDuckGo search (`d`=day, `w`=week, `m`, `y`, or blank) |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | Optional LangSmith tracing |
| `MAX_UPLOAD_MB`, `RATE_LIMIT_PER_MINUTE`, `MAX_AGENTS_PER_REQUEST`, `AGENT_TIMEOUT_SECONDS` | Limits |

---

## API overview

Versioned under `/api/v1`; full schema at `/docs`.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout` |
| Chat | `POST /chat` (supports `stream: true` for SSE), `GET/PATCH/DELETE /conversations[/{id}]` |
| Agents | `GET /agents`, `/agents/{id}`, `/agents/{id}/status` |
| Documents | `POST /documents/upload`, `GET /documents[/{id}]`, `DELETE /documents/{id}` |
| Memory | `GET/POST /memory`, `DELETE /memory/{id}` |
| Settings | `GET/PUT /settings`, `GET /settings/providers`, `GET/DELETE /me`, `GET /me/export` |
| Admin | `GET /embeddings/spaces`, `POST /embeddings/migrate`, `POST /embeddings/spaces/{id}/activate` |
| Health | `GET /health`, `GET /ready` |

---

## Testing

```powershell
cd backend
pytest -m "not integration and not ollama and not gemini"   # unit tests, no services
pytest -m integration                                       # needs PostgreSQL (omnimind_test DB) and Redis
pytest -m ollama                                            # needs Ollama with both models
pytest -m gemini                                            # needs Gemini key and model names
```

Unit tests cover agent count, auth, injection detection, citation validation, routing, chunking, file validation and tool permissions. Integration tests cover cross-user access isolation and memory consent.

---

## Known limitations

- **CPU speed:** `llama3` on a CPU takes seconds to minutes per answer, and multi-agent answers are slower.
- **Web search:** unofficial DuckDuckGo scraper returning snippets; not a live feed and can be rate limited.
- **Scanned PDFs** are not supported (no OCR). Image upload is not implemented.
- **Document scope:** retrieval searches all of a user's documents; documents are not yet attached to individual agents.
- **Routing:** keyword-based routing can miss unusual wording; such messages fall through to LLM classification or the general answer. Thresholds are untuned heuristics.
- **Tools:** only the calculator is functional. Weather, maps, news, product search, booking, purchases, messaging, financial transactions and the code sandbox are registered but not connected.
- **Background jobs:** document processing uses FastAPI background tasks with persistent task records; a job interrupted by a restart is not retried automatically.
- **Not production hardened:** no backup or recovery setup, PostgreSQL row-level security is provided only as optional SQL, and the project has not been deployed to the cloud.
- **Medical, legal and financial answers** are general information only and not professional advice.

---

## Contributing and license

No license file is included yet. Add one before sharing the repository publicly (for example MIT or Apache-2.0).
