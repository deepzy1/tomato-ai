"""PostgreSQL mock_orders helpers for the Reference Refund Resolution Agent."""

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, MockOrder

DEFAULT_MOCK_ORDERS = [
    {
        "order_id": "ORD-1001",
        "customer_name": "Rahul Verma",
        "item": "Noise-Cancelling Wireless Headphones",
        "amount_inr": Decimal("4999.00"),
        "order_date": date(2026, 12, 14),
        "order_status": "Delivered",
        "refund_status": "Processing",
        "eligible_for_new_refund": False,
        "eta_days": "3–5 business days",
    },
    {
        "order_id": "ORD-1002",
        "customer_name": "Sneha Kulkarni",
        "item": "Ergonomic Mechanical Keyboard",
        "amount_inr": Decimal("6499.00"),
        "order_date": date(2026, 12, 18),
        "order_status": "Delivered",
        "refund_status": "Not Initiated",
        "eligible_for_new_refund": True,
        "eta_days": "5 business days upon approval",
    },
    {
        "order_id": "ORD-1003",
        "customer_name": "Arjun Nair",
        "item": "USB-C 100W Power Adapter",
        "amount_inr": Decimal("2199.00"),
        "order_date": date(2026, 11, 2),
        "order_status": "Delivered",
        "refund_status": "Ineligible (Past 30-day window)",
        "eligible_for_new_refund": False,
        "eta_days": "N/A",
    },
]


def serialize_mock_order(order: MockOrder) -> dict[str, Any]:
    """Serialize a MockOrder ORM row to JSON-safe dictionary."""
    return {
        "order_id": order.order_id,
        "customer_name": order.customer_name,
        "item": order.item,
        "amount_inr": float(order.amount_inr),
        "order_date": order.order_date.isoformat() if order.order_date else None,
        "order_status": order.order_status,
        "refund_status": order.refund_status,
        "eligible_for_new_refund": bool(order.eligible_for_new_refund),
        "eta_days": order.eta_days,
    }


async def ensure_mock_orders_seeded(session: AsyncSession) -> None:
    """Idempotently ensure ORD-1001..ORD-1003 exist in mock_orders."""
    created = False
    for row in DEFAULT_MOCK_ORDERS:
        existing = await session.get(MockOrder, row["order_id"])
        if existing is None:
            session.add(MockOrder(**row))
            created = True
    if created:
        await session.commit()


async def list_mock_orders(session: AsyncSession) -> list[dict[str, Any]]:
    """Return all mock orders ordered by order_id."""
    await ensure_mock_orders_seeded(session)
    rows = (await session.scalars(select(MockOrder).order_by(MockOrder.order_id.asc()))).all()
    return [serialize_mock_order(r) for r in rows]


async def get_order_details(session: AsyncSession, order_id: str) -> dict[str, Any]:
    """Look up an order in mock_orders by order_id."""
    await ensure_mock_orders_seeded(session)
    normalized = order_id.strip().upper()
    order = await session.get(MockOrder, normalized)
    if order is None:
        return {
            "found": False,
            "order_id": normalized,
            "error": "Order not found. Valid mock order IDs are ORD-1001, ORD-1002, and ORD-1003.",
        }
    data = serialize_mock_order(order)
    data["found"] = True
    return data


async def check_refund_status(session: AsyncSession, order_id: str) -> dict[str, Any]:
    """Check current refund status and eligibility for an order."""
    details = await get_order_details(session, order_id)
    if not details.get("found"):
        return details
    return {
        "found": True,
        "order_id": details["order_id"],
        "customer_name": details["customer_name"],
        "item": details["item"],
        "amount_inr": details["amount_inr"],
        "order_status": details["order_status"],
        "refund_status": details["refund_status"],
        "eligible_for_new_refund": details["eligible_for_new_refund"],
        "eta_days": details["eta_days"],
    }


async def initiate_refund_request(
    session: AsyncSession,
    order_id: str,
    reason: str = "Customer requested refund",
) -> dict[str, Any]:
    """Initiate a simulated refund request if the order is eligible."""
    await ensure_mock_orders_seeded(session)
    normalized = order_id.strip().upper()
    order = await session.get(MockOrder, normalized)
    if order is None:
        return {
            "initiated": False,
            "order_id": normalized,
            "error": "Order not found. Valid mock order IDs are ORD-1001, ORD-1002, and ORD-1003.",
        }

    if not order.eligible_for_new_refund:
        return {
            "initiated": False,
            "order_id": order.order_id,
            "customer_name": order.customer_name,
            "item": order.item,
            "amount_inr": float(order.amount_inr),
            "refund_status": order.refund_status,
            "eligible_for_new_refund": False,
            "eta_days": order.eta_days,
            "message": f"Cannot initiate a new refund for {order.order_id}: current status is '{order.refund_status}'.",
        }

    order.refund_status = "Refund Requested (Simulated)"
    order.eligible_for_new_refund = False
    order.eta_days = "5 business days upon approval"

    session.add(
        AuditLog(
            actor="Refund Resolution Agent",
            action="refund.initiate_simulated",
            target=f"{order.order_id} ({reason[:120]})",
        )
    )
    await session.commit()
    await session.refresh(order)

    return {
        "initiated": True,
        "simulated": True,
        "order_id": order.order_id,
        "customer_name": order.customer_name,
        "item": order.item,
        "amount_inr": float(order.amount_inr),
        "refund_status": order.refund_status,
        "eligible_for_new_refund": False,
        "eta_days": order.eta_days,
        "reason": reason,
        "message": (
            f"Simulated refund request created for {order.order_id} (₹{float(order.amount_inr):,.2f}). "
            f"Expected timeline: {order.eta_days}. No real financial transaction was executed."
        ),
    }
