"""
LangGraph Multi-Agent State Definition.
"""

from typing import Any, Dict, List, Optional, TypedDict


class CopilotState(TypedDict, total=False):
    session_id: str
    user_query: str
    user_email: str
    user_role: str

    # Guardrail phase
    guardrail_passed: bool
    guardrail_reason: str

    # Supervisor routing
    selected_agent: str  # "sql_analyst" | "erp_crm_agent" | "write_action_agent" | "blocked"
    planned_tool: Optional[str]
    planned_args: Dict[str, Any]
    plan_rationale: str

    # Execution & HITL
    tool_result: Dict[str, Any]
    hitl_approval: Optional[Dict[str, Any]]
    final_answer: str
    trace_events: List[Dict[str, Any]]
