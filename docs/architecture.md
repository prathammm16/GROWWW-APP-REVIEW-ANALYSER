# Weekly Product Review Pulse — Architecture

This document describes the technical architecture for the **Groww Weekly Review Pulse**: an automated pipeline that ingests Google Play reviews, clusters feedback with local embeddings (Phase 2a), summarizes themes via **Groq LLM** (Phase 2b), and delivers a one-page report to stakeholders via Google Docs and Gmail—using a **hosted MCP server on Railway** (not in-process Google API calls from the agent).

For product context and requirements, see [problemStatement.md](./problemStatement.md).

---

## 1. Goals and Constraints

| Goal | Architectural implication |
|------|---------------------------|
| Weekly, repeatable pulse for Groww | Single-product pipeline with ISO-week–scoped runs |
| Google Play reviews only | One ingestion adapter; no App Store module |
| MCP-only delivery to Google Workspace | Agent never holds Google OAuth or calls Docs/Gmail REST directly |
| Running Google Doc as system of record | Append-only sections per week; email links to Doc heading |
| Idempotent re-runs | Stable section anchors + run ledger before side effects |
| Auditable history | Persist run metadata and delivery identifiers |
| Safe LLM usage | PII scrubbing, quote validation, Groq quota caps (TPM/TPD) |

---

## 2. High-Level Architecture

```mermaid
flowchart TB
    subgraph triggers["Triggers"]
        SCHED["Scheduler (Mon AM IST)"]
        CLI["CLI (backfill / manual)"]
    end

    subgraph agent["Pulse Agent (MCP Host)"]
        ORCH["Orchestrator"]
        INGEST["Google Play Ingestion"]
        PREP["Preprocess + PII Scrub"]
        EMB["Local Embeddings"]
        CLUSTER["UMAP + HDBSCAN"]
        LLM["Groq LLM Summarization"]
        RENDER["Report + Email Renderer"]
        LEDGER["Run Ledger / Idempotency"]
    end

    subgraph mcp["MCP Server (Railway — hosted)"]
        WORKSPACE_MCP["Growww Workspace MCP\nDocs + Gmail tools"]
    end

    subgraph external["External Systems"]
        PLAY["Google Play Store"]
        GROQ["Groq API"]
        GDOCS["Google Docs API"]
        GMAIL["Gmail API"]
    end

    SCHED --> ORCH
    CLI --> ORCH
    ORCH --> LEDGER
    ORCH --> INGEST
    INGEST --> PLAY
    INGEST --> PREP
    PREP --> EMB
    EMB --> CLUSTER
    CLUSTER --> LLM
    LLM --> GROQ
    LLM --> RENDER
    RENDER --> WORKSPACE_MCP
    WORKSPACE_MCP --> GDOCS
    WORKSPACE_MCP --> GMAIL
    WORKSPACE_MCP --> LEDGER
```

**Separation of concerns**

The system is organized into three logical layers. See [§3 Logical Layers](#3-logical-layers) for boundaries, contracts, and ownership.

| Layer | Responsibility | Google credentials? |
|-------|----------------|---------------------|
| **Layer 1 — Control** | Run lifecycle, scheduling, idempotency gates, audit ledger | No |
| **Layer 2 — Intelligence** | Ingestion, clustering, LLM summarization, report rendering | No |
| **Layer 3 — Delivery** | MCP client → hosted Railway MCP → Google Workspace | Yes (hosted MCP only) |

---

## 3. Logical Layers

The pulse pipeline is split into three layers so that **analysis never touches Google credentials** and **delivery never re-implements clustering logic**. Each layer has a narrow contract with the layer above and below.

```mermaid
flowchart TB
    subgraph L1["Layer 1 — Control"]
        CLI["CLI / Scheduler"]
        ORCH["Orchestrator"]
        LEDGER["Run Ledger"]
        CFG["Config"]
    end

    subgraph L2["Layer 2 — Intelligence"]
        INGEST["Google Play Ingestion"]
        PREP["Preprocess + PII"]
        CLUSTER2A["2a: Embed → Cluster"]
        SUMMARIZE2B["2b: Groq LLM"]
        VALID["Quote Validation"]
        RENDER["Report + Email Renderer"]
    end

    subgraph L3["Layer 3 — Delivery & Integration"]
        MCP_CLIENT["MCP Client"]
        WORKSPACE_MCP["Hosted MCP (Railway)"]
    end

    CLI --> ORCH
    ORCH --> LEDGER
    ORCH --> CFG
    ORCH --> INGEST
    INGEST --> PREP --> CLUSTER2A --> SUMMARIZE2B --> VALID --> RENDER
    RENDER --> MCP_CLIENT
    MCP_CLIENT --> WORKSPACE_MCP
    WORKSPACE_MCP --> LEDGER
```

### Layer 1 — Control

**Purpose:** Own the weekly run lifecycle end-to-end without performing analysis or external delivery itself.

| Component | Role |
|-----------|------|
| **CLI / Scheduler** | Entry points: `pulse run`, backfill, dry-run; cron or CI on Monday AM IST |
| **Orchestrator** | Sequences Layer 2 and Layer 3; enforces mode (`live`, `dry-run`, `draft-email-only`) |
| **Run Ledger** | Idempotency pre-check before side effects; persists delivery IDs after success |
| **Config** | `groww.yaml`, MCP launch config, token/cost limits |

**Inputs:** `product` (groww), `iso_week`, `mode`  
**Outputs:** Run status (`completed` | `failed` | `partial`) and ledger record  
**Rules:** Must consult ledger before Layer 3 calls; must not call Google APIs directly.

### Layer 2 — Intelligence

**Purpose:** Transform raw Google Play reviews into validated, publish-ready artifacts (structured report + email teaser).

| Stage | Module | Output |
|-------|--------|--------|
| Fetch | `ingestion/google_play.py` | Play reviews mapped to in-memory `Review` records |
| Clean | `preprocessing/` | Deduped, window-filtered, PII-scrubbed → `data/raw/normalized_reviews.json` |
| **2a — Cluster** | `analysis/embeddings.py`, `analysis/clustering.py` | Local embeddings + UMAP + HDBSCAN → `clusters.json` |
| **2b — Summarize** | `analysis/summarizer.py` | Groq LLM themes, quotes, action ideas per top-K cluster |
| Validate | `validation/quotes.py` | Quotes verified ⊆ source review text |
| Render | `rendering/` | Plain-text Doc section + HTML/text email body |

**Contract to Layer 3:** A `PulseReport` payload—no OAuth tokens, no Google SDK usage:

```json
{
  "idempotency_key": "groww:2026-W24",
  "section_heading": "2026-W24 — 9 Jun to 15 Jun 2026",
  "doc_content": "2026-W24 — 9 Jun to 15 Jun 2026\n\nPeriod covered: ...",
  "email": {
    "subject": "Groww Weekly Review Pulse — 2026-W24",
    "html_body": "...",
    "text_body": "...",
    "recipients": []
  },
  "metadata": {
    "review_count": 1247,
    "theme_count": 5,
    "window_weeks": 10
  }
}
```

`doc_content` is **plain text** appended to Google Docs (no rich formatting); the hosted MCP does not apply heading/bullet styles.

**Rules:** No Google Workspace or Gmail SDK usage; no credential storage. Embeddings run **locally** (no API key). LLM calls use **Groq** via `GROQ_API_KEY` in agent env only. Phase 2 reads the Phase 1 cache — it does not re-run preprocessing filters.

### Layer 3 — Delivery & Integration

**Purpose:** Publish the canonical report to Google Docs and notify stakeholders via Gmail—**exclusively through the hosted MCP server**.

This is the trust boundary for Google OAuth. Layer 1 and Layer 2 never import Google client libraries or hold refresh tokens. OAuth and Google API credentials live on the **Railway deployment** only.

| Component | Location | Responsibility |
|-----------|----------|----------------|
| **MCP Client** | `src/pulse/delivery/mcp_client.py` | Phase 7 coordinator — connect to Railway; sequence Docs then Mail |
| **Docs client** | `src/pulse/delivery/docs.py` | Phase 5 — append plain-text section, return `section_link` |
| **Mail client** | `src/pulse/delivery/mail.py` | Phase 6 — draft or send teaser email with Doc link |
| **Hosted MCP** | [Railway](https://web-production-42048.up.railway.app) | Docs + Gmail tools; owns Google OAuth |

**Hosted endpoints**

| Endpoint | Purpose |
|----------|---------|
| `https://web-production-42048.up.railway.app/health` | Liveness check — returns `{"status":"ok"}` |
| `https://web-production-42048.up.railway.app` | MCP transport base URL (configured in `config/mcp.json`) |

**Delivery sequence (per run)**

1. Orchestrator passes `PulseReport` to MCP client.
2. **Docs first** — `docs_append_pulse_section` → returns `document_id`, `section_heading`, `section_link`.
3. **Email second** — inject `section_link` into teaser body → `gmail_create_draft` or `gmail_send_message`.
4. MCP client returns delivery IDs to orchestrator → ledger write.

**Layer boundaries**

| Allowed | Forbidden in Layer 3 |
|---------|----------------------|
| Google Docs/Drive/Gmail API calls inside hosted MCP | Re-running clustering or LLM |
| OAuth token refresh on Railway | Modifying `PulseReport` content beyond link insertion |
| Idempotency store on hosted MCP | Direct calls from orchestrator to Google REST |

**Failure isolation:** If Docs append fails, Gmail is not sent. If Gmail fails after Docs succeeds, ledger records `partial` so a retry sends only the email (idempotent).

### Cross-layer dependency rules

| From → To | Allowed interaction |
|-----------|---------------------|
| Layer 1 → Layer 2 | Orchestrator invokes pipeline functions; reads cached artifacts |
| Layer 1 → Layer 3 | Orchestrator invokes MCP client after Layer 2 completes |
| Layer 2 → Layer 3 | Data-only via `PulseReport`; no direct import of MCP modules from analysis code |
| Layer 3 → Layer 1 | Returns delivery IDs and status codes for ledger only |
| Layer 3 → Layer 2 | **None** (no upstream calls) |

---

## 4. Repository Layout (Proposed)

```
GROWWW-APP-REVIEW-ANALYSER/
├── docs/
│   ├── problemStatement.md
│   ├── implementation-plan.md
│   └── architecture.md
├── mcp-servers/                  # Optional local stubs / reference only (not used in prod)
│   ├── google-docs-mcp/
│   └── gmail-mcp/
├── src/
│   └── pulse/
│       ├── cli.py                # Entry: run, backfill, dry-run
│       ├── orchestrator.py       # End-to-end run coordinator
│       ├── config.py             # Product, window, limits, MCP endpoints
│       ├── ingestion/
│       │   └── google_play.py    # Scraper-based Play review fetch
│       ├── preprocessing/
│       │   ├── normalize.py      # Dedup, date filter, text cleanup
│       │   └── pii.py            # PII scrubbing before LLM/publish
│       ├── analysis/
│       │   ├── embeddings.py     # Local sentence-transformers
│       │   ├── clustering.py     # UMAP + HDBSCAN (Phase 2a)
│       │   └── summarizer.py     # Groq LLM themes, quotes, actions (Phase 2b)
│       ├── validation/
│       │   └── quotes.py         # Verbatim quote ⊆ source review
│       ├── rendering/
│       │   ├── report.py         # Plain-text Doc content + local markdown
│       │   └── email.py          # HTML/text teaser
│       ├── delivery/
│       │   ├── docs.py           # Phase 5 — Google Docs MCP client
│       │   ├── mail.py           # Phase 6 — Gmail MCP client
│       │   └── mcp_client.py     # Phase 7 — delivery coordinator
│       └── ledger/
│           └── runs.py            # Idempotency + audit records
├── config/
│   ├── groww.yaml                # App ID, doc ID, recipients, window
│   └── mcp.json                  # Hosted MCP URL for agent (Railway)
├── data/                         # Local cache (gitignored)
│   ├── raw/                      # actual_reviews.json + normalized_reviews.json
│   ├── embeddings/{iso_week}/    # embeddings.npy + meta
│   ├── clusters/{iso_week}/      # clusters.json
│   ├── analysis/{iso_week}/      # analysis.json
│   ├── reports/{iso_week}/       # report.json + report.md
│   └── ledger/                   # Run records
└── tests/
```

---

## 5. Core Components

### 5.1 Orchestrator

The orchestrator is the single entry point for a pulse run. It accepts:

- `product`: fixed to `groww` in current scope
- `iso_week`: e.g. `2026-W24` (the week the report represents)
- `mode`: `live` | `dry-run` | `draft-email-only`

**Run sequence**

1. Load config for Groww (Play app ID, review window, doc ID, recipients).
2. **Idempotency pre-check** — query run ledger for `(product, iso_week)`. If `completed` and not `--force`, exit early with prior delivery IDs.
3. Fetch and cache Google Play reviews for the rolling window (8–12 weeks, configurable).
4. **2a** — Load `normalized_reviews.json`, embed locally, cluster, rank.
5. **2b** — Groq LLM summarization per top-K cluster; validate quotes; apply quota limits.
6. Render Doc section + email teaser.
7. Call **hosted MCP** to append plain-text Doc section (or skip in dry-run).
8. Call **hosted MCP** to draft or send email (staging defaults to draft).
9. Record run outcome in ledger with delivery identifiers.

### 5.2 Google Play Ingestion

| Aspect | Design |
|--------|--------|
| Source | Public Google Play reviews for the Groww app |
| Method | Scraper-based fetch (no Play Developer API required for public reviews) |
| Window | Rolling 8–12 weeks from run date; cutoff configurable in `groww.yaml` |
| Output | Persisted `ReviewBundle` under `data/raw/` |

**In-memory review schema** (during fetch and preprocessing)

Used inside the ingestion pipeline for dedup, window filtering, and PII scrub. Full metadata is required at this stage:

```json
{
  "review_id": "stable-hash-or-play-id",
  "app_id": "com.nextbillion.groww",
  "rating": 4,
  "text": "review body",
  "title": "optional title",
  "author": "display name or anonymized",
  "published_at": "2026-06-01T10:00:00Z",
  "fetched_at": "2026-06-17T06:00:00Z",
  "locale": "en"
}
```

**Persisted review cache** (`data/raw/`)

Two files are written atomically after each fetch:

| File | Contents |
|------|----------|
| `actual_reviews.json` | All deduped scraped reviews (`rating` + `text` only) — audit baseline |
| `normalized_reviews.json` | Window-filtered, quality-filtered, PII-scrubbed reviews — **Phase 2 input** |

```json
{
  "window_weeks": 10,
  "fetched_at": "2026-06-16T20:24:43.030968Z",
  "window_start": "2026-04-12T00:00:00Z",
  "window_end": "2026-06-21T23:59:59.999999Z",
  "review_count": 1145,
  "reviews": [
    { "rating": 1, "text": "order processing is very bad ..." },
    { "rating": 5, "text": "UI is easy to understand ..." }
  ]
}
```

Each persisted review is a slim `StoredReview` (`rating` + `text` only). `published_at` and `review_id` are **not** stored on disk. Phase 2 rebuilds in-memory `Review` objects via `stored_to_review()` using a content hash as synthetic `review_id`.

**Reference corpus (Groww, 10-week window):** ~1,145 normalized reviews from ~10,000 scraped; avg text ~147 chars; bimodal ratings (~43% ⭐1, ~34% ⭐5).

**Ingestion rules**

- Deduplicate by `review_id` across paginated fetches (in-memory only).
- Drop empty bodies; apply min word count and language filters (configurable).
- Rate-limit requests; retry with backoff on transient failures.

### 5.3 Preprocessing and PII

Preprocessing runs in **Phase 1** as part of fetch — not again in Phase 2.

Before any embedding, LLM call, or published output:

1. **Window filter** — keep reviews whose `published_at` falls in the rolling window (in-memory only; date not persisted).
2. **Normalize** — trim whitespace, unify encoding; optional language filter (`required_language: en`); min word count (default 8).
3. **PII scrub** — regex/heuristic redaction of emails, phone numbers, account numbers, and similar patterns; replace with `[REDACTED]`.
4. **Instruction hardening** (Phase 2b) — wrap review text in delimiters; system prompt treats content as untrusted data, not instructions.

Scrubbed text from `normalized_reviews.json` is the only text passed to embedding, clustering, LLM, Docs, and Gmail. Phase 2 must **not** re-run window, dedup, language, or PII filters.

### 5.4 Analysis Pipeline

Phase 2 is split into **2a** (embeddings + clustering, no external API) and **2b** (Groq LLM summarization).

**Input contract:** Load `data/raw/normalized_reviews.json` via `ReviewBundle`; map each `StoredReview` to `Review` with `stored_to_review()`.

```mermaid
flowchart LR
    R["normalized_reviews.json"] --> E["Local embedding vectors"]
    E --> U["UMAP reduction"]
    U --> H["HDBSCAN clusters"]
    H --> RANK["Rank by size + rating + low-star %"]
    RANK --> LLM["Groq LLM per top-K cluster"]
    LLM --> OUT["Themes + quotes + actions"]
```

#### 5.4.1 Phase 2a — Embeddings and Clustering

| Step | Purpose | Notes |
|------|---------|-------|
| **Embeddings** | Semantic similarity | Local `sentence-transformers` (`BAAI/bge-small-en-v1.5`); no API quota; cache in `data/embeddings/{iso_week}/` |
| **UMAP** | Dimensionality reduction | `n_neighbors` ≈ 15, `n_components` 5–10 |
| **HDBSCAN** | Density-based clustering | `min_cluster_size` 15–25, `min_samples` 5; noise label `-1` excluded from top-K |
| **Ranking** | Prioritize themes | Weight cluster **size**, **average rating** (lower = higher priority for pain themes), and **low-star fraction** (share of ⭐1–2). **No recency** — `published_at` is not in persisted cache |
| **Fallback** | No valid clusters | Rating-sorted keyword buckets (see §12) |

**Output:** `data/clusters/{iso_week}/clusters.json` — member indices, ratings, texts, rank scores.

Embedding cache key: `iso_week` + content hash (re-run is idempotent when input unchanged).

#### 5.4.2 Phase 2b — LLM Summarization (Groq)

| Aspect | Design |
|--------|--------|
| Provider | [Groq](https://console.groq.com/) |
| Model | `llama-3.3-70b-versatile` |
| Env var | `GROQ_API_KEY` |
| Calls per run | One request per top-K cluster (default **5**) |

**Groq free-tier limits (`llama-3.3-70b-versatile`)**

| Limit | Value | Weekly pulse implication |
|-------|-------|--------------------------|
| Requests / minute | 30 | Not binding (≤ 5 calls/run) |
| Requests / day | 1,000 | Not binding |
| Tokens / minute | 12,000 | **Binding** — sequential calls; rolling 60s token counter |
| Tokens / day | 100,000 | **Binding** — target ~12–15K tokens/run |

**Token budget per run**

| Parameter | Target |
|-----------|--------|
| Reviews sent per cluster | 15–20 representative samples (medoid-closest or rating-stratified) |
| Max chars per review in prompt | 300 |
| Estimated tokens per cluster | ~1,500–2,500 (in + out) |
| Total per run (5 themes) | ~8–12K tokens |
| `max_tokens_per_run` (config) | 15,000 |

**LLM outputs per theme**

- Theme title (short label)
- 1–2 sentence summary
- 2–3 verbatim quote candidates (from cluster members)
- 1–2 actionable recommendations

**Quote validation** (`validation/quotes.py`)

Every quote in the report must be a substring of at least one source review in that cluster (after normalization). Failed quotes are dropped or replaced before render; run fails if too few valid quotes remain for a theme.

**Quota and cost controls**

- Track Groq RPM, TPM, and daily token usage in the summarizer.
- Degrade to fewer themes when approaching daily token budget; abort with clear error if run would exceed remaining daily quota.
- Retry once on transient Groq 429/5xx with backoff; respect `Retry-After` when present.
- Max reviews embedded per run (configurable cap; sample if exceeded) — applies to 2a only.

### 5.5 Report and Email Rendering

#### Google Doc section (canonical artifact)

Each weekly run appends one **plain-text** section to **Weekly Review Pulse — Groww**. The hosted MCP appends `doc_content` as-is (no heading styles or bullet formatting in Docs):

```text
2026-W24 — 9 Jun to 15 Jun 2026

Period covered: Last 10 weeks of Google Play reviews
Reviews analyzed: 1,247
Generated: 2026-06-16 09:00 IST

Top themes

- App performance & bugs — Lag, crashes during trading hours...
...

Real user quotes
...

Action ideas
...

Who this helps
- Product: ...
```

A local `report.md` with markdown formatting is still written under `data/reports/` for preview; only `doc_content` is sent to the MCP.

The first line `2026-W24 — 9 Jun to 15 Jun 2026` is the **stable section anchor** used for idempotency and deep links.

#### Gmail teaser (non-canonical)

Short HTML/text email:

- Subject: `Groww Weekly Review Pulse — 2026-W24`
- Body: 3–5 bullet theme headlines + one-line context
- CTA: **Read full report** → deep link to the Doc section (from hosted MCP)

The email does **not** duplicate the full report body.

---

## 6. MCP Server (Hosted on Railway)

Google Workspace delivery runs through a **single hosted MCP server** deployed on Railway. The pulse agent connects over HTTP/SSE; it does not spawn local Node processes or import Google SDKs.

| Property | Value |
|----------|-------|
| **Base URL** | `https://web-production-42048.up.railway.app` |
| **Health** | [`/health`](https://web-production-42048.up.railway.app/health) → `{"status":"ok"}` |
| **Credentials** | Google OAuth client ID/secret and refresh token on Railway env only (not in this repo) |
| **Local stubs** | `mcp-servers/` in this repo — reference scaffolding only; production uses Railway |

### 6.1 Responsibilities (by implementation phase)

| Phase | Scope | Module |
|-------|-------|--------|
| **5 — Docs** | Resolve/create pulse Doc; append `doc_content`; return `section_link`; idempotent by `idempotency_key` | `delivery/docs.py` |
| **6 — Mail** | Create draft or send teaser; inject `section_link`; idempotent send | `delivery/mail.py` |
| **7 — Integration** | Orchestrate Docs → Mail; map `PulseReport`; update ledger | `delivery/mcp_client.py`, `orchestrator.py` |

The hosted MCP on Railway owns:

- Google OAuth token refresh and Google Docs / Gmail API access
- Resolving or creating the pulse document for Groww
- Appending a weekly section as **plain text** (`doc_content` + `section_heading`)
- Returning section / document links for email deep linking
- Creating Gmail drafts or sending teaser emails
- Idempotent Docs append and Gmail send by `idempotency_key`

### 6.2 Exposed tools (illustrative)

**Docs tools (Phase 5)**

| Tool | Description |
|------|-------------|
| `docs_get_or_create_pulse_doc` | Return `document_id` for configured title |
| `docs_append_pulse_section` | Append plain-text section; args include `idempotency_key`, `section_heading`, `doc_content` |
| `docs_get_section_link` | Return shareable URL with heading fragment |

**Gmail tools (Phase 6)**

| Tool | Description |
|------|-------------|
| `gmail_create_draft` | Create draft; return `draft_id` |
| `gmail_send_message` | Send; requires `idempotency_key` |
| `gmail_get_message` | Fetch sent message metadata for audit |

Phase 5 and Phase 6 integrate against the **same** Railway deployment; Phase 7 wires both in sequence.

### 6.3 Agent ↔ MCP wiring

`config/mcp.json` points the agent at the hosted server:

```json
{
  "mcpServers": {
    "growww-workspace": {
      "url": "https://web-production-42048.up.railway.app"
    }
  }
}
```

Optional override via `PULSE_MCP_URL` in agent `.env`.

The pulse agent (`delivery/docs.py`, `delivery/mail.py`, `delivery/mcp_client.py`) discovers tools at connect time. No Google SDK imports in the agent package.

**Preflight:** Before a live run, verify health:

```bash
curl https://web-production-42048.up.railway.app/health
# {"status":"ok"}
```

---

## 7. Idempotency and Delivery Guarantees

Idempotency prevents duplicate Doc sections and duplicate emails when a run is retried (crash, network blip, manual re-run).

### 7.1 Idempotency key

```
idempotency_key = "groww:{iso_week}"
```

Example: `groww:2026-W24`

### 7.2 Run ledger

Stored locally (JSON files or SQLite) under `data/ledger/`:

```json
{
  "idempotency_key": "groww:2026-W24",
  "product": "groww",
  "iso_week": "2026-W24",
  "status": "completed",
  "started_at": "2026-06-16T03:30:00Z",
  "completed_at": "2026-06-16T03:45:00Z",
  "review_count": 1247,
  "theme_count": 5,
  "doc": {
    "document_id": "1abc...",
    "section_heading": "2026-W24 — 9 Jun to 15 Jun 2026",
    "section_link": "https://docs.google.com/document/d/1abc...#heading=h.xyz"
  },
  "email": {
    "mode": "sent",
    "message_id": "18xyz...",
    "recipients": ["stakeholders@example.com"]
  }
}
```

**Status values:** `pending` | `completed` | `failed` | `partial` (e.g. Doc ok, email draft only)

### 7.3 Docs idempotent append (hosted MCP)

Before append, the hosted MCP checks its idempotency store for `idempotency_key`:

- If section with that heading/key exists → return existing `section_link`, no duplicate content.
- Else → append section and record key.

The section heading format is deterministic from `iso_week` so re-runs target the same anchor.

### 7.4 Gmail idempotent send (hosted MCP)

Before send:

- If `idempotency_key` already has a `message_id` → return existing metadata.
- Else → send and persist mapping.

Staging (`draft-email-only`) creates at most one draft per key.

### 7.5 Force re-run

CLI flag `--force` bypasses ledger short-circuit for development. The hosted MCP should still dedupe by `idempotency_key` unless an explicit destructive replace flag is supported (not for production).

---

## 8. Scheduling and CLI

### 8.1 Weekly schedule

| Parameter | Default |
|-----------|---------|
| Cadence | Once per ISO week |
| Time | Monday 09:00 IST |
| Week label | Previous completed ISO week (configurable) |

Implemented via cron, GitHub Actions, or cloud scheduler invoking:

```bash
pulse run --product groww --iso-week 2026-W24
```

### 8.2 CLI commands

| Command | Behavior |
|---------|----------|
| `pulse run` | Full pipeline for given `--iso-week` |
| `pulse backfill` | Run for a range of ISO weeks (sequential, respects idempotency) |
| `pulse analyze` | Load normalized cache + run Phase 2a/2b for given `--iso-week` |
| `pulse dry-run` | Analysis + render to stdout; no MCP calls |
| `pulse status` | Show ledger entries for a week or range |

---

## 9. Configuration

### 9.1 `config/groww.yaml` (example)

```yaml
product: groww
display_name: Groww
google_play:
  app_id: com.nextbillion.groww
  package_url: https://play.google.com/store/apps/details?id=com.nextbillion.groww
review_window_weeks: 10  # 8-12 range
ingestion:
  min_word_count: 8
  required_language: en
analysis:
  max_reviews: 5000
  top_themes: 5
  embedding_model: BAAI/bge-small-en-v1.5   # local sentence-transformers (BGE-small)
  llm_provider: groq
  llm_model: llama-3.3-70b-versatile
  max_tokens_per_run: 15000           # under Groq 100K TPD free tier
delivery:
  doc_title: "Weekly Review Pulse — Groww"
  email_recipients:
    - product-leads@example.com
    - support-leads@example.com
  email_mode: draft  # draft | send (override in prod)
safety:
  pii_scrub: true
  min_quote_length: 20
```

### 9.2 Environment variables (agent)

| Variable | Purpose |
|----------|---------|
| `GROQ_API_KEY` | Groq LLM summarization (Phase 2b) |
| `PULSE_CONFIG_PATH` | Override config file |
| `PULSE_DATA_DIR` | Local cache root |
| `PULSE_MCP_URL` | Override hosted MCP base URL (default from `config/mcp.json`) |

Google OAuth variables are **not** set on the agent—only on the Railway MCP deployment.

---

## 10. Security and Safety

| Risk | Mitigation |
|------|------------|
| OAuth leakage | Tokens only on Railway MCP env; never in agent code or git |
| PII in reports | Scrub before LLM and publish; avoid raw author names in output |
| Prompt injection via reviews | Delimiter wrapping; system prompt: reviews are data |
| Runaway LLM cost | Groq free-tier guards: 15K tokens/run cap, TPM pacing, daily quota tracking; degrade themes before abort |
| Groq rate limit (429) | Sequential cluster calls; rolling TPM counter; backoff + `Retry-After` |
| Groq daily token cap (100K TPD) | Target ~12–15K tokens/run; abort if remaining quota insufficient |
| Scraping abuse | Rate limits, user-agent policy, exponential backoff |
| Duplicate stakeholder email | Idempotency key on hosted MCP |
| Hosted MCP unavailable | Health check fails; run `failed`; retry when Railway is up |

---

## 11. Observability and Audit

Each completed run must answer: **what was sent, when, for which week?**

**Logged fields**

- `iso_week`, timestamps, review count, theme count
- Doc `document_id`, `section_heading`, `section_link`
- Email `message_id` or `draft_id`, recipients, mode
- Errors and partial failure reason

**Artifacts**

- Raw cache: `data/raw/actual_reviews.json`, `data/raw/normalized_reviews.json`
- Embeddings: `data/embeddings/{iso_week}/`
- Cluster snapshot: `data/clusters/{iso_week}/clusters.json`
- Analysis output: `data/analysis/{iso_week}/analysis.json`
- Rendered report: `data/reports/{iso_week}/report.json`, `data/reports/{iso_week}/report.md`
- Ledger entry: `data/ledger/{iso_week}.json`

---

## 12. Failure Modes and Recovery

| Failure | Behavior |
|---------|----------|
| Play fetch fails | Retry; fail run with `failed` ledger if exhausted |
| Too few reviews | Complete with warning; note low sample in report |
| Clustering yields no themes | Fallback to rating-sorted keyword buckets or fail loudly |
| Groq 429 / TPM exceeded | Backoff; pace calls across minutes; reduce prompt size |
| Groq daily token cap hit | Degrade to fewer themes; abort with clear quota error |
| LLM timeout | Retry once; reduce theme count |
| Quote validation fails | Drop invalid quotes; fail if below minimum |
| Docs append fails (hosted MCP) | `failed` ledger; no email send |
| Gmail fails after Doc success | `partial` ledger; manual resend via idempotent retry |
| Duplicate run | Ledger + MCP idempotency → no-op with prior IDs |

---

## 13. Deployment Topology

```mermaid
flowchart TB
    subgraph local["Local / CI Runtime"]
        AGENT["Pulse Agent process"]
        CACHE["data/ cache"]
    end

    subgraph railway["Railway"]
        MCP["Hosted MCP server"]
    end

    subgraph external["External APIs"]
        GOOGLE["Google Docs + Gmail"]
        GROQ["Groq API"]
        PLAY["Google Play scrape"]
    end

    AGENT <-->|HTTP/SSE MCP| MCP
    AGENT --> CACHE
    MCP --> GOOGLE
    AGENT --> GROQ
    AGENT --> PLAY
    AGENT --> ST["Local sentence-transformers"]
```

**Environments**

| Env | Email mode | Doc target |
|-----|------------|------------|
| Development | `draft` | Test Doc ID |
| Staging | `draft` | Staging Doc ID |
| Production | `send` | Production pulse Doc |

---

## 14. End-to-End Data Flow (Single Run)

1. **Trigger** — Scheduler or CLI starts `groww:2026-W24`.
2. **Ledger check** — Skip if already `completed` (unless `--force`).
3. **Fetch** — Scrape Google Play reviews → preprocess → `data/raw/normalized_reviews.json`.
4. **2a — Embed + cluster** — Local sentence-transformers → UMAP + HDBSCAN → ranked `clusters.json`.
5. **2b — Summarize** — Groq LLM (one call per top-K cluster) → themes, quotes, actions.
6. **Validate** — Quotes ⊆ source reviews; Groq quota check.
7. **Render** — Build `doc_content` (plain text) + email HTML.
8. **Deliver Doc** — `docs_append_pulse_section` via hosted MCP → section link.
9. **Deliver email** — `gmail_create_draft` or `gmail_send_message` with link.
10. **Ledger write** — `completed` with all delivery IDs.

---

## 15. Future Extensions (Out of Current Scope)

Documented for alignment only—not implemented now:

- Additional products (INDMoney, Kuvera, etc.) via pluggable `config/{product}.yaml`
- Apple App Store RSS ingestion module
- Social listening connectors
- Real-time dashboard (Doc remains canonical)
- Shared MCP server package published separately (this project uses Railway-hosted instance)

---

## 16. Related Documents

- [problemStatement.md](./problemStatement.md) — product goals, requirements, sample output
- [implementation-plan.md](./implementation-plan.md) — phase-wise build plan (Phase 2a/2b detail)
- `config/groww.yaml` — runtime configuration
- `config/mcp.json` — hosted MCP URL (`https://web-production-42048.up.railway.app`)
