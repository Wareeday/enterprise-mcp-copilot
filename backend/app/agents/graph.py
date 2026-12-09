"""
LangGraph Multi-Agent Orchestrator for Enterprise MCP Copilot.

Pipeline:
  1. guardrail_node   -> Prompt-injection & adversarial screening
  2. supervisor_node  -> Routes query to SQL Analyst, ERP/CRM Agent, or Write Action Agent
  3. mcp_execute_node -> Enforces RBAC + SQL AST guardrails; intercepts Write tools for HITL
  4. synthesizer_node -> Produces executive answer grounded in MCP tool outputs

Emits structured real-time trace events suitable for Server-Sent Events (SSE) streaming.
"""

import time
from typing import Any, AsyncGenerator, Dict

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm import plan_agent_action, synthesize_response
from app.agents.state import CopilotState
from app.core.guardrails import check_prompt_injection
from app.core.rbac import Role, check_tool_permission, is_write_tool
from app.core.security import AuthenticatedUser
from app.mcp_servers.registry import invoke_mcp_tool
from app.services.audit import record_audit_event
from app.services.hitl import create_hitl_request

try:
    from langgraph.graph import END, StateGraph

    HAS_LANGGRAPH = True
except ImportError:  # pragma: no cover
    HAS_LANGGRAPH = False


async def run_copilot_stream(
    *,
    session: AsyncSession,
    user: AuthenticatedUser,
    session_id: str,
    user_query: str,
) -> AsyncGenerator[Dict[str, Any], None]:
    """
    Executes the multi-agent workflow and yields live SSE event dicts at each node.
    """
    overall_start = time.perf_counter()

    # ---------------- NODE 1: GUARDRAIL SCREENING ----------------
    t0 = time.perf_counter()
    guard = check_prompt_injection(user_query)
    g_ms = round((time.perf_counter() - t0) * 1000, 2)

    if not guard.allowed:
        await record_audit_event(
            session,
            session_id=session_id,
            actor_email=user.email,
            actor_role=user.role.value,
            event_type="prompt_injection_blocked",
            status="blocked",
            latency_ms=g_ms,
            details={"reason": guard.reason, "rules": guard.triggered_rules, "query": user_query[:200]},
        )
        yield {
            "event": "guardrail_blocked",
            "data": {"reason": guard.reason, "risk_score": guard.risk_score, "latency_ms": g_ms},
        }
        yield {
            "event": "final_answer",
            "data": {
                "answer": f"**Security Guardrail Triggered:** {guard.reason}",
                "status": "blocked",
                "total_latency_ms": round((time.perf_counter() - overall_start) * 1000, 2),
            },
        }
        return

    yield {
        "event": "guardrail_passed",
        "data": {"reason": guard.reason, "risk_score": guard.risk_score, "latency_ms": g_ms},
    }

    # ---------------- NODE 2: SUPERVISOR ROUTER ----------------
    t1 = time.perf_counter()
    plan = await plan_agent_action(user_query, user.role)
    p_ms = round((time.perf_counter() - t1) * 1000, 2)
    selected_agent = plan.get("agent", "erp_crm_agent")
    tool_name = plan.get("tool", "list_customers")
    tool_args = plan.get("arguments", {})
    rationale = plan.get("rationale", "")

    yield {
        "event": "agent_routed",
        "data": {
            "agent": selected_agent,
            "tool_name": tool_name,
            "arguments": tool_args,
            "rationale": rationale,
            "latency_ms": p_ms,
        },
    }

    # ---------------- NODE 3: RBAC + HITL GATE + MCP TOOL EXECUTION ----------------
    allowed, rbac_msg = check_tool_permission(user.role, tool_name)
    if not allowed:
        await record_audit_event(
            session,
            session_id=session_id,
            actor_email=user.email,
            actor_role=user.role.value,
            event_type="rbac_tool_denied",
            tool_name=tool_name,
            status="blocked",
            details={"reason": rbac_msg, "arguments": tool_args},
        )
        yield {"event": "rbac_denied", "data": {"tool_name": tool_name, "reason": rbac_msg}}
        yield {
            "event": "final_answer",
            "data": {
                "answer": f"**Access Denied (RBAC):** {rbac_msg}",
                "status": "blocked",
                "total_latency_ms": round((time.perf_counter() - overall_start) * 1000, 2),
            },
        }
        return

    yield {"event": "rbac_verified", "data": {"role": user.role.value, "tool_name": tool_name}}

    # Write Action -> Pause for Human-in-the-Loop (HITL) Approval
    if is_write_tool(tool_name):
        approval = await create_hitl_request(
            session,
            session_id=session_id,
            user=user,
            tool_name=tool_name,
            tool_arguments=tool_args,
            summary=rationale or f"Execute {tool_name} with {tool_args}",
        )
        yield {"event": "hitl_required", "data": approval}
        yield {
            "event": "final_answer",
            "data": {
                "answer": (
                    f"**Human-in-the-Loop (HITL) Approval Required**\n\n"
                    f"Action `{tool_name}` has been queued as **`{approval['id']}`** for review.\n"
                    f"- **Proposed Arguments:** `{tool_args}`\n"
                    f"- **Next Step:** An authorized `sales_ops` or `admin` reviewer must approve this action in the **HITL Approval Queue**."
                ),
                "status": "pending_hitl",
                "approval": approval,
                "total_latency_ms": round((time.perf_counter() - overall_start) * 1000, 2),
            },
        }
        return

    # Read Action -> Execute via MCP Registry
    t2 = time.perf_counter()
    tool_result = await invoke_mcp_tool(
        session=session,
        role=user.role,
        tool_name=tool_name,
        arguments=tool_args,
    )
    tool_ms = round((time.perf_counter() - t2) * 1000, 2)

    audit_status = "blocked" if tool_result.get("blocked") else ("ok" if tool_result.get("ok") else "error")
    await record_audit_event(
        session,
        session_id=session_id,
        actor_email=user.email,
        actor_role=user.role.value,
        event_type="mcp_tool_executed",
        tool_name=tool_name,
        status=audit_status,
        latency_ms=tool_ms,
        details={"arguments": tool_args, "ok": tool_result.get("ok", False), "error": tool_result.get("error")},
    )

    yield {
        "event": "mcp_tool_result",
        "data": {"tool_name": tool_name, "latency_ms": tool_ms, "result": tool_result},
    }

    # ---------------- NODE 4: SYNTHESIZER ----------------
    t3 = time.perf_counter()
    answer = await synthesize_response(user_query, tool_name, tool_result, user.role)
    s_ms = round((time.perf_counter() - t3) * 1000, 2)

    yield {
        "event": "final_answer",
        "data": {
            "answer": answer,
            "status": audit_status,
            "tool_name": tool_name,
            "tool_result": tool_result,
            "synthesis_latency_ms": s_ms,
            "total_latency_ms": round((time.perf_counter() - overall_start) * 1000, 2),
        },
    }


def build_langgraph_topology():
    """
    Constructs the declarative LangGraph StateGraph topology for inspection,
    Mermaid graph export, and synchronous graph invocation.
    """
    if not HAS_LANGGRAPH:
        return None

    def guardrail_node(state: CopilotState) -> CopilotState:
        res = check_prompt_injection(state.get("user_query", ""))
        return {**state, "guardrail_passed": res.allowed, "guardrail_reason": res.reason}

    def route_after_guardrail(state: CopilotState) -> str:
        return "supervisor" if state.get("guardrail_passed") else END

    def supervisor_node(state: CopilotState) -> CopilotState:
        return {**state, "selected_agent": state.get("selected_agent", "erp_crm_agent")}

    def mcp_node(state: CopilotState) -> CopilotState:
        return state

    def synthesizer_node(state: CopilotState) -> CopilotState:
        return state

    graph = StateGraph(CopilotState)
    graph.add_node("guardrail", guardrail_node)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("mcp_executor", mcp_node)
    graph.add_node("synthesizer", synthesizer_node)

    graph.set_entry_point("guardrail")
    graph.add_conditional_edges("guardrail", route_after_guardrail, {"supervisor": "supervisor", END: END})
    graph.add_edge("supervisor", "mcp_executor")
    graph.add_edge("mcp_executor", "synthesizer")
    graph.add_edge("synthesizer", END)
    return graph.compile()
