# Weekly Product Review Pulse — Implementation Plan

Phase-wise build plan for the **Groww Google Play Review Pulse**, derived from [problemStatement.md](./problemStatement.md) and [architecture.md](./architecture.md).

**Scope reminder:** Groww only · Google Play only · Docs + Gmail delivery via **hosted MCP on Railway** ([health check](https://web-production-42048.up.railway.app/health)).

---

## Overview

```mermaid
gantt
    title Implementation Phases (indicative)
    dateFormat  YYYY-MM-DD
    section Foundation
    Phase 0 — Scaffold           :p0, 2026-06-17, 5d
    section Intelligence
    Phase 1 — Ingestion          :p1, after p0, 7d
    Phase 2 — Analysis           :p2, after p1, 10d
    Phase 3 — Rendering          :p3, after p2, 5d
    section Control
    Phase 4 — Orchestration      :p4, after p0, 7d
    section Delivery
    Phase 5 — Docs (Railway)     :p5, after p0, 4d
    Phase 6 — Mail (Railway)     :p6, after p0, 4d
    Phase 7 — Integration        :p7, after p3 p4 p5 p6, 7d
    section Production
    Phase 8 — Hardening          :p8, after p7, 7d
    Phase 9 — Launch             :p9, after p8, 3d
```

Phases 4, 5, and 6 can run **in parallel** after Phase 0. Phases 1–3 are sequential (Layer 2). Phase 7 merges all layers.

| Phase | Name | Layer | Outcome |
|-------|------|-------|---------|
| 0 | Project scaffold | — | Runnable repo, config, dev tooling |
| 1 | Google Play ingestion | Layer 2 | Cached, normalized Groww reviews |
| 2 | Analysis pipeline (2a cluster + 2b Groq LLM) | Layer 2 | Themes, quotes, actions from clusters |
| 3 | Report rendering | Layer 2 | `PulseReport` artifact + dry-run output |
| 4 | Control & ledger | Layer 1 | CLI, orchestrator skeleton, idempotency store |
| 5 | Google Docs (Railway MCP) | Layer 3 | Plain-text Doc append + section link |
| 6 | Gmail / Mail (Railway MCP) | Layer 3 | Draft or send teaser email with Doc link |
| 7 | End-to-end integration | L1 + L2 + L3 | Full weekly run via MCP |
| 8 | Hardening & staging | All | Safety, audit, failure recovery |
| 9 | Scheduling & launch | Layer 1 | Weekly automation, first prod pulse |

**Estimated total:** ~9–11 weeks (single developer; parallel work on Phases 4/5/6 reduces calendar time).

---

## Phase 0 — Project Scaffold

**Goal:** Establish repository structure, dependencies, and configuration so later phases plug into a consistent foundation.

**Architecture refs:** [§4 Repository Layout](./architecture.md#4-repository-layout-proposed), [§9 Configuration](./architecture.md#9-configuration)

### Tasks

| # | Task | Owner module |
|---|------|--------------|
| 0.1 | Create directory layout per architecture (`src/pulse/`, `mcp-servers/`, `config/`, `data/`, `tests/`) | — |
| 0.2 | Initialize Python project (`pyproject.toml` or `requirements.txt`); pin core deps (numpy, scikit-learn, umap-learn, hdbscan, httpx, pyyaml, pydantic) | — |
| 0.3 | Add `config/groww.yaml` with Groww Play app ID, review window, analysis limits, delivery placeholders | `config/` |
| 0.4 | Add `config/mcp.json` with hosted Railway MCP URL | `config/` |
| 0.5 | Add `.gitignore` for `data/`, `.env`, MCP server secrets | — |
| 0.6 | Implement `src/pulse/config.py` — load and validate `groww.yaml` | `config.py` |
| 0.7 | Add `.env.example` for agent (`GROQ_API_KEY`, `PULSE_DATA_DIR`) | — |
| 0.8 | Keep `mcp-servers/` stubs as optional local reference (production uses Railway) | `mcp-servers/` |

### Deliverables

- [ ] Repo matches proposed layout
- [ ] `pulse --help` exits cleanly (empty CLI stub)
- [ ] `groww.yaml` loads without error
- [ ] `data/` directories created at runtime, gitignored

### Acceptance criteria

- New developer can clone, install deps, and run CLI stub in &lt; 15 minutes.
- No Google credentials in agent code or committed files.

### Dependencies

None.

---

## Phase 1 — Google Play Ingestion & Preprocessing

**Goal:** Fetch and normalize Groww Google Play reviews for a configurable rolling window; persist raw data for audit.

**Architecture refs:** [§5.2 Google Play Ingestion](./architecture.md#52-google-play-ingestion), [§5.3 Preprocessing and PII](./architecture.md#53-preprocessing-and-pii)

### Tasks

| # | Task | Owner module |
|---|------|--------------|
| 1.1 | Implement scraper in `ingestion/google_play.py` — paginate public Play reviews for `com.nextbillion.groww` | `ingestion/` |
| 1.2 | Normalize to review record schema (`review_id`, `rating`, `text`, `published_at`, etc.) | `ingestion/` |
| 1.3 | Filter to rolling window (8–12 weeks from config) | `preprocessing/normalize.py` |
| 1.4 | Deduplicate by `review_id`; drop empty bodies | `preprocessing/normalize.py` |
| 1.5 | Implement PII scrubbing (email, phone, account patterns → `[REDACTED]`) | `preprocessing/pii.py` |
| 1.6 | Persist raw + scrubbed payloads to `data/raw/{iso_week}/` | `ingestion/` |
| 1.7 | Add rate limiting, retries with backoff, user-agent policy | `ingestion/` |
| 1.8 | Unit tests: dedup, window filter, PII patterns | `tests/` |

### Deliverables

- [ ] `fetch_reviews(iso_week) -> list[Review]` function
- [ ] JSON files under `data/raw/{iso_week}/reviews.json`
- [ ] CLI subcommand: `pulse fetch --iso-week 2026-W24` (ingestion only)

### Acceptance criteria

- Fetches ≥ 100 reviews for Groww in a test run (or documents Play access constraints).
- No duplicate `review_id` in output.
- PII patterns in sample fixtures are redacted before save.
- Raw data reproducible from a second fetch (idempotent file write).

### Dependencies

Phase 0.

---

## Phase 2 — Analysis Pipeline

**Goal:** Cluster reviews into themes and produce LLM summaries with validated verbatim quotes.

**Architecture refs:** [§5.4 Analysis Pipeline](./architecture.md#54-analysis-pipeline), [§10 Security and Safety](./architecture.md#10-security-and-safety)

**Input contract:** Phase 2 reads **`data/raw/normalized_reviews.json`** produced by Phase 1. Each review is a slim `StoredReview` (`rating` + `text` only). Do **not** re-run window, dedup, language, or PII filters — those are already applied. Rebuild in-memory `Review` objects via `stored_to_review()` for analysis.

**Corpus reference (Groww, 10-week window):** ~1,145 reviews after Phase 1 filters (from ~10,000 scraped). Avg text length ~147 chars; bimodal ratings (~43% ⭐1, ~34% ⭐5); distinct semantic themes (charges, withdrawal, UI, bugs, trading, support, charts/MF). Suitable for UMAP + HDBSCAN at this scale.

---

### Phase 2a — Embeddings & Clustering

**Goal:** Turn normalized review text into ranked theme clusters — no LLM calls.

**Provider:** Local / offline embeddings (no Groq, no paid API quota). Use `sentence-transformers` with **`BAAI/bge-small-en-v1.5`** (BGE-small); vectors cached per ISO week.

#### Tasks

| # | Task | Owner module |
|---|------|--------------|
| 2a.1 | Load `ReviewBundle` from `normalized_reviews.json`; map to `Review` via `stored_to_review()` | `ingestion/google_play.py` |
| 2a.2 | Batch embed review `text` only; cache vectors in `data/embeddings/{iso_week}/` | `analysis/embeddings.py` |
| 2a.3 | UMAP reduction (`n_neighbors` ≈ 15, `n_components` 5–10) + HDBSCAN (`min_cluster_size` 15–25, `min_samples` 5) | `analysis/clustering.py` |
| 2a.4 | Rank clusters by **size**, **average rating** (lower = higher priority for pain themes), and **low-star fraction** (share of ⭐1–2 reviews). **Do not rank by recency** — `published_at` is not persisted in `StoredReview` | `analysis/clustering.py` |
| 2a.5 | HDBSCAN fallback — if no valid clusters, rating-sorted keyword buckets (architecture §12) | `analysis/clustering.py` |
| 2a.6 | Persist cluster snapshot to `data/clusters/{iso_week}/clusters.json` | `analysis/` |
| 2a.7 | Tests: clustering on fixture dataset; fallback path; rank order respects low-star weighting | `tests/` |

#### Deliverables

- [ ] `cluster_reviews(reviews) -> ClusterResult` with ranked clusters
- [ ] `embeddings.npy` + `clusters.json` per ISO week

#### Acceptance criteria

- Produces ≥ 3 usable clusters on the current Groww normalized corpus (~1,100 reviews).
- Noise bucket (HDBSCAN label `-1`) excluded from top-K selection.
- Cluster ranking does **not** depend on `published_at` (not available in persisted format).
- Embedding cache keyed by `iso_week` + content hash; re-run is idempotent when input unchanged.

---

### Phase 2b — LLM Summarization (Groq)

**Goal:** Name themes, pull verbatim quotes, and propose actions for the top-K clusters from 2a.

**Provider:** [Groq](https://console.groq.com/) · model **`llama-3.3-70b-versatile`** · env var **`GROQ_API_KEY`**

#### Groq free-tier limits (`llama-3.3-70b-versatile`)

| Limit | Value | Implication for weekly pulse |
|-------|-------|------------------------------|
| Requests / minute | 30 | Not binding — max 5 calls/run (one per theme) |
| Requests / day | 1,000 | Not binding — 1 run ≈ 5 requests |
| Tokens / minute | 12,000 | **Binding** — pace calls; cap per-cluster prompt size |
| Tokens / day | 100,000 | **Binding** — target ~12–15K tokens/run; leave headroom for retries/backfill |

#### Token budget design (fits Groq limits)

| Parameter | Target | Rationale |
|-----------|--------|-----------|
| LLM calls per run | `top_themes` (default **5**) | 1 request per cluster; well under 30 RPM and 1K RPD |
| Reviews sent per cluster | **15–20** representative samples | Medoid-closest or stratified by rating; not full cluster |
| Max chars per review in prompt | **300** | Keeps input ~750–1,000 tokens/cluster |
| Estimated tokens per cluster | ~1,500–2,500 (in + out) | 5 clusters ≈ **8–12K tokens/run** |
| `max_tokens_per_run` (config) | **15,000** | Under 100K daily cap; room for ~6 runs/day if needed |
| Inter-call delay | Auto if **12K TPM** exceeded | Sequential calls with rolling 60s token counter |

#### Tasks

| # | Task | Owner module |
|---|------|--------------|
| 2b.1 | Groq client — `llama-3.3-70b-versatile`; read `GROQ_API_KEY` from env | `analysis/summarizer.py` |
| 2b.2 | One LLM call per top-K cluster — theme title, 1–2 sentence summary, 2–3 quote candidates, 1–2 action ideas | `analysis/summarizer.py` |
| 2b.3 | Instruction hardening — delimiter wrapping; system prompt treats reviews as untrusted data, not instructions | `analysis/summarizer.py` |
| 2b.4 | Quote validation — every quote must be substring of a source review in that cluster | `validation/quotes.py` |
| 2b.5 | Rate + quota controls — track RPM/TPM/RPD; degrade to fewer themes if daily token budget low; abort with clear error if run would exceed remaining daily quota | `analysis/summarizer.py` |
| 2b.6 | Retry once on transient Groq 429/5xx with backoff; respect `Retry-After` when present | `analysis/summarizer.py` |
| 2b.7 | Tests: quote validation pass/fail; mock Groq responses; token budget degrade path | `tests/` |

#### Deliverables

- [ ] `summarize_clusters(clusters) -> AnalysisResult` with ranked themes
- [ ] `analyze(reviews) -> AnalysisResult` — orchestrates 2a + 2b
- [ ] CLI subcommand: `pulse analyze --iso-week 2026-W24` (load normalized cache + analyze)

#### Acceptance criteria

- Produces 3–5 themes for the current Groww normalized set (configurable `top_themes`).
- All published quotes pass substring validation against cluster source text.
- Single weekly run stays **≤ 15K tokens** and **≤ 5 Groq requests** under normal config.
- Run degrades gracefully (fewer themes) when approaching daily token limit; never silently exceeds 100K TPD.
- No raw PII in LLM prompts (post–Phase 1 scrub text only).

---

### Phase 2 — Combined exit criteria

- [ ] End-to-end `pulse analyze` on `normalized_reviews.json` produces `clusters.json` + theme summaries
- [ ] Embeddings cached locally; LLM calls go through Groq only

### Dependencies

Phase 1.

---

## Phase 3 — Report Rendering

**Goal:** Transform analysis output into a `PulseReport` — Doc blocks + email teaser — matching the sample in the problem statement.

**Architecture refs:** [§5.5 Report and Email Rendering](./architecture.md#55-report-and-email-rendering), [§3 Layer 2 — Intelligence](./architecture.md#layer-2--intelligence) (`PulseReport` contract)

### Tasks

| # | Task | Owner module |
|---|------|--------------|
| 3.1 | Define `PulseReport` Pydantic model (idempotency key, section heading, `doc_content`, email, metadata) | `rendering/` or `models.py` |
| 3.2 | Implement deterministic section heading from ISO week (e.g. `2026-W24 — 9 Jun to 15 Jun 2026`) | `rendering/report.py` |
| 3.3 | Build plain-text `doc_content` for MCP append: period, review count, themes, quotes, actions, “who this helps” | `rendering/report.py` |
| 3.4 | Build email teaser — subject, 3–5 theme bullets, placeholder for Doc link | `rendering/email.py` |
| 3.5 | Save rendered report to `data/reports/{iso_week}/report.json` (+ `report.md`) | `rendering/` |
| 3.6 | CLI `pulse dry-run` — full pipeline through render; print report to stdout / write JSON | `cli.py` |

### Deliverables

- [ ] `PulseReport` schema documented and serialized
- [ ] `report.json` matches problem statement sample structure
- [ ] `pulse dry-run --iso-week 2026-W24` produces readable one-page output

### Acceptance criteria

- Section heading is stable and derived only from `iso_week` (idempotency anchor).
- Email body does **not** contain full report — only teaser bullets.
- Dry-run performs zero MCP or Google API calls.
- Output includes “who this helps” for Product, Support, Leadership.

### Dependencies

Phase 2.

---

## Phase 4 — Control Layer (Orchestrator & Ledger)

**Goal:** Run lifecycle management, idempotency pre-checks, and CLI — without delivery yet.

**Architecture refs:** [§3 Layer 1 — Control](./architecture.md#layer-1--control), [§5.1 Orchestrator](./architecture.md#51-orchestrator), [§7 Idempotency](./architecture.md#7-idempotency-and-delivery-guarantees), [§8 Scheduling and CLI](./architecture.md#8-scheduling-and-cli)

> **Parallel track:** Can start after Phase 0; does not require Phases 1–3 to begin ledger/CLI work. Full orchestration wires in Phase 7.

### Tasks

| # | Task | Owner module |
|---|------|--------------|
| 4.1 | Implement run ledger (`data/ledger/{iso_week}.json`) with status lifecycle | `ledger/runs.py` |
| 4.2 | Idempotency key: `groww:{iso_week}`; pre-check before side effects | `ledger/runs.py` |
| 4.3 | Orchestrator skeleton — modes: `live`, `dry-run`, `draft-email-only` | `orchestrator.py` |
| 4.4 | Wire Phases 1–3 into orchestrator for `dry-run` path | `orchestrator.py` |
| 4.5 | CLI commands: `run`, `backfill`, `dry-run`, `status` | `cli.py` |
| 4.6 | `--force` flag to bypass ledger short-circuit (dev only) | `cli.py` |
| 4.7 | Ledger schema: timestamps, review_count, theme_count, status | `ledger/runs.py` |
| 4.8 | Tests: duplicate run detection; ledger read/write | `tests/` |

### Deliverables

- [ ] `pulse dry-run` runs end-to-end through Layer 2
- [ ] `pulse status --iso-week 2026-W24` shows ledger entry or “not found”
- [ ] Re-running dry-run does not require special idempotency (no side effects)

### Acceptance criteria

- Orchestrator sequences Layer 2 steps in architecture order.
- Ledger records `pending` → `completed` / `failed` transitions.
- `pulse backfill --from W20 --to W24` invokes sequential runs (dry-run safe).

### Dependencies

Phase 0 (Phase 3 needed for full dry-run wiring).

---

## Phase 5 — Google Docs (Hosted Railway MCP)

**Goal:** Integrate **Google Docs delivery** with the hosted Railway MCP — append plain-text weekly sections and obtain section deep links.

**Hosted server**

| Property | Value |
|----------|-------|
| Base URL | `https://web-production-42048.up.railway.app` |
| Health | [`/health`](https://web-production-42048.up.railway.app/health) → `{"status":"ok"}` |

**Architecture refs:** [§6 MCP Server (Hosted on Railway)](./architecture.md#6-mcp-server-hosted-on-railway), [§3 Layer 3 — Delivery](./architecture.md#layer-3--delivery--integration)

> **Parallel track:** Can start after Phase 0; independent of Phases 1–3 and Phase 6 (Mail).

### Tasks

| # | Task | Owner module |
|---|------|--------------|
| 5.1 | Confirm health endpoint returns `{"status":"ok"}` | — |
| 5.2 | Update `config/mcp.json` — point to Railway base URL | `config/` |
| 5.3 | Add `PULSE_MCP_URL` to `.env.example` (optional override) | — |
| 5.4 | Discover and document Docs tools on live server | `delivery/docs.py` |
| 5.5 | Implement Docs client — `docs_get_or_create_pulse_doc` | `delivery/docs.py` |
| 5.6 | Implement `docs_append_pulse_section` — args: `idempotency_key`, `section_heading`, `doc_content` (plain text) | `delivery/docs.py` |
| 5.7 | Implement `docs_get_section_link` — return URL with heading fragment | `delivery/docs.py` |
| 5.8 | Verify idempotent append by `idempotency_key` on hosted server | manual test |
| 5.9 | Health preflight helper before Doc append | `delivery/docs.py` |
| 5.10 | Manual test: append sample `doc_content` to staging Doc | — |

### Deliverables

- [ ] `curl https://web-production-42048.up.railway.app/health` returns ok
- [ ] `config/mcp.json` references Railway URL
- [ ] `delivery/docs.py` appends section and returns `section_link`
- [ ] Re-append with same `idempotency_key` is a no-op

### Acceptance criteria

- Agent has zero Google SDK imports; Docs calls go through Railway MCP only.
- `doc_content` is plain text (no rich formatting).
- OAuth tokens never committed to this git repo (managed on Railway only).

### Dependencies

Phase 0. Hosted MCP deployed and healthy on Railway. Google Docs API enabled on the Railway side.

---

## Phase 6 — Gmail / Mail (Hosted Railway MCP)

**Goal:** Integrate **Gmail delivery** with the same hosted Railway MCP — create drafts or send teaser emails with the Doc section link.

**Architecture refs:** [§6 MCP Server (Hosted on Railway)](./architecture.md#6-mcp-server-hosted-on-railway), [§3 Layer 3 — Delivery](./architecture.md#layer-3--delivery--integration)

> **Parallel track:** Can start after Phase 0; independent of Phase 5 (Docs). Requires `section_link` from Docs for production emails (supplied manually in tests until Phase 7).

### Tasks

| # | Task | Owner module |
|---|------|--------------|
| 6.1 | Discover and document Gmail tools on live server | `delivery/mail.py` |
| 6.2 | Implement `gmail_create_draft` — HTML + plain text, recipients | `delivery/mail.py` |
| 6.3 | Implement `gmail_send_message` — with `idempotency_key` | `delivery/mail.py` |
| 6.4 | Implement `gmail_get_message` — fetch metadata for audit | `delivery/mail.py` |
| 6.5 | Inject `section_link` into email teaser (`{{section_link}}` placeholder) | `delivery/mail.py` |
| 6.6 | Verify idempotent send by `idempotency_key` on hosted server | manual test |
| 6.7 | Respect `email_mode: draft` vs `send` from `groww.yaml` | `delivery/mail.py` |
| 6.8 | Manual test: create draft with “Read full report” link | — |

### Deliverables

- [ ] `delivery/mail.py` creates draft by default
- [ ] Send path works behind `email_mode: send`
- [ ] Re-send with same `idempotency_key` returns original `message_id`

### Acceptance criteria

- Email body is teaser-only (not full report); contains working Doc deep link.
- Staging defaults to draft; no accidental prod send without config change.
- Agent has zero Google SDK imports.

### Dependencies

Phase 0. Same Railway MCP as Phase 5. Gmail API enabled on the Railway side.

---

## Phase 7 — End-to-End Integration

**Goal:** Connect Layer 1 → Layer 2 → Layer 3 for a complete weekly pulse run (Docs then Mail).

**Architecture refs:** [§3 Cross-layer dependency rules](./architecture.md#cross-layer-dependency-rules), [§14 End-to-End Data Flow](./architecture.md#14-end-to-end-data-flow-single-run)

### Tasks

| # | Task | Owner module |
|---|------|--------------|
| 7.1 | Implement MCP coordinator — HTTP/SSE to Railway; invoke Docs then Mail | `delivery/mcp_client.py` |
| 7.2 | Map `PulseReport` fields to Docs + Mail tool arguments | `delivery/mcp_client.py` |
| 7.3 | Delivery sequence: Docs append → inject `section_link` → Gmail draft/send | `orchestrator.py` |
| 7.4 | Update ledger with `document_id`, `section_heading`, `section_link`, `message_id` / `draft_id` | `ledger/runs.py` |
| 7.5 | Failure isolation — Docs fail → skip Gmail; Gmail fail → ledger `partial` | `orchestrator.py` |
| 7.6 | `pulse run --iso-week 2026-W24` — full live path against test Doc + draft email | `cli.py` |
| 7.7 | Idempotent re-run — second `pulse run` same week returns prior IDs, no duplicates | — |
| 7.8 | Integration test: mock MCP OR test against Railway staging Doc | `tests/` |

### Deliverables

- [ ] Single command produces Doc section + email draft
- [ ] Ledger entry with full delivery metadata
- [ ] Idempotent re-run verified manually

### Acceptance criteria

- Matches 12-step flow in architecture §14.
- Email contains deep link to new Doc section heading.
- `partial` status recoverable — retry sends only Gmail.
- `dry-run` still skips all MCP calls.

### Dependencies

Phases 3, 4, 5, and 6 complete.

---

## Phase 8 — Hardening, Safety & Staging

**Goal:** Production-quality error handling, observability, and environment separation before go-live.

**Architecture refs:** [§10 Security](./architecture.md#10-security-and-safety), [§11 Observability](./architecture.md#11-observability-and-audit), [§12 Failure Modes](./architecture.md#12-failure-modes-and-recovery), [§13 Deployment](./architecture.md#13-deployment-topology)

### Tasks

| # | Task | Area |
|---|------|------|
| 8.1 | Environment profiles — dev/staging/prod `groww.yaml` overrides (Doc ID, recipients, `email_mode`) | `config/` |
| 8.2 | Staging defaults to `email_mode: draft`; prod requires explicit `send` | `config/` |
| 8.3 | Structured logging — iso_week, step, duration, review_count, delivery IDs | `orchestrator.py` |
| 8.4 | Handle failure modes: Play fetch retry, low review count warning, LLM timeout retry | per module |
| 8.5 | Quote validation hard-fail threshold — minimum valid quotes per theme | `validation/quotes.py` |
| 8.6 | Clustering fallback — rating-sorted buckets if HDBSCAN yields no clusters | `analysis/clustering.py` |
| 8.7 | Audit artifact checklist — raw, clusters, report, ledger all present post-run | `ledger/runs.py` |
| 8.8 | Security review — no secrets in agent, PII scrub on all publish paths | — |
| 8.9 | Runbook doc — Railway MCP health, OAuth refresh (Railway console), failed partial recovery, `--force` usage | `docs/` |

### Deliverables

- [ ] Staging E2E run with draft email
- [ ] Failure injection tests (MCP down, LLM timeout)
- [ ] Runbook for operators

### Acceptance criteria

- “What was sent when, for which week?” answerable from ledger + logs alone.
- Staging cannot accidentally send live email without config change.
- All failure modes in architecture §12 have documented behavior.

### Dependencies

Phase 7.

---

## Phase 9 — Scheduling & Production Launch

**Goal:** Automate weekly runs and deliver the first production pulse to stakeholders.

**Architecture refs:** [§8 Scheduling and CLI](./architecture.md#8-scheduling-and-cli), [Delivery Expectations](./problemStatement.md#delivery-expectations-stakeholder-facing)

### Tasks

| # | Task | Area |
|---|------|------|
| 9.1 | Schedule weekly job — Monday 09:00 IST (cron, GitHub Actions, or cloud scheduler) | CI / infra |
| 9.2 | Scheduler invokes `pulse run --product groww --iso-week <previous-week>` | — |
| 9.3 | Backfill historical ISO weeks if needed (`pulse backfill`) | `cli.py` |
| 9.4 | Create production Google Doc: *Weekly Review Pulse — Groww* | manual |
| 9.5 | Configure production recipients; set `email_mode: send` | `config/` |
| 9.6 | First production run + stakeholder sign-off on format | — |
| 9.7 | Monitor first 2–3 weekly runs; tune `top_themes`, window, Groq token budget | — |

### Deliverables

- [ ] Automated weekly execution
- [ ] Production Doc with ≥ 1 weekly section
- [ ] Stakeholders receive email with working Doc link

### Acceptance criteria

- Weekly run completes without manual intervention.
- Doc section labeled with ISO week; email teaser links to correct heading.
- Backfill respects idempotency across weeks.

### Dependencies

Phase 8.

---

## Phase Summary Checklist

Use this as a progress tracker across the build:

| Phase | Layer | Key exit signal |
|-------|-------|-----------------|
| ☐ 0 | — | CLI stub + config loads |
| ☐ 1 | 2 | Groww reviews cached locally |
| ☐ 2a | 2 | Embeddings + ranked clusters |
| ☐ 2b | 2 | Groq themes + validated quotes |
| ☐ 3 | 2 | `PulseReport` + `dry-run` works |
| ☐ 4 | 1 | Ledger + orchestrator + CLI |
| ☐ 5 | 3 | Docs append + `section_link` via Railway MCP |
| ☐ 6 | 3 | Gmail draft/send via Railway MCP |
| ☐ 7 | All | Full run → Doc + email |
| ☐ 8 | All | Staging hardened, runbook ready |
| ☐ 9 | 1 | Weekly automation live |

---

## Risk Register

| Risk | Impact | Mitigation | Phase |
|------|--------|------------|-------|
| Google Play scraping blocked or unstable | No reviews | Retry/backoff; evaluate alternative scraper libs; cache aggressively | 1 |
| HDBSCAN yields poor clusters on small samples | Weak themes | Fallback ranking; widen review window; tune `min_cluster_size` (15–25) | 2a |
| LLM hallucinates quotes | Trust loss | Strict substring validation; fail run if too few valid quotes | 2b, 8 |
| Groq daily token cap (100K TPD) hit | Analysis fails mid-run | Cap run at ~15K tokens; 5 calls/run; degrade themes; track quota in summarizer | 2b, 8 |
| Groq TPM burst (12K/min) exceeded | 429 rate limit | Sequential cluster calls; rolling minute token counter; backoff on 429 | 2b |
| OAuth token expiry on Railway MCP | Delivery fails | Refresh flow on Railway deployment; document re-auth in runbook | 5, 6, 8 |
| Hosted MCP down / Railway outage | No delivery | Health preflight; `failed` ledger; retry; monitor `/health` | 5, 8 |
| Duplicate emails to stakeholders | Stakeholder annoyance | Ledger + MCP idempotency; staging draft-only default | 4, 6, 7, 8 |
| High embedding/LLM cost | Budget overrun | Local embeddings (2a); Groq free tier with token/RPM guards (2b) | 2a, 2b, 8 |

---

## Testing Strategy (Across Phases)

| Level | When | Focus |
|-------|------|-------|
| **Unit** | Phases 1–4 | PII scrub, dedup, quote validation, ledger logic |
| **Integration** | Phases 2a/2b, 7 | Load normalized cache → cluster → Groq summarize → render on fixture data |
| **MCP manual — Docs** | Phase 5 | Railway append, idempotency, health check |
| **MCP manual — Mail** | Phase 6 | Railway draft/send, idempotency |
| **E2E dry-run** | Phase 3+ | Full Layer 2 without external delivery |
| **E2E staging** | Phase 7–8 | Test Doc + draft email |
| **E2E production** | Phase 9 | Prod Doc + send (once) |

---

## Related Documents

- [problemStatement.md](./problemStatement.md) — product goals, sample output, delivery expectations
- [architecture.md](./architecture.md) — logical layers, components, idempotency, data flow
- `config/groww.yaml` — per-environment runtime config (Phase 0)
- `config/mcp.json` — MCP server launch config (Phase 0)
