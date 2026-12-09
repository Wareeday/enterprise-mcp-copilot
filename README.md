# Enterprise MCP Multi-Agent Copilot (SQL + ERP/CRM + RBAC)

Production-grade **Agentic AI + Model Context Protocol (MCP)** enterprise copilot engineered for **zero-cost free-tier deployment** (Groq Llama-3.3-70B, Neon/Supabase PostgreSQL, Upstash Redis, Render/HF Spaces, Vercel).

## Architecture Overview

```text
Next.js 14 Console (Vercel)
   │  JWT Auth + RBAC Persona Switcher + SSE Streams
   ▼
FastAPI Gateway (Render / Docker) ──► Upstash Redis (Sliding-Window Rate Limiter)
   │
   ├─► Node 1: Guardrails Engine (Prompt-Injection + SQL AST Sanitizer + PII Redaction)
   ├─► Node 2: LangGraph Supervisor (Groq Llama-3.3-70B)
   ├─► Node 3: RBAC + HITL Write Gate (Approval Queue in PostgreSQL)
   ├─► Node 4: MCP Tool Servers (FastMCP SDK)
   │      ├── SQL Analytics MCP Server (Schema Introspection + Guarded Read-Only SQL)
   │      └── ERP/CRM MCP Server (Customers, Deals, Invoices, Inventory + HITL Writes)
   └─► Tamper-Evident SHA-256 Hash-Chained Audit Log ──► Live SSE Stream (/api/v1/audit/stream)
```

## Key Production Features
- **4-Tier RBAC Matrix (`viewer`, `analyst`, `sales_ops`, `admin`):** Enforces table-level SQL allowlists, MCP tool permissions, PII redaction, and HITL approval authority.
- **Human-in-the-Loop (HITL) Write Approvals:** Mutating tools (`create_invoice_draft`, `update_deal_stage`, `issue_refund_request`) pause execution, persist an approval ticket, and execute atomically only after an authorized `sales_ops` or `admin` approves.
- **SQL & Prompt-Injection Guardrails:** Blocks jailbreaks, system-prompt exfiltration, HITL bypass attempts, stacked SQL (`;`), SQL comments (`--`, `/* */`), and any non-SELECT DDL/DML statements via `sqlglot` AST + regex inspection, while auto-enforcing `LIMIT 100`.
- **Tamper-Evident SSE Audit Logs:** Every query, block, tool invocation, and HITL decision is SHA-256 hash-chained (`entry_hash = SHA256(prev_hash | payload)`) with a live `/api/v1/audit/verify-chain` endpoint and real-time SSE broadcast.

## Quick Start (Local — Zero External Keys Required)

### 1. Backend
```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
*Note: Without `GROQ_API_KEY` / `DATABASE_URL` / `REDIS_URL`, the backend automatically runs in Local Demo Mode with SQLite + in-memory rate limiting + deterministic planner so you can test every feature immediately.*

### 2. Frontend
```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```
Open `http://localhost:3000`.

### 3. Run Automated Security & Integration Tests
```bash
cd backend
pytest -v
```

### 4. Full-Stack Docker Compose (PostgreSQL + Redis + FastAPI + Next.js)
```bash
cp .env.example .env
docker compose up --build
```

## Standalone MCP Server Usage
Both MCP servers also run standalone over stdio for Claude Desktop, Cursor, or any MCP client:
```bash
cd backend
python -m app.mcp_servers.sql_mcp_server
python -m app.mcp_servers.erp_crm_mcp_server
```
# -enterprise-mcp-copilot
