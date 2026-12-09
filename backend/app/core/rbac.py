"""
Role-Based Access Control (RBAC) policy engine.

Defines 4 enterprise roles with granular permissions over:
  - MCP Tools (read vs. write)
  - Database Tables (row/table-level query allowlists)
  - HITL Approval Authority (who can approve/reject write actions)
  - Audit Log & PII visibility
"""

from enum import Enum
from dataclasses import dataclass
from typing import FrozenSet, Tuple


class Role(str, Enum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    SALES_OPS = "sales_ops"
    ADMIN = "admin"


@dataclass(frozen=True)
class RolePolicy:
    role: Role
    description: str
    allowed_tables: FrozenSet[str]
    allowed_mcp_tools: FrozenSet[str]
    can_request_writes: bool
    can_approve_hitl: bool
    can_view_audit_logs: bool
    can_view_unredacted_pii: bool


# Write tools ALWAYS require Human-in-the-Loop (HITL) approval before execution
WRITE_MCP_TOOLS: FrozenSet[str] = frozenset(
    {
        "create_invoice_draft",
        "update_deal_stage",
        "issue_refund_request",
    }
)

READ_MCP_TOOLS: FrozenSet[str] = frozenset(
    {
        "get_schema_overview",
        "run_readonly_sql",
        "list_customers",
        "get_customer_360",
        "list_invoices",
        "get_inventory_status",
    }
)

ROLE_POLICIES: dict[Role, RolePolicy] = {
    Role.VIEWER: RolePolicy(
        role=Role.VIEWER,
        description="Read-only access to public catalog & inventory summaries. PII redacted.",
        allowed_tables=frozenset({"inventory"}),
        allowed_mcp_tools=frozenset({"get_schema_overview", "get_inventory_status"}),
        can_request_writes=False,
        can_approve_hitl=False,
        can_view_audit_logs=False,
        can_view_unredacted_pii=False,
    ),
    Role.ANALYST: RolePolicy(
        role=Role.ANALYST,
        description="Full read-only SQL & CRM/ERP analytics. Cannot mutate records or approve HITL.",
        allowed_tables=frozenset({"customers", "deals", "invoices", "inventory"}),
        allowed_mcp_tools=READ_MCP_TOOLS,
        can_request_writes=False,
        can_approve_hitl=False,
        can_view_audit_logs=True,
        can_view_unredacted_pii=False,
    ),
    Role.SALES_OPS: RolePolicy(
        role=Role.SALES_OPS,
        description="CRM/ERP analytics + can propose write actions (HITL gated) and approve deal/invoice actions.",
        allowed_tables=frozenset({"customers", "deals", "invoices", "inventory"}),
        allowed_mcp_tools=READ_MCP_TOOLS | frozenset({"create_invoice_draft", "update_deal_stage"}),
        can_request_writes=True,
        can_approve_hitl=True,
        can_view_audit_logs=True,
        can_view_unredacted_pii=True,
    ),
    Role.ADMIN: RolePolicy(
        role=Role.ADMIN,
        description="Full enterprise access including refund requests, HITL approval, and audit verification.",
        allowed_tables=frozenset({"customers", "deals", "invoices", "inventory", "audit_logs", "approval_requests"}),
        allowed_mcp_tools=READ_MCP_TOOLS | WRITE_MCP_TOOLS,
        can_request_writes=True,
        can_approve_hitl=True,
        can_view_audit_logs=True,
        can_view_unredacted_pii=True,
    ),
}


def get_policy(role: Role | str) -> RolePolicy:
    if isinstance(role, str):
        role = Role(role.lower())
    return ROLE_POLICIES[role]


def check_tool_permission(role: Role | str, tool_name: str) -> Tuple[bool, str]:
    policy = get_policy(role)
    if tool_name in policy.allowed_mcp_tools:
        return True, f"Role '{policy.role.value}' authorized for MCP tool '{tool_name}'."
    return (
        False,
        f"RBAC_DENIED: Role '{policy.role.value}' is not permitted to invoke '{tool_name}'.",
    )


def check_table_permissions(role: Role | str, tables: set[str]) -> Tuple[bool, str]:
    policy = get_policy(role)
    unauthorized = {t.lower() for t in tables} - policy.allowed_tables
    if unauthorized:
        return (
            False,
            f"RBAC_TABLE_DENIED: Role '{policy.role.value}' cannot query tables: {sorted(unauthorized)}.",
        )
    return True, "All referenced tables authorized."


def is_write_tool(tool_name: str) -> bool:
    return tool_name in WRITE_MCP_TOOLS
