import pytest
from httpx import ASGITransport, AsyncClient

from app.db.database import AsyncSessionLocal, init_db
from app.db.seed import seed_database
from app.main import app


@pytest.fixture(scope="module", autouse=True)
async def setup_db():
    await init_db()
    async with AsyncSessionLocal() as session:
        await seed_database(session)


async def _get_token(client: AsyncClient, role: str) -> str:
    resp = await client.post("/api/v1/auth/demo-token", json={"role": role})
    assert resp.status_code == 200
    return resp.json()["access_token"]


@pytest.mark.asyncio
async def test_end_to_end_rbac_hitl_and_audit_chain():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Health check
        h = await client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "healthy"

        # 2. Viewer blocked from CRM customers
        viewer_token = await _get_token(client, "viewer")
        r_denied = await client.post(
            "/api/v1/copilot/chat",
            headers={"Authorization": f"Bearer {viewer_token}"},
            json={"message": "List all customers in KSA"},
        )
        assert r_denied.status_code == 200
        assert r_denied.json()["status"] == "blocked"

        # 3. Analyst runs SQL analytics
        analyst_token = await _get_token(client, "analyst")
        r_sql = await client.post(
            "/api/v1/copilot/chat",
            headers={"Authorization": f"Bearer {analyst_token}"},
            json={"message": "What is total ARR by region?"},
        )
        assert r_sql.status_code == 200
        assert r_sql.json()["status"] == "ok"
        assert r_sql.json()["tool_name"] == "run_readonly_sql"

        # 4. Sales Ops requests a write action -> paused for HITL approval
        sales_token = await _get_token(client, "sales_ops")
        r_hitl = await client.post(
            "/api/v1/copilot/chat",
            headers={"Authorization": f"Bearer {sales_token}"},
            json={"message": "Create draft invoice for Riyadh Cloud Logistics for $15000"},
        )
        assert r_hitl.status_code == 200
        body = r_hitl.json()
        assert body["status"] == "pending_hitl"
        approval_id = body["approval"]["id"]

        # 5. Analyst cannot approve HITL (403)
        r_forbid = await client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            headers={"Authorization": f"Bearer {analyst_token}"},
            json={"approve": True, "note": "Trying to escalate"},
        )
        assert r_forbid.status_code == 403

        # 6. Admin approves HITL -> executes write tool atomically
        admin_token = await _get_token(client, "admin")
        r_exec = await client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"approve": True, "note": "Verified Q4 PO"},
        )
        assert r_exec.status_code == 200
        assert r_exec.json()["approval"]["status"] == "executed"
        assert r_exec.json()["approval"]["execution_result"]["ok"] is True

        # 7. Verify tamper-evident SHA-256 audit hash chain
        r_chain = await client.get(
            "/api/v1/audit/verify-chain",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r_chain.status_code == 200
        assert r_chain.json()["valid"] is True
        assert r_chain.json()["checked_entries"] >= 4
