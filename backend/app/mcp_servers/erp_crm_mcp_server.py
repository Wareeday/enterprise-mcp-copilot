"""
Enterprise ERP & CRM MCP Server (Model Context Protocol).

Exposes structured Read and Write enterprise tools:
  READ TOOLS:
    - list_customers
    - get_customer_360
    - list_invoices
    - get_inventory_status
  WRITE TOOLS (HITL-Gated in Registry):
    - create_invoice_draft
    - update_deal_stage
    - issue_refund_request

Standalone MCP execution:
    python -m app.mcp_servers.erp_crm_mcp_server
"""

from datetime import datetime, timezone
import random
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.guardrails import redact_pii_if_needed
from app.core.rbac import Role
from app.db.models import Customer, Deal, InventoryItem, Invoice

try:
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("enterprise-erp-crm-mcp")
except ImportError:  # pragma: no cover
    mcp = None


def _maybe_redact(val: str, role: Role) -> str:
    if get_settings().ENABLE_PII_REDACTION:
        return redact_pii_if_needed(val, role)
    return val


async def list_customers(
    session: AsyncSession,
    role: Role,
    region: Optional[str] = None,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    stmt = select(Customer).order_by(Customer.arr_usd.desc())
    if region:
        stmt = stmt.where(Customer.region.ilike(f"%{region}%"))
    if status:
        stmt = stmt.where(Customer.status.ilike(status))
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "ok": True,
        "count": len(rows),
        "customers": [
            {
                "id": c.id,
                "company_name": c.company_name,
                "region": c.region,
                "tier": c.tier,
                "contact_name": c.contact_name,
                "contact_email": _maybe_redact(c.contact_email, role),
                "contact_phone": _maybe_redact(c.contact_phone, role),
                "arr_usd": c.arr_usd,
                "status": c.status,
            }
            for c in rows
        ],
    }


async def get_customer_360(
    session: AsyncSession,
    role: Role,
    company_name: str,
) -> Dict[str, Any]:
    stmt = select(Customer).where(Customer.company_name.ilike(f"%{company_name}%")).limit(1)
    customer = (await session.execute(stmt)).scalar_one_or_none()
    if not customer:
        return {"ok": False, "error": f"No customer found matching '{company_name}'."}

    deals = (
        (await session.execute(select(Deal).where(Deal.customer_id == customer.id)))
        .scalars()
        .all()
    )
    invoices = (
        (await session.execute(select(Invoice).where(Invoice.customer_id == customer.id)))
        .scalars()
        .all()
    )

    return {
        "ok": True,
        "customer": {
            "id": customer.id,
            "company_name": customer.company_name,
            "region": customer.region,
            "tier": customer.tier,
            "contact_name": customer.contact_name,
            "contact_email": _maybe_redact(customer.contact_email, role),
            "contact_phone": _maybe_redact(customer.contact_phone, role),
            "arr_usd": customer.arr_usd,
            "status": customer.status,
        },
        "deals": [
            {"id": d.id, "title": d.title, "stage": d.stage, "amount_usd": d.amount_usd}
            for d in deals
        ],
        "invoices": [
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "amount_usd": inv.amount_usd,
                "status": inv.status,
                "due_date": inv.due_date,
                "notes": inv.notes,
            }
            for inv in invoices
        ],
    }


async def list_invoices(
    session: AsyncSession,
    role: Role,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    stmt = (
        select(Invoice, Customer.company_name)
        .join(Customer, Invoice.customer_id == Customer.id)
        .order_by(Invoice.due_date.asc())
    )
    if status:
        stmt = stmt.where(Invoice.status.ilike(status))
    rows = (await session.execute(stmt)).all()
    return {
        "ok": True,
        "count": len(rows),
        "invoices": [
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "company_name": company_name,
                "amount_usd": inv.amount_usd,
                "status": inv.status,
                "due_date": inv.due_date,
                "notes": inv.notes,
            }
            for inv, company_name in rows
        ],
    }


async def get_inventory_status(
    session: AsyncSession,
    role: Role,
    low_stock_only: bool = False,
) -> Dict[str, Any]:
    stmt = select(InventoryItem).order_by(InventoryItem.quantity_available.asc())
    if low_stock_only:
        stmt = stmt.where(InventoryItem.quantity_available <= InventoryItem.reorder_threshold)
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "ok": True,
        "count": len(rows),
        "items": [
            {
                "sku": i.sku,
                "product_name": i.product_name,
                "warehouse": i.warehouse,
                "quantity_available": i.quantity_available,
                "reorder_threshold": i.reorder_threshold,
                "unit_price_usd": i.unit_price_usd,
                "needs_reorder": i.quantity_available <= i.reorder_threshold,
            }
            for i in rows
        ],
    }


# ---------------- WRITE TOOLS (Executed ONLY after HITL Approval) ----------------


async def create_invoice_draft(
    session: AsyncSession,
    role: Role,
    company_name: str,
    amount_usd: float,
    due_date: str = "2027-01-15",
    notes: str = "Created via Enterprise MCP Copilot (HITL Approved)",
) -> Dict[str, Any]:
    customer = (
        await session.execute(
            select(Customer).where(Customer.company_name.ilike(f"%{company_name}%")).limit(1)
        )
    ).scalar_one_or_none()
    if not customer:
        return {"ok": False, "error": f"Customer matching '{company_name}' not found."}

    inv_num = f"INV-2026-{random.randint(2000, 9999)}"
    invoice = Invoice(
        invoice_number=inv_num,
        customer_id=customer.id,
        amount_usd=float(amount_usd),
        status="draft",
        due_date=due_date,
        notes=notes,
    )
    session.add(invoice)
    await session.commit()
    await session.refresh(invoice)
    return {
        "ok": True,
        "action": "create_invoice_draft",
        "invoice_number": invoice.invoice_number,
        "company_name": customer.company_name,
        "amount_usd": invoice.amount_usd,
        "status": invoice.status,
        "due_date": invoice.due_date,
    }


async def update_deal_stage(
    session: AsyncSession,
    role: Role,
    deal_title_or_company: str,
    new_stage: str,
) -> Dict[str, Any]:
    valid_stages = {"discovery", "proposal", "negotiation", "closed_won", "closed_lost"}
    normalized = new_stage.lower().strip().replace(" ", "_")
    if normalized not in valid_stages:
        return {"ok": False, "error": f"Invalid stage '{new_stage}'. Valid: {sorted(valid_stages)}"}

    deal = (
        await session.execute(
            select(Deal).where(Deal.title.ilike(f"%{deal_title_or_company}%")).limit(1)
        )
    ).scalar_one_or_none()
    if not deal:
        return {"ok": False, "error": f"No deal found matching '{deal_title_or_company}'."}

    old_stage = deal.stage
    deal.stage = normalized
    deal.updated_at = datetime.now(timezone.utc)
    await session.commit()
    return {
        "ok": True,
        "action": "update_deal_stage",
        "deal_id": deal.id,
        "title": deal.title,
        "previous_stage": old_stage,
        "new_stage": deal.stage,
        "amount_usd": deal.amount_usd,
    }


async def issue_refund_request(
    session: AsyncSession,
    role: Role,
    invoice_number: str,
    reason: str = "Customer billing adjustment",
) -> Dict[str, Any]:
    invoice = (
        await session.execute(
            select(Invoice).where(Invoice.invoice_number.ilike(invoice_number.strip())).limit(1)
        )
    ).scalar_one_or_none()
    if not invoice:
        return {"ok": False, "error": f"Invoice '{invoice_number}' not found."}

    old_status = invoice.status
    invoice.status = "refund_requested"
    invoice.notes = f"{invoice.notes} | Refund requested: {reason}".strip(" |")
    await session.commit()
    return {
        "ok": True,
        "action": "issue_refund_request",
        "invoice_number": invoice.invoice_number,
        "previous_status": old_status,
        "new_status": invoice.status,
        "amount_usd": invoice.amount_usd,
        "reason": reason,
    }


if mcp is not None:
    from app.db.database import AsyncSessionLocal

    @mcp.tool()
    async def mcp_list_customers(region: str = "", role: str = "analyst") -> Dict[str, Any]:
        """List enterprise CRM customers with optional region filter (KSA, USA)."""
        async with AsyncSessionLocal() as session:
            return await list_customers(session, Role(role), region=region or None)

    @mcp.tool()
    async def mcp_get_inventory_status(low_stock_only: bool = False, role: str = "viewer") -> Dict[str, Any]:
        """Check ERP warehouse inventory levels and reorder alerts."""
        async with AsyncSessionLocal() as session:
            return await get_inventory_status(session, Role(role), low_stock_only=low_stock_only)


if __name__ == "__main__" and mcp is not None:  # pragma: no cover
    mcp.run()
