"""
Idempotent enterprise seed data (KSA + USA B2B accounts, deals, invoices, inventory)
so the Copilot has realistic data on first boot.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Customer, Deal, InventoryItem, Invoice


async def seed_database(session: AsyncSession) -> None:
    existing = (await session.execute(select(Customer).limit(1))).scalar_one_or_none()
    if existing is not None:
        return

    customers = [
        Customer(
            company_name="Riyadh Cloud Logistics",
            region="KSA",
            tier="Enterprise",
            contact_name="Tariq Al-Mansoor",
            contact_email="tariq@riyadhcloud.sa",
            contact_phone="+966-50-441-8821",
            arr_usd=185000.0,
            status="active",
        ),
        Customer(
            company_name="Apex BioSystems Inc.",
            region="USA",
            tier="Enterprise",
            contact_name="Rachel Kim",
            contact_email="rkim@apexbiosystems.com",
            contact_phone="+1-415-890-3312",
            arr_usd=240000.0,
            status="active",
        ),
        Customer(
            company_name="Jeddah FinTech Ventures",
            region="KSA",
            tier="Growth",
            contact_name="Noura Al-Saud",
            contact_email="noura@jeddahfintech.sa",
            contact_phone="+966-55-902-1174",
            arr_usd=92000.0,
            status="active",
        ),
        Customer(
            company_name="Austin Robotics Corp",
            region="USA",
            tier="Mid-Market",
            contact_name="Daniel Brooks",
            contact_email="dbrooks@austinrobotics.io",
            contact_phone="+1-512-604-7720",
            arr_usd=128000.0,
            status="at_risk",
        ),
        Customer(
            company_name="NEOM Smart Energy",
            region="KSA",
            tier="Enterprise",
            contact_name="Faisal Al-Otaibi",
            contact_email="faisal@neomenergy.sa",
            contact_phone="+966-54-318-9902",
            arr_usd=310000.0,
            status="active",
        ),
    ]
    session.add_all(customers)
    await session.flush()

    deals = [
        Deal(
            customer_id=customers[0].id,
            title="Riyadh Cloud AI Warehouse Expansion",
            stage="negotiation",
            amount_usd=95000.0,
            owner_email="salesops@enterprise.ai",
        ),
        Deal(
            customer_id=customers[1].id,
            title="Apex BioSystems Multi-Region License",
            stage="proposal",
            amount_usd=145000.0,
            owner_email="salesops@enterprise.ai",
        ),
        Deal(
            customer_id=customers[2].id,
            title="Jeddah FinTech Compliance Copilot",
            stage="closed_won",
            amount_usd=64000.0,
            owner_email="salesops@enterprise.ai",
        ),
        Deal(
            customer_id=customers[3].id,
            title="Austin Robotics Annual Renewal",
            stage="negotiation",
            amount_usd=128000.0,
            owner_email="salesops@enterprise.ai",
        ),
        Deal(
            customer_id=customers[4].id,
            title="NEOM Grid Telemetry Agents",
            stage="proposal",
            amount_usd=210000.0,
            owner_email="salesops@enterprise.ai",
        ),
    ]
    session.add_all(deals)

    invoices = [
        Invoice(
            invoice_number="INV-2026-1001",
            customer_id=customers[0].id,
            amount_usd=46250.0,
            status="paid",
            due_date="2026-10-15",
            notes="Q3 Enterprise Platform Subscription",
        ),
        Invoice(
            invoice_number="INV-2026-1002",
            customer_id=customers[1].id,
            amount_usd=60000.0,
            status="overdue",
            due_date="2026-11-20",
            notes="Q4 Enterprise Seat Expansion — 19 days overdue",
        ),
        Invoice(
            invoice_number="INV-2026-1003",
            customer_id=customers[2].id,
            amount_usd=23000.0,
            status="issued",
            due_date="2026-12-28",
            notes="Compliance Copilot Setup Fee",
        ),
        Invoice(
            invoice_number="INV-2026-1004",
            customer_id=customers[3].id,
            amount_usd=32000.0,
            status="overdue",
            due_date="2026-11-10",
            notes="Q4 Robotics Telemetry Node Billing",
        ),
        Invoice(
            invoice_number="INV-2026-1005",
            customer_id=customers[4].id,
            amount_usd=77500.0,
            status="paid",
            due_date="2026-11-01",
            notes="NEOM Smart Energy Annual Tranche 1",
        ),
    ]
    session.add_all(invoices)

    inventory = [
        InventoryItem(
            sku="GPU-H200-NODE",
            product_name="Edge AI Inference Appliance H200",
            warehouse="Riyadh-DC1",
            quantity_available=6,
            reorder_threshold=10,
            unit_price_usd=18500.0,
        ),
        InventoryItem(
            sku="IOT-GATEWAY-PRO",
            product_name="Industrial Telemetry Gateway Pro",
            warehouse="Austin-WH2",
            quantity_available=42,
            reorder_threshold=20,
            unit_price_usd=1250.0,
        ),
        InventoryItem(
            sku="SEC-HSM-V4",
            product_name="Enterprise Hardware Security Module v4",
            warehouse="Riyadh-DC1",
            quantity_available=4,
            reorder_threshold=8,
            unit_price_usd=6400.0,
        ),
        InventoryItem(
            sku="NET-SWITCH-400G",
            product_name="400G Low-Latency Spine Switch",
            warehouse="Austin-WH2",
            quantity_available=15,
            reorder_threshold=10,
            unit_price_usd=9800.0,
        ),
    ]
    session.add_all(inventory)
    await session.commit()
