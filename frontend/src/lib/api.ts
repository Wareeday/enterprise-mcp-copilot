export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type RoleName = "viewer" | "analyst" | "sales_ops" | "admin";

export interface UserSession {
  token: string;
  user: {
    user_id: string;
    email: string;
    full_name: string;
    role: RoleName;
    department: string;
    permissions: {
      allowed_tables: string[];
      allowed_mcp_tools: string[];
      can_request_writes: boolean;
      can_approve_hitl: boolean;
      can_view_audit_logs: boolean;
    };
  };
}

export interface TraceEvent {
  event: string;
  data: Record<string, unknown>;
}

export interface ApprovalItem {
  id: string;
  session_id: string;
  requested_by_email: string;
  requested_by_role: string;
  tool_name: string;
  tool_arguments: Record<string, unknown>;
  summary: string;
  status: "pending" | "approved" | "rejected" | "executed";
  decided_by_email?: string | null;
  decision_note?: string | null;
  execution_result?: Record<string, unknown> | null;
  created_at: string;
}

export interface AuditEntry {
  id: number;
  timestamp: string;
  session_id: string;
  actor_email: string;
  actor_role: string;
  event_type: string;
  tool_name?: string | null;
  status: string;
  latency_ms: number;
  details: Record<string, unknown>;
  prev_hash: string;
  entry_hash: string;
}

export async function switchDemoRole(role: RoleName): Promise<UserSession> {
  const res = await fetch(`${API_URL}/api/v1/auth/demo-token`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role }),
  });
  if (!res.ok) throw new Error(`Auth failed (${res.status})`);
  const data = await res.json();
  return { token: data.access_token, user: data.user };
}

export async function streamCopilotChat(
  token: string,
  message: string,
  onEvent: (ev: TraceEvent) => void
): Promise<void> {
  const res = await fetch(`${API_URL}/api/v1/copilot/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ message }),
  });
  if (!res.ok || !res.body) {
    throw new Error(`Stream error (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      let eventName = "message";
      let dataStr = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        if (line.startsWith("data:")) dataStr += line.slice(5).trim();
      }
      if (dataStr) {
        try {
          onEvent({ event: eventName, data: JSON.parse(dataStr) });
        } catch {
          onEvent({ event: eventName, data: { raw: dataStr } });
        }
      }
    }
  }
}

export async function fetchApprovals(token: string): Promise<ApprovalItem[]> {
  const res = await fetch(`${API_URL}/api/v1/approvals`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) return [];
  const data = await res.json();
  return data.approvals || [];
}

export async function submitApprovalDecision(
  token: string,
  approvalId: string,
  approve: boolean,
  note: string
) {
  const res = await fetch(`${API_URL}/api/v1/approvals/${approvalId}/decision`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ approve, note }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || "Decision failed");
  return data;
}

export async function fetchAuditLogs(token: string): Promise<AuditEntry[]> {
  const res = await fetch(`${API_URL}/api/v1/audit/logs?limit=40`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) return [];
  const data = await res.json();
  return data.logs || [];
}

export async function verifyAuditChain(token: string) {
  const res = await fetch(`${API_URL}/api/v1/audit/verify-chain`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) return null;
  return res.json();
}
