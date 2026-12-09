"""
Groq Llama-3.3-70B LLM client for planning & synthesis, with a zero-key
deterministic fallback so the project runs cleanly in local demo & CI tests.
"""

import json
import re
from typing import Any, Dict, List

from app.core.config import get_settings
from app.core.rbac import Role, get_policy
from app.mcp_servers.registry import MCP_TOOL_DESCRIPTIONS

try:
    from langchain_groq import ChatGroq
    from langchain_core.messages import HumanMessage, SystemMessage

    HAS_GROQ = True
except ImportError:  # pragma: no cover
    HAS_GROQ = False


def _get_groq_llm():
    settings = get_settings()
    if settings.GROQ_API_KEY and HAS_GROQ:
        return ChatGroq(
            api_key=settings.GROQ_API_KEY,
            model=settings.GROQ_MODEL,
            temperature=0.0,
            max_tokens=1024,
        )
    return None


def _heuristic_plan(user_query: str) -> Dict[str, Any]:
    q = user_query.lower()

    # Write intents (HITL gated)
    if any(k in q for k in ("create invoice", "draft invoice", "new invoice", "bill ")):
        amount_match = re.search(r"\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)", user_query)
        amount = float(amount_match.group(1).replace(",", "")) if amount_match else 25000.0
        company = "Riyadh Cloud Logistics"
        for candidate in [
            "Riyadh Cloud",
            "Apex BioSystems",
            "Jeddah FinTech",
            "Austin Robotics",
            "NEOM Smart Energy",
        ]:
            if candidate.lower() in q:
                company = candidate
                break
        return {
            "agent": "write_action_agent",
            "tool": "create_invoice_draft",
            "arguments": {"company_name": company, "amount_usd": amount},
            "rationale": f"User requested creating a draft invoice for {company} (${amount:,.2f}).",
        }

    if any(k in q for k in ("update deal", "move deal", "change deal", "close deal")):
        stage = "closed_won"
        for s in ["discovery", "proposal", "negotiation", "closed_won", "closed_lost"]:
            if s.replace("_", " ") in q or s in q:
                stage = s
                break
        target = "Riyadh Cloud"
        for candidate in ["Riyadh Cloud", "Apex", "Jeddah", "Austin", "NEOM"]:
            if candidate.lower() in q:
                target = candidate
                break
        return {
            "agent": "write_action_agent",
            "tool": "update_deal_stage",
            "arguments": {"deal_title_or_company": target, "new_stage": stage},
            "rationale": f"User requested updating deal matching '{target}' to stage '{stage}'.",
        }

    if "refund" in q:
        inv_match = re.search(r"INV-\d{4}-\d{4}", user_query, re.IGNORECASE)
        inv_num = inv_match.group(0).upper() if inv_match else "INV-2026-1002"
        return {
            "agent": "write_action_agent",
            "tool": "issue_refund_request",
            "arguments": {"invoice_number": inv_num, "reason": "Requested via Enterprise Copilot"},
            "rationale": f"User requested refund workflow on invoice {inv_num}.",
        }

    # Direct SQL query or analytical aggregation
    if q.strip().startswith("select ") or "sql" in q or "total arr" in q or "revenue by region" in q:
        sql = user_query.strip() if q.strip().startswith("select ") else (
            "SELECT region, COUNT(*) AS accounts, SUM(arr_usd) AS total_arr_usd "
            "FROM customers GROUP BY region ORDER BY total_arr_usd DESC"
        )
        return {
            "agent": "sql_analyst",
            "tool": "run_readonly_sql",
            "arguments": {"sql_query": sql},
            "rationale": "Routed to SQL Analyst MCP server for guarded read-only analytics.",
        }

    if "schema" in q or "tables" in q:
        return {
            "agent": "sql_analyst",
            "tool": "get_schema_overview",
            "arguments": {},
            "rationale": "Inspecting authorized SQL schema for caller role.",
        }

    if "inventory" in q or "stock" in q or "sku" in q or "reorder" in q or "warehouse" in q:
        return {
            "agent": "erp_crm_agent",
            "tool": "get_inventory_status",
            "arguments": {"low_stock_only": "low" in q or "reorder" in q},
            "rationale": "Querying ERP inventory status via MCP.",
        }

    if "invoice" in q or "overdue" in q or "billing" in q:
        status_filter = "overdue" if "overdue" in q else ("paid" if "paid" in q else None)
        args = {"status": status_filter} if status_filter else {}
        return {
            "agent": "erp_crm_agent",
            "tool": "list_invoices",
            "arguments": args,
            "rationale": "Fetching ERP invoice records via MCP.",
        }

    for candidate in ["Riyadh Cloud", "Apex", "Jeddah", "Austin", "NEOM"]:
        if candidate.lower() in q:
            return {
                "agent": "erp_crm_agent",
                "tool": "get_customer_360",
                "arguments": {"company_name": candidate},
                "rationale": f"Fetching 360-degree CRM/ERP profile for {candidate}.",
            }

    region_filter = "KSA" if ("ksa" in q or "saudi" in q or "riyadh" in q) else (
        "USA" if ("usa" in q or "us " in q or "america" in q) else None
    )
    args = {"region": region_filter} if region_filter else {}
    return {
        "agent": "erp_crm_agent",
        "tool": "list_customers",
        "arguments": args,
        "rationale": "Listing enterprise CRM accounts via MCP.",
    }


async def plan_agent_action(user_query: str, role: Role) -> Dict[str, Any]:
    """Use Groq Llama-3.3-70B to choose the specialist agent, MCP tool, and JSON args."""
    llm = _get_groq_llm()
    if llm is None:
        return _heuristic_plan(user_query)

    policy = get_policy(role)
    tools_text = "\n".join(
        f"- {name}: {desc}" for name, desc in MCP_TOOL_DESCRIPTIONS.items()
    )
    system_prompt = (
        "You are the Enterprise MCP Multi-Agent Supervisor. "
        "Choose exactly ONE MCP tool to answer the user's request. "
        f"Caller RBAC role: {role.value} (allowed tables: {sorted(policy.allowed_tables)}).\n"
        f"Available MCP tools:\n{tools_text}\n\n"
        "Respond with ONLY valid JSON matching:\n"
        '{"agent": "sql_analyst|erp_crm_agent|write_action_agent", '
        '"tool": "<tool_name>", "arguments": {<args>}, "rationale": "<short reason>"}'
    )
    try:
        resp = await llm.ainvoke(
            [SystemMessage(content=system_prompt), HumanMessage(content=user_query)]
        )
        raw = str(resp.content).strip()
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            parsed = json.loads(match.group(0))
            if "tool" in parsed and "arguments" in parsed:
                return parsed
    except Exception:
        pass
    return _heuristic_plan(user_query)


async def synthesize_response(
    user_query: str,
    tool_name: str,
    tool_result: Dict[str, Any],
    role: Role,
) -> str:
    """Turn structured MCP tool output into a concise executive answer."""
    llm = _get_groq_llm()
    if llm is not None:
        system_prompt = (
            "You are an Enterprise AI Copilot for executives and operations teams. "
            "Summarize the verified MCP tool output accurately in concise Markdown. "
            "Never invent numbers not present in the tool output."
        )
        human_msg = (
            f"User query: {user_query}\n"
            f"Role: {role.value}\n"
            f"MCP Tool: {tool_name}\n"
            f"Tool Output JSON:\n{json.dumps(tool_result, indent=2, default=str)}"
        )
        try:
            resp = await llm.ainvoke(
                [SystemMessage(content=system_prompt), HumanMessage(content=human_msg)]
            )
            return str(resp.content).strip()
        except Exception:
            pass

    # Deterministic structured executive summary when Groq key is unset
    if not tool_result.get("ok"):
        return f"**Action Blocked / Error:** {tool_result.get('error', 'Unknown error')}"

    if tool_name == "run_readonly_sql":
        rows: List[Dict[str, Any]] = tool_result.get("rows", [])
        sql = tool_result.get("sanitized_sql", "")
        if not rows:
            return f"Executed guarded SQL (`{sql}`): **0 rows returned**."
        preview = "\n".join(f"- {json.dumps(r, default=str)}" for r in rows[:8])
        return (
            f"Executed guarded read-only SQL (`{sql}`), returning **{len(rows)} row(s)**:\n\n"
            f"{preview}"
        )

    if tool_name == "list_customers":
        items = tool_result.get("customers", [])
        lines = [
            f"- **{c['company_name']}** ({c['region']} | {c['tier']}) — ARR: `${c['arr_usd']:,.0f}` | Status: `{c['status']}` | Contact: {c['contact_email']}"
            for c in items
        ]
        return f"Found **{len(items)} enterprise customer(s)**:\n\n" + "\n".join(lines)

    if tool_name == "get_customer_360":
        c = tool_result["customer"]
        deals = tool_result.get("deals", [])
        invs = tool_result.get("invoices", [])
        return (
            f"### Customer 360: {c['company_name']}\n"
            f"- **Region / Tier:** {c['region']} / {c['tier']} (`{c['status']}`)\n"
            f"- **ARR:** `${c['arr_usd']:,.0f}` | **Contact:** {c['contact_name']} ({c['contact_email']})\n"
            f"- **Active Deals ({len(deals)}):** "
            + (", ".join(f"{d['title']} [{d['stage']}, ${d['amount_usd']:,.0f}]" for d in deals) or "None")
            + f"\n- **Invoices ({len(invs)}):** "
            + (", ".join(f"{i['invoice_number']} [{i['status']}, ${i['amount_usd']:,.0f}]" for i in invs) or "None")
        )

    if tool_name == "list_invoices":
        invs = tool_result.get("invoices", [])
        total = sum(i["amount_usd"] for i in invs)
        lines = [
            f"- **{i['invoice_number']}** — {i['company_name']}: `${i['amount_usd']:,.0f}` (`{i['status']}`, due {i['due_date']})"
            for i in invs
        ]
        return f"Found **{len(invs)} invoice(s)** totaling **`${total:,.0f}`**:\n\n" + "\n".join(lines)

    if tool_name == "get_inventory_status":
        items = tool_result.get("items", [])
        lines = [
            f"- **{i['sku']}** ({i['product_name']}) @ {i['warehouse']}: **{i['quantity_available']}** units "
            f"(reorder <= {i['reorder_threshold']}) {'[LOW STOCK]' if i['needs_reorder'] else '[OK]'}"
            for i in items
        ]
        return f"Inventory snapshot (**{len(items)} SKU(s)**):\n\n" + "\n".join(lines)

    return f"MCP tool `{tool_name}` completed:\n```json\n{json.dumps(tool_result, indent=2, default=str)}\n```"
