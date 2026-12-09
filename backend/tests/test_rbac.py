from app.core.rbac import (
    Role,
    check_table_permissions,
    check_tool_permission,
    get_policy,
    is_write_tool,
)


def test_role_tool_matrix():
    assert check_tool_permission(Role.VIEWER, "get_inventory_status")[0] is True
    assert check_tool_permission(Role.VIEWER, "list_customers")[0] is False
    assert check_tool_permission(Role.ANALYST, "run_readonly_sql")[0] is True
    assert check_tool_permission(Role.ANALYST, "create_invoice_draft")[0] is False
    assert check_tool_permission(Role.SALES_OPS, "create_invoice_draft")[0] is True
    assert check_tool_permission(Role.SALES_OPS, "issue_refund_request")[0] is False
    assert check_tool_permission(Role.ADMIN, "issue_refund_request")[0] is True


def test_table_allowlist_enforcement():
    assert check_table_permissions(Role.VIEWER, {"inventory"})[0] is True
    assert check_table_permissions(Role.VIEWER, {"customers"})[0] is False
    assert check_table_permissions(Role.ANALYST, {"customers", "invoices"})[0] is True
    assert check_table_permissions(Role.ANALYST, {"audit_logs"})[0] is False
    assert check_table_permissions(Role.ADMIN, {"audit_logs", "approval_requests"})[0] is True


def test_write_tool_classification_and_approval_authority():
    assert is_write_tool("create_invoice_draft") is True
    assert is_write_tool("update_deal_stage") is True
    assert is_write_tool("issue_refund_request") is True
    assert is_write_tool("run_readonly_sql") is False

    assert get_policy(Role.VIEWER).can_approve_hitl is False
    assert get_policy(Role.ANALYST).can_approve_hitl is False
    assert get_policy(Role.SALES_OPS).can_approve_hitl is True
    assert get_policy(Role.ADMIN).can_approve_hitl is True
