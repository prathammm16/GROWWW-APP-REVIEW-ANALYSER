# Weekly Product Review Pulse — Problem Statement

We are building an automated weekly **pulse** that turns public **Google Play** reviews for the **Groww** platform into a one-page insight report and delivers it to stakeholders through Google Workspace, using **MCP (Model Context Protocol)** so that writes to Google Docs and Gmail go through dedicated MCP servers—not ad hoc API calls inside the agent.

**Current scope:** Groww platform only.

**Review source:** Google Play Store only (no Apple App Store in this phase).

**MCP servers:** Google Docs and Gmail MCP servers are **built and provided in this project** so the agent can consume them directly.

---

## Objective

Give product, support, and leadership teams a repeatable, weekly snapshot of what Groww customers are saying in Google Play reviews: themes, representative quotes, and actionable ideas—without manual copy-paste or one-off spreadsheets.

---

## What the System Does

1. **Ingest** public Google Play reviews from the last 8–12 weeks (configurable window) for the Groww app (scraper-based).
2. **Cluster and rank** feedback using embeddings and density-based clustering (e.g. UMAP + HDBSCAN), then use an LLM to name themes, pull verbatim quotes, and propose action ideas—with validation so quotes must appear in real review text.
3. **Render** a concise one-page narrative: top themes, quotes, action ideas, and a short “who this helps” section.
4. **Deliver** outputs only through Google Workspace MCP servers (provided in this repo):
   - **Google Docs MCP** — append each week’s report as a new dated section to a single running document (*Weekly Review Pulse — Groww*). The Doc is the system of record and preserves history.
   - **Gmail MCP** — send a short stakeholder email that includes a deep link to the new section in that Doc (heading link), not a duplicate full report in email alone.

### Modular Architecture

| Concern | Where it lives |
|--------|----------------|
| Data retrieval | Google Play ingestion module |
| Reasoning | Clustering + LLM summarization (themes, quotes, actions) |
| Output generation | Report + email rendering (structured for Docs and HTML/text for Gmail) |
| Human-visible delivery | MCP tools only → Google Docs MCP + Gmail MCP (in this project) |

The agent is an **MCP host/client**; it does not embed Google credentials or call the Docs/Gmail REST APIs directly for delivery. OAuth and Google API access live in the MCP servers shipped with this project.

---

## Key Requirements

| Requirement | Description |
|-------------|-------------|
| **MCP-based delivery** | Append to the shared Google Doc and send Gmail only via the project’s MCP servers’ tools (e.g. document batch update, draft/create/send flows as defined in architecture). |
| **Weekly cadence** | Designed to run once per week for Groww (e.g. scheduled job Monday morning IST), with a CLI for backfill of any ISO week. |
| **Idempotent runs** | Re-running the same ISO week must not create duplicate Doc sections or duplicate sends. Enforced with a stable section anchor in the Doc and a run-scoped idempotency check on email (see architecture). |
| **Auditable** | Each run records delivery identifiers (e.g. doc heading / message ids) and enough metadata to answer “what was sent when, for which week?” |
| **Safety and quality** | PII scrubbing on review text before LLM and before publishing; reviews treated as data, not instructions; cost/token limits per run. |

---

## Non-Goals (Explicit)

- Apple App Store review ingestion in this phase.
- Multi-product support beyond Groww (e.g. INDMoney, PowerUp Money, Wealth Monitor, Kuvera) until explicitly expanded.
- A generic Google Workspace product beyond what the pulse needs (Docs append + Gmail send/draft).
- Real-time streaming analytics or a BI dashboard (the running Google Doc is the living artifact).
- Social sources (Twitter, Reddit, etc.) in the initial scope.
- Storing Google OAuth secrets in the agent codebase—they belong in the MCP servers’ configuration within this project.

---

## Who This Helps

| Audience | Value |
|----------|-------|
| **Product** | Prioritize Groww roadmap from recurring themes |
| **Support** | Spot repeating complaints and quality issues |
| **Leadership** | Fast health snapshot tied to customer voice |

---

## Sample Output (Illustrative)

### Groww — Weekly Review Pulse

**Period:** Last 8–12 weeks (rolling window)  
**Source:** Google Play Store

#### Top themes

- **App performance & bugs** — Lag, crashes during trading hours; login/session timeouts.
- **Customer support friction** — Slow responses; unresolved tickets.
- **UX & feature gaps** — Confusing navigation for portfolio insights; missing advanced analytics.

#### Real user quotes

- “The app freezes exactly when the market opens, very frustrating.”
- “Support takes days to reply and doesn’t solve the issue.”
- “Good for beginners but lacks detailed analysis tools.”

#### Action ideas

- **Stabilize peak-time performance** — Scale infra during market hours; improve crash visibility.
- **Improve support SLA visibility** — Expected response time in-app; ticket status tracking.
- **Enhance power-user features** — Advanced portfolio analytics; clearer investments navigation.

---

## What This Solves

Same intent as today: roadmap alignment for product, issue clustering for support, and a leadership-friendly snapshot—now **automated**, **archived in Google Docs**, and **announced by email** with a link back to the canonical section—all scoped to **Groww Google Play reviews** and wired through **MCP servers maintained in this project**.

---

## Delivery Expectations (Stakeholder-Facing)

- Each run adds one clearly labeled section to Groww’s pulse Google Doc (dated / week-labeled).
- The email is a brief teaser (e.g. top themes as bullets) plus a “Read full report” link to that section.
- Development/staging may default to draft-only email until explicit confirmation to send, per implementation plan.
