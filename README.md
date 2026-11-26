# OpsGate L1 Virtual Agent — Production Package

## Architecture & Files
- `src/opsgate/config.py` — Typed environment & provider settings
- `src/opsgate/schemas.py` — Pydantic v2 request, guardrail, RAG, and HITL ticket models
- `src/opsgate/guardrails.py` — Input validation, credential leak prevention, prompt injection & scope enforcement
- `src/opsgate/db_center.py` — SQLite data center (`kb_documents`, `support_teams`, `service_tickets`, `memory_entries`, `telemetry_events`)
- `src/opsgate/rag_engine.py` — Hybrid Self-RAG retrieval & confidence scoring
- `src/opsgate/mcp_tools.py` — Sandboxed MCP diagnostic, ITSM ticket/roster lookup & Outlook dispatch tools
- `src/opsgate/agent.py` — 4-path OpsGate L1 Virtual Agent orchestrator
- `src/user_app.py` — Light-theme User Portal (port 8501)
- `src/dev_app.py` — Light-theme Developer & Admin Portal (port 8502)
- `data/kb_seed.json` — Seed knowledge base runbooks
- `tests/test_agent.py` — Automated pytest suite covering all 4 paths and guardrails
- `run.sh` / `run.bat` — One-command bootstrap, test, and dual-portal launch scripts
