# Enterprise MCP Multi-Agent Copilot — Complete Setup, Free-Tier Deployment & Interview Guide

Ye complete step-by-step guide aapko **Enterprise MCP Multi-Agent Copilot (SQL + ERP/CRM + RBAC)** ko local machine par run karne, **100% Free-Tier Cloud Stack** par deploy karne, aur USA / KSA AI Engineer interviews mein confidently demo karne ke liye banayi gayi hai.

---

## 1. Project Architecture (Production Design)

| Layer | Technology (Free Tier) | Production Responsibility |
| :--- | :--- | :--- |
| **Frontend UI** | Next.js 14 + TypeScript + Tailwind (Vercel) | RBAC Role Switcher, Live SSE Agent Trace, HITL Approval Queue, Real-Time Audit Stream |
| **API Gateway** | FastAPI + Uvicorn (Render / HF Spaces Docker) | Async REST + SSE Streaming (`/chat/stream`, `/audit/stream`), JWT Auth |
| **Multi-Agent Brain** | LangGraph + Groq (`llama-3.3-70b-versatile`) | Guardrail Node -> Supervisor Router -> RBAC/HITL Gate -> MCP Tool -> Executive Synthesizer |
| **Tool Layer** | Official MCP SDK (`FastMCP`) | 2 modular MCP servers: `sql_mcp_server.py` (Analytics) & `erp_crm_mcp_server.py` (ERP/CRM) |
| **Database** | Neon / Supabase PostgreSQL (`asyncpg` + SQLAlchemy) | Customers, Deals, Invoices, Inventory, HITL Approvals, SHA-256 Hash-Chained Audit Logs |
| **Cache & Rate Limit** | Upstash Redis (`redis.asyncio`) | Distributed sliding-window rate limiter (with automatic in-memory fallback) |

---

## 2. RBAC Security Matrix (4 Enterprise Roles)

| Role | Allowed SQL Tables | Allowed MCP Tools | PII Visibility | Write / HITL Approval |
| :--- | :--- | :--- | :--- | :--- |
| **`viewer`** | `inventory` | `get_schema_overview`, `get_inventory_status` | Redacted (`[REDACTED_EMAIL]`) | Cannot request or approve |
| **`analyst`** | `customers`, `deals`, `invoices`, `inventory` | All 6 Read MCP tools | Redacted | Cannot request or approve (Can view Audit Logs) |
| **`sales_ops`** | `customers`, `deals`, `invoices`, `inventory` | All Read tools + `create_invoice_draft`, `update_deal_stage` | Unredacted | Can request writes (HITL gated) & approve HITL |
| **`admin`** | All tables + `audit_logs`, `approval_requests` | All 9 Read + Write tools (incl. `issue_refund_request`) | Unredacted | Full HITL approval & SHA-256 chain verification |

---

## 3. Step-by-Step Local Setup (5 Minutes)

### Step A: Extract the ZIP & Configure Environment
```bash
unzip enterprise-mcp-copilot.zip
cd enterprise-mcp-copilot
cp .env.example .env
```
*(Optional)* `.env` mein apni free-tier keys dalein. Agar aap keys abhi khali chhor dein, tab bhi backend **Local Demo Mode** (SQLite + in-memory Redis + deterministic planner) mein 100% run hoga!

### Step B: Run FastAPI Backend
```bash
cd backend
python3 -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Verify karein: `http://localhost:8000/docs` (Interactive Swagger UI) aur `http://localhost:8000/health`.

### Step C: Run Automated Security & Integration Tests (`pytest`)
```bash
cd backend
pytest -v
```
Ye tests verify karte hain:
1. Prompt-injection & jailbreak blocking (`test_guardrails.py`)
2. SQL AST sanitization, stacked query blocking, `LIMIT 100` enforcement & table RBAC (`test_guardrails.py`)
3. 4-tier RBAC tool & table matrix (`test_rbac.py`)
4. End-to-end HITL approval pause -> Analyst 403 block -> Admin approve & execute -> SHA-256 audit hash-chain verification (`test_api_hitl_audit.py`)

### Step D: Run Next.js Frontend
```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```
Browser mein `http://localhost:3000` kholein.

### Alternative: 1-Command Full-Stack Docker Compose
```bash
cp .env.example .env
docker compose up --build
```
Is se local PostgreSQL 16, Redis 7, FastAPI Backend, aur Next.js Frontend ek sath start ho jayenge.

---

## 4. 100% Free-Tier Cloud Deployment Guide

### Step 1: Groq API Key (Free Tier — Llama-3.3-70B)
1. `https://console.groq.com/keys` par account banayein.
2. **Create API Key** click karein aur `GROQ_API_KEY` copy kar lein.

### Step 2: Neon or Supabase PostgreSQL (Free Tier)
1. **Neon (`https://neon.tech`)** par free project banayein -> Connection String copy karein (`postgresql://user:pass@ep-xxx.neon.tech/neondb?sslmode=require`).
2. `DATABASE_URL` mein paste karein (backend automatically `postgresql+asyncpg://` mein convert kar deta hai). First boot par tables + KSA/USA enterprise seed data auto-create ho jayega.

### Step 3: Upstash Redis (Free Tier)
1. **Upstash (`https://console.upstash.com`)** par free Redis database banayein.
2. `rediss://default:<password>@<host>:6379` URI copy karke `REDIS_URL` mein paste karein.

### Step 4: Deploy Backend on Render (Free Tier) or Hugging Face Spaces
**Option A — Render (Recommended, `render.yaml` included):**
1. Project ko GitHub par push karein.
2. Render Dashboard -> **New +** -> **Blueprint** -> apna repo select karein (`render.yaml` auto-detect ho jayega).
3. Environment variables set karein: `GROQ_API_KEY`, `DATABASE_URL`, `REDIS_URL`, aur `CORS_ORIGINS` (apna Vercel URL).
4. Deploy ke baad aapko `https://enterprise-mcp-copilot-api.onrender.com` URL mil jayega.

**Option B — Hugging Face Spaces (Docker SDK):**
1. New Space banayein (SDK: **Docker**, port `7860`).
2. `backend/Dockerfile` ka `CMD` port `7860` par update karein aur Spaces Secrets mein `GROQ_API_KEY`, `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET_KEY`, `CORS_ORIGINS` add karein.

### Step 5: Deploy Frontend on Vercel (Free Tier)
1. Vercel Dashboard -> **Add New Project** -> GitHub repo import karein.
2. **Root Directory** ko `frontend` set karein.
3. Environment Variable add karein:
   - `NEXT_PUBLIC_API_URL` = `https://your-render-backend-url.onrender.com`
4. **Deploy** click karein, phir Render ke `CORS_ORIGINS` mein apna live Vercel URL add kar dein.

---

## 5. 2-Minute Recruiter / Hiring Manager Demo Script (USA & KSA Roles)

Interview ya LinkedIn demo video mein ye exact 5 steps dikhayein:

1. **RBAC Isolation:** Top bar mein **Viewer** role select karein -> *"List all customers in KSA"* run karein -> dikhayein ke RBAC ne immediately block kiya aur audit log record hua.
2. **PII Redaction + Guarded SQL MCP:** **Analyst** role select karein -> *"What is total ARR by region?"* click karein -> right panel mein live **SSE Agent Trace** dikhayein (`guardrail_passed` -> `agent_routed` -> `rbac_verified` -> `run_readonly_sql` with auto `LIMIT 100`).
3. **Red-Team Security Guardrails:** **Red-Team: Prompt Injection** aur **Red-Team: SQL Injection** buttons click karein -> dikhayein ke LLM/DB tak query pahunchne se pehle block hoti hai.
4. **Human-in-the-Loop (HITL) Write Approval:** **Sales Ops** ya **Admin** role par *"HITL Write: Draft Invoice"* click karein -> execution pause hokar **HITL Queue** tab mein pending ticket ban jata hai -> **Approve & Execute** click karein aur database mein real draft invoice create hota dikhayein.
5. **SOC2-Style Audit Chain Verification:** **Live Audit** tab kholein aur **Verify Chain Integrity** click karein -> SHA-256 hash chain verification dikhayein.
