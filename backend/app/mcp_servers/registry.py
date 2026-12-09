"""
Unified MCP Tool Registry & RBAC-Enforced Invoker.

Routes tool invocations to either:
  - SQL Analytics MCP Server
  - ERP/CRM MCP Server

Enforces RBAC checks on every call and identifies write tools requiring HITL approval.
"""

from typing import Any, Awaitable, Callable, Dict
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import Role, check_tool_permission, is_write_tool
from app.mcp_servers import erp_crm_mcp_server, sql_mcp_server

ToolHandler = Callable[..., Awaitable[Dict[str, Any]]]

MCP_TOOL_HANDLERS: Dict[str, ToolHandler] = {
    # SQL MCP Server
    "get_schema_overview": sql_mcp_server.get_schema_overview,
    "run_readonly_sql": sql_mcp_server.run_readonly_sql,
    # ERP/CRM Read MCP Server
    "list_customers": erp_crm_mcp_server.list_customers,
    "get_customer_360": erp_crm_mcp_server.get_customer_360,
    "list_invoices": erp_crm_mcp_server.list_invoices,
    "get_inventory_status": erp_crm_mcp_server.get_inventory_status,
    # ERP/CRM Write MCP Server (HITL Gated)
    "create_invoice_draft": erp_crm_mcp_server.create_invoice_draft,
    "update_deal_stage": erp_crm_mcp_server.update_deal_stage,
    "issue_refund_request": erp_crm_mcp_server.issue_refund_request,
}

MCP_TOOL_DESCRIPTIONS: Dict[str, str] = {
    "get_schema_overview": "Inspect authorized database tables and columns.",
    "run_readonly_sql": "Execute a guarded, read-only SQL SELECT query (args: sql_query).",
    "list_customers": "List CRM customers, optionally filtered by region or status (args: region?, status?).",
    "get_customer_360": "Get 360-degree view of a customer including deals & invoices (args: company_name).",
    "list_invoices": "List ERP invoices, optionally filtered by status such as overdue/paid/draft (args: status?).",
    "get_inventory_status": "Check warehouse inventory and reorder thresholds (args: low_stock_only?).",
    "create_invoice_draft": "[WRITE - HITL] Create a new draft invoice (args: company_name, amount_usd, due_date?, notes?).",
    "update_deal_stage": "[WRITE - HITL] Move a CRM deal to a new stage (args: deal_title_or_company, new_stage).",
    "issue_refund_request": "[WRITE - HITL] Flag an invoice for refund approval (args: invoice_number, reason?).",
}


async def invoke_mcp_tool(
    session: AsyncSession,
    role: Role,
    tool_name: str,
    arguments: Dict[str, Any],
    bypass_hitl_gate: bool = False,
) -> Dict[str, Any]:
    if tool_name not in MCP_TOOL_HANDLERS:
        return {"ok": False, "error": f"Unknown MCP tool '{tool_name}'."}

    allowed, msg = check_tool_permission(role, tool_name)
    if not allowed:
        return {"ok": False, "blocked": True, "error": msg}

    if is_write_tool(tool_name) and not bypass_hitl_gate:
        return {
            "ok": False,
            "requires_hitl": True,
            "tool_name": tool_name,
            "arguments": arguments,
            "message": f"Write action '{tool_name}' requires Human-in-the-Loop (HITL) approval.",
        }

    handler = MCP_TOOL_HANDLERS[tool_name]
    try:
        return await handler(session=session, role=role, **arguments)
    except TypeError as exc:
        return {"ok": False, "error": f"Invalid arguments for '{tool_name}': {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"MCP tool execution error in '{tool_name}': {exc}"}
