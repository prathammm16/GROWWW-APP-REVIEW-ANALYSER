# Growww App Review Analyser

Automated weekly **pulse** that turns Groww Google Play reviews into a one-page insight report, delivered via Google Docs and Gmail MCP servers.

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux

pip install -e ".[dev]"
cp .env.example .env            # set GROQ_API_KEY for LLM summarization (Phase 2b)

pulse --help
pulse fetch --iso-week 2026-W24 -v
pulse analyze --cluster-only --iso-week 2026-W24 -v   # local BGE embeddings + clustering
pulse analyze --iso-week 2026-W24 -v                # Phase 2 + report (Groq LLM)
pulse dry-run --iso-week 2026-W24 --render-only     # Phase 3 render from cached analysis
pulse dry-run --iso-week 2026-W24                   # Phase 2 + 3, no MCP delivery
pulse mcp-health                                   # Phase 5 — Railway MCP health check
pulse deliver-doc --iso-week 2026-W25              # Phase 5 — append report to Google Doc
pulse deliver-mail --iso-week 2026-W25              # Phase 6 — Gmail draft with Doc link
```

## Dashboard UI

A dark-themed internal dashboard (matching the Groww Pulse mockup) lives in `ui/`:

```bash
cd ui && npm install && npm run dev
```

Open [http://localhost:5173](http://localhost:5173)

## Documentation

- [problemStatement.md](docs/problemStatement.md)
- [architecture.md](docs/architecture.md)
- [implementation-plan.md](docs/implementation-plan.md)
- [edge-cases.md](docs/edge-cases.md)

## Project layout

- `src/pulse/` — Python agent (ingestion, analysis, orchestration)
- `src/pulse/delivery/` — Railway MCP clients: `docs.py` (Phase 5), `mail.py` (Phase 6), `mcp_client.py` (Phase 7)
- `mcp-servers/` — optional local stubs; production delivery uses [Railway MCP](https://web-production-42048.up.railway.app/health)
- `config/` — `groww.yaml` and hosted MCP URL (`mcp.json`)
- `data/raw/` — review caches
- `data/embeddings/{iso_week}/` — BGE vectors
- `data/clusters/{iso_week}/` — cluster snapshot
- `data/analysis/{iso_week}/` — themes + metadata
- `data/reports/{iso_week}/` — `report.json` + `report.md`


## Scope, safety, and contribution notes

A weekly review-analysis workflow for Groww Google Play reviews, with local embedding/clustering, optional LLM summarization, report rendering, and Google Docs/Gmail delivery.

- Keep credentials and populated environment files out of version control.
- Verify third-party API, dataset, and asset terms independently.
- Review [SECURITY.md](SECURITY.md) before reporting a vulnerability.
- Read [CONTRIBUTING.md](CONTRIBUTING.md) before proposing changes.

## Licence

Original repository code and documentation are licensed under the [MIT Licence](LICENSE). This does not relicense third-party dependencies, services, datasets, or assets.
