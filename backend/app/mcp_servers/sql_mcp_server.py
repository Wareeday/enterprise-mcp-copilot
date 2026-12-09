"""
SQL Analytics MCP Server (Model Context Protocol).

Can be run standalone as an MCP server (stdio transport for Claude Desktop / Cursor / MCP clients):
    python -m app.mcp_servers.sql_mcp_server

Also exposes async tool coroutines invoked through the RBAC-governed MCP Tool Registry.
"""

from typing import Any, Dict, List
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.guardrails import redact_pii_if_needed, validate_and_sanitize_sql
from app.core.rbac import Role, get_policy

try:
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("enterprise-sql-mcp")
except ImportError:  # pragma: no cover
    mcp = None


SCHEMA_CATALOG: Dict[str, List[str]] = {
    "customers": [
        "id",
        "company_name",
        "region",
        "tier",
        "contact_name",
        "contact_email",
        "contact_phone",
        "arr_usd",
        "status",
    ],
    "deals": ["id", "customer_id", "title", "stage", "amount_usd", "owner_email", "updated_at"],
    "invoices": ["id", "invoice_number", "customer_id", "amount_usd", "status", "due_date", "notes"],
    "inventory": [
        "id",
        "sku",
        "product_name",
        "warehouse",
        "quantity_available",
        "reorder_threshold",
        "unit_price_usd",
    ],
}


async def get_schema_overview(session: AsyncSession, role: Role) -> Dict[str, Any]:
    """Return only the database tables & columns authorized for the caller's RBAC role."""
    policy = get_policy(role)
    visible_schema = {
        table: cols
        for table, cols in SCHEMA_CATALOG.items()
        if table in policy.allowed_tables
    }
    return {
        "role": role.value,
        "allowed_tables": sorted(visible_schema.keys()),
        "schema": visible_schema,
    }


async def run_readonly_sql(
    session: AsyncSession,
    role: Role,
    sql_query: str,
) -> Dict[str, Any]:
    """Validate SQL through AST/regex + RBAC guardrails, then execute read-only."""
    settings = get_settings()
    check = validate_and_sanitize_sql(sql_query, role=role, max_rows=settings.SQL_MAX_ROWS)
    if not check.allowed or not check.sanitized_sql:
        return {
            "ok": False,
            "blocked": True,
            "error": check.reason,
            "triggered_rules": check.triggered_rules,
        }

    result = await session.execute(text(check.sanitized_sql))
    columns = list(result.keys())
    raw_rows = result.fetchall()

    rows: List[Dict[str, Any]] = []
    for r in raw_rows:
        row_dict: Dict[str, Any] = {}
        for col, val in zip(columns, r):
            if isinstance(val, str) and settings.ENABLE_PII_REDACTION:
                row_dict[col] = redact_pii_if_needed(val, role)
            else:
                row_dict[col] = val
        rows.append(row_dict)

    return {
        "ok": True,
        "blocked": False,
        "sanitized_sql": check.sanitized_sql,
        "tables_accessed": sorted(check.referenced_tables),
        "row_count": len(rows),
        "columns": columns,
        "rows": rows,
    }


if mcp is not None:
    from app.db.database import AsyncSessionLocal

    @mcp.tool()
    async def mcp_get_schema_overview(role: str = "analyst") -> Dict[str, Any]:
        """Inspect authorized enterprise SQL tables and columns for a given RBAC role."""
        async with AsyncSessionLocal() as session:
            return await get_schema_overview(session, Role(role))

    @mcp.tool()
    async def mcp_run_readonly_sql(sql_query: str, role: str = "analyst") -> Dict[str, Any]:
        """Run a guarded, read-only SQL SELECT query with automatic row limit and RBAC enforcement."""
        async with AsyncSessionLocal() as session:
            return await run_readonly_sql(session, Role(role), sql_query)


if __name__ == "__main__" and mcp is not None:  # pragma: no cover
    mcp.run()
