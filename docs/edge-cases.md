# Weekly Product Review Pulse — Edge Cases

Corner cases, failure modes, and boundary conditions for the **Groww Google Play Review Pulse**. Each entry describes the scenario, expected system behavior, and severity.

**Related docs:** [problemStatement.md](./problemStatement.md) · [architecture.md](./architecture.md) · [implementation-plan.md](./implementation-plan.md)

**Severity legend**

| Level | Meaning |
|-------|---------|
| **Critical** | Run must fail or block delivery; risk of wrong data, duplicates, or credential exposure |
| **High** | Degraded output or partial delivery; requires explicit handling |
| **Medium** | Handled gracefully with fallback or warning |
| **Low** | Cosmetic or rare; log and continue |

---

## 1. Google Play Ingestion

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 1.1 | **Play Store returns HTTP 403/429** (rate limit or bot block) | Retry with exponential backoff; fail with `failed` ledger after max retries; log status code | High |
| 1.2 | **Play HTML/DOM structure changes** — scraper selectors break | Fetch returns empty or malformed; fail loudly with parse error; do not proceed with zero reviews | Critical |
| 1.3 | **Zero reviews returned** for Groww app | Fail run with clear error; do not publish empty report | Critical |
| 1.4 | **Very few reviews** (&lt; 20 in window) | Complete with warning in report (“low sample size”); note in ledger; themes may be weak | Medium |
| 1.5 | **Pagination ends early** — incomplete fetch mid-run | Detect page count mismatch; retry fetch; compare `review_count` to prior runs if available | High |
| 1.6 | **Duplicate `review_id`** across pages | Deduplicate; keep first or latest by `published_at` (document choice in config) | Medium |
| 1.7 | **Missing or unstable `review_id`** from Play | Derive stable hash from `(author, published_at, text)`; log when synthetic ID used | Medium |
| 1.8 | **Empty or whitespace-only review text** | Drop before analysis; do not count toward `review_count` | Low |
| 1.9 | **Rating-only reviews** (no text body) | Exclude from clustering/LLM; optionally include in rating aggregates only | Medium |
| 1.10 | **Review text in non-Latin script** (Hindi, Hinglish, emoji-heavy) | Include unless language filter enabled; embedding model must handle multilingual text | Medium |
| 1.11 | **Extremely long review** (thousands of characters) | Truncate for embedding input per max token length; keep full text for quote validation source | Medium |
| 1.12 | **Future-dated `published_at`** (clock skew or bad parse) | Clamp to `fetched_at` or drop; log anomaly | Low |
| 1.13 | **Reviews outside rolling window** (8–12 weeks) | Filter out in preprocessing; window boundary inclusive/exclusive must be consistent | Medium |
| 1.14 | **Network timeout mid-pagination** | Retry from last successful page or full refetch; use cached raw data if partial write exists | High |
| 1.15 | **Wrong app ID configured** (`com.nextbillion.groww` typo) | Fetch succeeds for wrong app; validate app name/metadata in config smoke test | Critical |
| 1.16 | **Groww app unlisted or removed from Play** | Fetch fails or returns empty; fail run; alert operator | Critical |
| 1.17 | **Same review edited by user on Play** | New fetch may change text; `review_id` stable → overwrite in cache; prior week reports not retroactively changed | Low |
| 1.18 | **Scraper runs from CI IP range** blocked more aggressively | Use residential-like user-agent; consider fetch from allowed environment; cache last-good raw file | High |

---

## 2. Preprocessing & PII

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 2.1 | **Email address in review text** | Redact to `[REDACTED]` before LLM and publish | Critical |
| 2.2 | **Phone number in multiple formats** (+91, spaces, dashes) | PII regex covers common Indian formats; false negatives logged in dev | High |
| 2.3 | **PAN / account / UPI ID patterns** | Redact; financial identifiers are high-sensitivity for fintech | Critical |
| 2.4 | **PII in review title** (not just body) | Scrub title field same as body | High |
| 2.5 | **Author display name contains PII** | Do not publish author names in report; anonymize or omit in output | High |
| 2.6 | **Over-redaction** — legitimate word matches phone pattern | Prefer false positive (redact) over leak; tune regex in staging | Medium |
| 2.7 | **Unicode normalization** (NFC vs NFD) | Normalize before dedup and quote validation | Medium |
| 2.8 | **Duplicate reviews after normalization** (punctuation-only diff) | Collapse duplicates; log collapsed count | Low |
| 2.9 | **Prompt injection in review** (“Ignore previous instructions…”) | Delimiter wrapping; system prompt treats reviews as data; never execute review text as instructions | Critical |
| 2.10 | **Null bytes or control characters** in text | Strip; prevent JSON/Doc corruption | Medium |
| 2.11 | **All reviews filtered out** after preprocessing | Fail run — nothing to analyze | Critical |

---

## 3. Embeddings & Clustering

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 3.1 | **Review count exceeds `max_reviews` cap** (e.g. 5,000) | Random or stratified sample by rating; note sampling in report metadata | Medium |
| 3.2 | **Embedding API rate limit / 5xx** | Retry with backoff; fail if exhausted; do not partial-embed | High |
| 3.3 | **Embedding API returns wrong dimensions** | Validate vector length; fail fast | High |
| 3.4 | **UMAP fails** (too few points, &lt; ~10 reviews) | Skip UMAP; cluster in raw embedding space or fall back to rating buckets | Medium |
| 3.5 | **HDBSCAN returns only noise** (all labels -1) | Fallback: rating-sorted keyword buckets or k-means with small K; warn in report | High |
| 3.6 | **Single giant cluster** (80%+ of reviews) | Still summarize; optionally sub-cluster or cap theme dominance in narrative | Medium |
| 3.7 | **Many tiny clusters** (1–2 reviews each) | Exclude below `min_cluster_size`; rank remaining | Medium |
| 3.8 | **Tied cluster rank scores** | Deterministic tie-break: larger cluster → lower avg rating (complaints first) → newer | Low |
| 3.9 | **Cached embeddings from prior `iso_week`** reused by mistake | Cache key must include `iso_week` + review content hash | High |
| 3.10 | **Identical review text** posted by many users (spam campaigns) | Dedup before embed or down-weight duplicates in cluster size | Medium |
| 3.11 | **Non-deterministic UMAP/HDBSCAN** across runs | Set random seeds; document that `--force` re-run may shuffle minor cluster borders | Low |
| 3.12 | **OOM on large embedding matrix** | Batch embed; reduce sample size; fail with clear memory error | High |

---

## 4. LLM Summarization

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 4.1 | **LLM hallucinates quote** not in source reviews | Quote validation rejects; drop quote; fail theme if below minimum valid quotes | Critical |
| 4.2 | **LLM paraphrases quote** (close but not substring) | Fail validation; do not publish paraphrase as “verbatim” | Critical |
| 4.3 | **LLM returns invalid JSON / schema** | Retry once with stricter prompt; fail cluster if still invalid | High |
| 4.4 | **LLM timeout** | Retry once; reduce `top_themes`; fail run if critical path blocked | High |
| 4.5 | **Token budget exceeded mid-run** | Stop after current cluster; publish fewer themes; note truncation in metadata | Medium |
| 4.6 | **Empty or generic theme title** (“General feedback”) | Re-prompt once; reject and skip theme if still generic | Medium |
| 4.7 | **LLM proposes harmful or off-brand action ideas** | Human-facing report only; optional blocklist for disallowed recommendations | Medium |
| 4.8 | **Cluster has only negative reviews** | Summarize honestly; ranking already weights low ratings | Low |
| 4.9 | **Cluster mixes unrelated topics** (HDBSCAN bleed) | LLM may split in narrative; acceptable; note in theme summary | Low |
| 4.10 | **API key missing or invalid** | Fail before any MCP delivery; `failed` ledger | Critical |
| 4.11 | **Model deprecation / renamed model** in config | Fail at startup or first call with config error | High |
| 4.12 | **Reviews contain code or markup** | Pass through scrubbing; LLM should not execute; escape in Doc render | Medium |

---

## 5. Quote Validation

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 5.1 | **Quote matches after Unicode normalize** but not raw | Validation uses same normalize pipeline as preprocessing | High |
| 5.2 | **Quote uses curly quotes** vs straight quotes in source | Normalize quotation characters before substring check | Medium |
| 5.3 | **Quote spans ellipsis** (`...`) not in source | Reject unless contiguous substring exists | High |
| 5.4 | **Quote shorter than `min_quote_length`** | Reject; request alternate from cluster or skip | Medium |
| 5.5 | **All quotes for a theme fail validation** | Drop theme; fail run if remaining themes &lt; minimum (e.g. 3) | High |
| 5.6 | **Quote from wrong cluster** still in source set | Accept if substring of any review in **that** cluster only | High |
| 5.7 | **PII in selected quote** slipped through scrub | Should not happen if scrub before LLM; re-scrub quotes before publish | Critical |
| 5.8 | **LLM selects review with only `[REDACTED]`** | Reject quote; pick another candidate | Medium |

---

## 6. Report & Email Rendering

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 6.1 | **ISO week spans year boundary** (e.g. 2025-W52) | Heading and idempotency key still valid; date range computed correctly | Medium |
| 6.2 | **ISO week 53** (leap years) | Parser handles `%G-W%V`; test heading format | Low |
| 6.3 | **Section heading manually edited in Doc** | Idempotency by `idempotency_key` store, not heading text alone; `docs_get_section_link` may break | High |
| 6.4 | **Special characters in theme titles** (`&`, `<`, emoji) | Escape for HTML email; Docs API handles UTF-8 | Medium |
| 6.5 | **Very long theme list** exceeds one-page goal | Cap at `top_themes`; email shows top 3–5 bullets only | Low |
| 6.6 | **Zero themes to render** | Fail before delivery; do not append empty Doc section | Critical |
| 6.7 | **Email HTML without plain-text alternative** | Always set `text_body` for accessibility | Medium |
| 6.8 | **Doc link placeholder not replaced** before Gmail send | Orchestrator must not call Gmail until `section_link` is known | Critical |
| 6.9 | **Report metadata `review_count` mismatch** with actual analyzed set | Use same count from pipeline stage; single source of truth | Low |
| 6.10 | **“Who this helps” section empty** | Always render three audience lines (Product, Support, Leadership) | Low |

---

## 7. Control Layer — Orchestrator, CLI & Ledger

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 7.1 | **Re-run same `iso_week` with `completed` ledger** | Short-circuit; print prior delivery IDs; no MCP side effects | High |
| 7.2 | **`--force` on completed week** | Bypass ledger short-circuit; MCP idempotency still prevents duplicate Doc/email | High |
| 7.3 | **`--force` + `--replace`** (destructive) | Dev only; may overwrite Doc section; never in production scheduler | Critical |
| 7.4 | **Run crashes after Doc append, before ledger write** | Next run: MCP returns existing section; ledger backfill from MCP metadata | High |
| 7.5 | **Run crashes with ledger `pending` stuck** | Next run: detect stale `pending` (&gt; N hours); resume or fail with operator message | High |
| 7.6 | **Invalid `iso_week` format** (`2026-24`, `W24`) | CLI validation error; exit non-zero | Medium |
| 7.7 | **`iso_week` in the future** | Reject or warn; no scheduled future weeks | Medium |
| 7.8 | **`pulse backfill` range overlaps completed weeks** | Skip completed; process only missing; stop on first hard failure (configurable) | Medium |
| 7.9 | **Concurrent two `pulse run` same week** (double scheduler) | File lock or ledger `pending` claim; second exits or waits | Critical |
| 7.10 | **`dry-run` accidentally triggers MCP** | Must never spawn MCP client; integration test required | Critical |
| 7.11 | **`draft-email-only` but `email_mode: send` in config** | CLI mode wins; staging config should default to draft | High |
| 7.12 | **Ledger file corrupted / invalid JSON** | Fail with parse error; operator restores from backup or deletes to re-run | High |
| 7.13 | **Missing `data/` directory permissions** | Create dirs or fail with clear OS error | Medium |
| 7.14 | **Product flag not `groww`** | Reject; only Groww in scope | Low |

---

## 8. Google Docs MCP

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 8.1 | **Pulse Doc does not exist** | `docs_get_or_create_pulse_doc` creates it; return `document_id` | Medium |
| 8.2 | **Multiple Docs match title** “Weekly Review Pulse — Groww” | Config should pin `document_id`; title search is fallback only | High |
| 8.3 | **OAuth refresh token revoked** | MCP returns auth error; run `failed`; no partial append | Critical |
| 8.4 | **Insufficient Drive/Docs scope** | batchUpdate fails; log scope error; fail run | Critical |
| 8.5 | **Doc shared read-only to service account** | Append fails; fail before Gmail | Critical |
| 8.6 | **batchUpdate partial failure** | MCP must not record idempotency key; return error for retry | High |
| 8.7 | **Idempotent re-append same `idempotency_key`** | Return existing `section_link`; no duplicate heading block | Critical |
| 8.8 | **Heading ID changes after manual Doc edit** | Deep link fragment may break; prefer stored link from first append | High |
| 8.9 | **Doc exceeds Google size limits** (very long history) | Rare; append still works; monitor doc length yearly | Low |
| 8.10 | **Non-UTF-8 or unsupported characters in doc_blocks** | Normalize to UTF-8; replace unmappable chars | Medium |
| 8.11 | **MCP server process crash mid-append** | Agent sees disconnect; ledger stays `pending` or `failed`; safe retry | High |
| 8.12 | **Wrong Doc ID in production config** | Append to wrong doc; mitigate with env-specific config review | Critical |

---

## 9. Gmail MCP

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 9.1 | **Invalid recipient address** | SMTP/API error; `partial` if Doc ok; log which address failed | High |
| 9.2 | **Empty recipients list** | Fail before send; do not create empty draft | High |
| 9.3 | **Duplicate idempotent send same week** | Return existing `message_id`; no second email | Critical |
| 9.4 | **Draft created but never sent** (staging) | Ledger records `mode: draft`; `pulse status` shows `draft_id` | Low |
| 9.5 | **HTML email broken** (unclosed tags) | Validate basic HTML structure in renderer; fallback to plain text | Medium |
| 9.6 | **Doc link 404** (permissions) | Stakeholders can’t open link; Doc must be shared with recipients or domain | High |
| 9.7 | **Gmail daily send quota exceeded** | Fail with quota error; retry next day; ledger `partial` | High |
| 9.8 | **OAuth scope insufficient for send** | Fail at send; draft may still work with compose scope | High |
| 9.9 | **Email subject line encoding** (em dash, IST) | MIME encode UTF-8 subject correctly | Low |
| 9.10 | **BCC vs TO for multiple stakeholders** | Document choice; all recipients in ledger metadata | Low |
| 9.11 | **Send succeeds but `message_id` not returned** | Ledger incomplete; MCP must always return id for audit | High |

---

## 10. MCP Client & Process Wiring

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 10.1 | **MCP server fails to start** (missing `node`, bad path) | Fail fast at agent startup with launch error | Critical |
| 10.2 | **Tool schema mismatch** (agent expects tool MCP doesn’t expose) | Version lock agent + MCP; integration test on CI | High |
| 10.3 | **stdio deadlock** (large payload) | Chunk or limit `doc_blocks` size; timeout on MCP calls | Medium |
| 10.4 | **Docs MCP up, Gmail MCP down** | Doc append succeeds; Gmail fails → `partial` ledger | High |
| 10.5 | **Agent imports Google SDK by mistake** | Lint/rule: no `googleapiclient` in `src/pulse/` | Critical |
| 10.6 | **MCP response missing required field** (`section_link`) | Treat as failure; do not send email | Critical |
| 10.7 | **Slow MCP call exceeds orchestrator timeout** | Configurable timeout; retry once; then `partial`/`failed` | High |

---

## 11. Idempotency & Consistency

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 11.1 | **Ledger says `completed` but Doc section deleted manually** | Re-run with `--force` may no-op at MCP if key exists in MCP store but content gone; operator uses `--replace` in dev | High |
| 11.2 | **MCP idempotency store out of sync with ledger** | Prefer MCP as source of truth for delivery; reconcile ledger on successful MCP response | High |
| 11.3 | **Backfill week order** W20→W24 with W22 failure | Stop or continue based on config; do not skip ledger entry for W22 | Medium |
| 11.4 | **Content changed but same `iso_week` re-analyzed** | Without `--replace`, same Doc section; analysis artifacts update on disk only | Medium |
| 11.5 | **Idempotency key collision** if multi-product added later | Key format `groww:{iso_week}`; extend to `{product}:{iso_week}` when needed | Low |

---

## 12. Scheduling & Time

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 12.1 | **Scheduler runs in UTC not IST** | Convert Monday 09:00 IST explicitly in cron/Actions | High |
| 12.2 | **DST not applicable (IST)** but server timezone wrong | Pin `TZ=Asia/Kolkata` in scheduler env | Medium |
| 12.3 | **“Previous ISO week” on Monday morning** ambiguous | Document rule: e.g. report for week ending previous Sunday | Medium |
| 12.4 | **Missed week** (scheduler down) | Next run does not auto-backfill; operator runs `pulse backfill` | High |
| 12.5 | **Leap second / clock skew** on `generated_at` | Use server UTC; display IST in report label only | Low |
| 12.6 | **Run spans midnight** during long analysis | `iso_week` fixed at start; `completed_at` may be next calendar day | Low |
| 12.7 | **Holiday Monday** — job still runs | No special case unless configured skip | Low |

---

## 13. Configuration & Environment

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 13.1 | **Missing `groww.yaml`** | Fail at startup with path hint | High |
| 13.2 | **Invalid YAML type** (`top_themes: "five"`) | Pydantic/config validation error | Medium |
| 13.3 | **Prod config points to staging Doc** | Pre-flight check env label; separate config files per env | Critical |
| 13.4 | **`email_mode: send` in dev .env** | Default to `draft` in non-prod; require explicit prod flag | Critical |
| 13.5 | **`PULSE_DATA_DIR` on read-only filesystem** | Fail when writing raw/ledger | High |
| 13.6 | **Secrets committed to git** | `.gitignore` + pre-commit; never in agent repo | Critical |
| 13.7 | **`review_window_weeks` &lt; 8 or &gt; 12** | Warn or clamp per problem statement bounds | Low |

---

## 14. Security & Abuse

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 14.1 | **Coordinated spam reviews** skewing themes | Large duplicate detection; cap per-author reviews in sample | Medium |
| 14.2 | **Review bombing** (thousands of 1★ same day) | Recency weighting; don’t let single day dominate without note | Medium |
| 14.3 | **XSS via review text in HTML email** | Escape HTML entities in email renderer | Critical |
| 14.4 | **Doc link phishing** if Doc compromised | Use official Google Docs domain only from API response | High |
| 14.5 | **Leaked MCP server `.env`** | Rotate OAuth; revoke tokens; audit Doc/Gmail access logs | Critical |
| 14.6 | **Untrusted scheduler invokes arbitrary CLI** | Lock down runner; only `pulse run` with fixed args | High |

---

## 15. Observability & Audit

| # | Edge case | Expected behavior | Severity |
|---|-----------|-------------------|----------|
| 15.1 | **Artifact missing post-run** (no `clusters.json`) | Ledger should not mark `completed`; or note incomplete audit trail | High |
| 15.2 | **Logs contain raw PII** | Structured logs use review_id only; no full review text in prod logs | Critical |
| 15.3 | **Cannot answer “what was sent when?”** | Ledger must have `message_id`, `section_link`, `iso_week` | High |
| 15.4 | **Disk full during raw write** | Fail with OS error; `pending`/`failed` ledger | High |
| 15.5 | **Old `data/raw` unbounded growth** | Retention policy (e.g. keep 52 weeks); document in ops | Low |

---

## 16. End-to-End Scenarios (Composite)

These combine multiple edge cases across layers.

### 16.1 Doc succeeds → Gmail fails → retry

| Step | State |
|------|--------|
| First run | Doc appended; Gmail API error |
| Ledger | `partial` with `section_link`, no `message_id` |
| Retry same week | Skip Doc (idempotent); send email only |
| Ledger after retry | `completed` |

### 16.2 Analysis succeeds → Docs MCP down

| Step | State |
|------|--------|
| Pipeline | Full `PulseReport` on disk |
| Delivery | Docs MCP unreachable |
| Ledger | `failed`; no email attempted |
| Retry | Reuse cached `report.json` if configured to skip re-analysis |

### 16.3 Play fetch fails after retries

| Step | State |
|------|--------|
| Ingestion | No raw file or partial |
| Pipeline | Stops before LLM |
| Ledger | `failed` with reason `ingestion_error` |
| Stakeholders | No email, no Doc change |

### 16.4 Low data week (market holiday, few new reviews)

| Step | State |
|------|--------|
| Ingestion | 15 reviews in window |
| Analysis | Weak clusters; fallback buckets |
| Report | Published with “low sample size” warning |
| Delivery | Normal Doc + email |

### 16.5 Double scheduler fire

| Step | State |
|------|--------|
| Process A | Claims ledger `pending` |
| Process B | Exits: “run in progress” or waits |
| Outcome | Single Doc section, single email |

---

## 17. Test Coverage Mapping

| Area | Minimum tests |
|------|----------------|
| Ingestion | Empty fetch, dedup, window filter, retry on 429 |
| PII | Email, phone, PAN patterns; injection string in fixture |
| Clustering | &lt;10 reviews, all-noise HDBSCAN, max_reviews sampling |
| LLM / quotes | Hallucinated quote rejected; substring pass after normalize |
| Rendering | ISO week boundaries; HTML escape in email |
| Ledger | Duplicate run skip, `pending` stale, `partial` retry |
| MCP (mock) | Idempotent append/send, missing `section_link` |
| CLI | Invalid `iso_week`, `dry-run` no MCP |

---

## 18. Related Documents

- [architecture.md §12 Failure Modes](./architecture.md#12-failure-modes-and-recovery) — canonical failure behavior table
- [implementation-plan.md § Risk Register](./implementation-plan.md#risk-register) — build-phase risks
- [problemStatement.md § Key Requirements](./problemStatement.md#key-requirements) — idempotency, audit, safety
