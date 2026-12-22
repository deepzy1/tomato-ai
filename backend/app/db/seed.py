"""Idempotent database seed script for Tomato AI demo and reference data."""

import asyncio
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import API_KEY_PREFIX, hash_api_key
from app.db.models import (
    ApiKey,
    EvalDataset,
    MockOrder,
    PlatformSetting,
    Prompt,
    PromptVersion,
    Team,
)
from app.db.session import create_engine_and_sessionmaker

SEED_TEAMS = [
    {
        "id": "tm_cs_01",
        "name": "Customer Support",
        "description": "Order tracking, refund resolution agent, and customer ticket triage.",
        "owner": "Priya Nair",
        "routing_policy": "FASTEST",
        "rpm_limit": 300,
        "monthly_budget_inr": Decimal("20000.0000"),
        "current_spend_inr": Decimal("12400.000000"),
        "token_budget": 20_000_000,
        "tokens_used": 12_400_000,
        "blocked_topics": ["gambling", "unapproved_financial_advice", "competitor_pricing"],
        "status": "Active",
        "is_demo_seed": True,
    },
    {
        "id": "tm_sa_02",
        "name": "Sales Automation",
        "description": "Lead qualification, email drafting, and CRM enrichment workflows.",
        "owner": "Rohan Mehta",
        "routing_policy": "CHEAPEST",
        "rpm_limit": 200,
        "monthly_budget_inr": Decimal("20000.0000"),
        "current_spend_inr": Decimal("8200.000000"),
        "token_budget": 18_000_000,
        "tokens_used": 8_200_000,
        "blocked_topics": ["gambling", "violence"],
        "status": "Active",
        "is_demo_seed": True,
    },
    {
        "id": "tm_mk_03",
        "name": "Marketing",
        "description": "Campaign copy generation, localization, and SEO summaries.",
        "owner": "Ananya Iyer",
        "routing_policy": "BEST_QUALITY",
        "rpm_limit": 150,
        "monthly_budget_inr": Decimal("10000.0000"),
        "current_spend_inr": Decimal("6800.000000"),
        "token_budget": 10_000_000,
        "tokens_used": 6_800_000,
        "blocked_topics": ["violence", "political_endorsement"],
        "status": "Active",
        "is_demo_seed": True,
    },
    {
        "id": "tm_en_04",
        "name": "Engineering",
        "description": "PR summaries, incident postmortems, and internal docs search.",
        "owner": "Vikram Deshmukh",
        "routing_policy": "BEST_QUALITY",
        "rpm_limit": 250,
        "monthly_budget_inr": Decimal("15000.0000"),
        "current_spend_inr": Decimal("5100.000000"),
        "token_budget": 15_000_000,
        "tokens_used": 5_100_000,
        "blocked_topics": ["gambling"],
        "status": "Active",
        "is_demo_seed": True,
    },
    {
        "id": "tm_op_05",
        "name": "Operations",
        "description": "Warehouse anomaly alerts, SLA routing, and vendor communications.",
        "owner": "Siddharth Rao",
        "routing_policy": "CHEAPEST",
        "rpm_limit": 120,
        "monthly_budget_inr": Decimal("5000.0000"),
        "current_spend_inr": Decimal("4200.000000"),
        "token_budget": 5_000_000,
        "tokens_used": 4_200_000,
        "blocked_topics": ["gambling", "violence"],
        "status": "Near Limit",
        "is_demo_seed": True,
    },
    {
        "id": "tm_fn_06",
        "name": "Finance",
        "description": "Invoice extraction, expense categorization, and compliance checks.",
        "owner": "Meera Krishnan",
        "routing_policy": "BEST_QUALITY",
        "rpm_limit": 80,
        "monthly_budget_inr": Decimal("8000.0000"),
        "current_spend_inr": Decimal("2450.000000"),
        "token_budget": 8_000_000,
        "tokens_used": 2_100_000,
        "blocked_topics": ["unapproved_financial_advice", "gambling"],
        "status": "Active",
        "is_demo_seed": True,
    },
    {
        "id": "tm_hr_07",
        "name": "HR Automation",
        "description": "Policy Q&A assistant and candidate interview scheduling summaries.",
        "owner": "Kabir Sharma",
        "routing_policy": "CHEAPEST",
        "rpm_limit": 60,
        "monthly_budget_inr": Decimal("4000.0000"),
        "current_spend_inr": Decimal("4120.000000"),
        "token_budget": 1_000_000,
        "tokens_used": 920_000,
        "blocked_topics": ["violence", "personal_medical_advice"],
        "status": "Suspended",
        "is_demo_seed": True,
    },
]

SEED_API_KEYS = [
    {
        "id": "key_1",
        "team_id": "tm_cs_01",
        "name": "Refund Agent Production",
        "key_hash": hash_api_key("seed-nonsecret-key-1-refund-agent"),
        "key_prefix": f"{API_KEY_PREFIX}••••••••••9x2a",
        "rpm_limit_override": 300,
        "status": "Active",
        "request_count": 312_450,
    },
    {
        "id": "key_2",
        "team_id": "tm_sa_02",
        "name": "CRM Enrichment Worker",
        "key_hash": hash_api_key("seed-nonsecret-key-2-crm-enrichment"),
        "key_prefix": f"{API_KEY_PREFIX}••••••••••4k8m",
        "rpm_limit_override": 200,
        "status": "Active",
        "request_count": 198_200,
    },
    {
        "id": "key_3",
        "team_id": "tm_mk_03",
        "name": "Marketing Copy Studio",
        "key_hash": hash_api_key("seed-nonsecret-key-3-marketing-copy"),
        "key_prefix": f"{API_KEY_PREFIX}••••••••••7p1q",
        "rpm_limit_override": 150,
        "status": "Active",
        "request_count": 145_800,
    },
    {
        "id": "key_4",
        "team_id": "tm_en_04",
        "name": "PR Bot CI Runner",
        "key_hash": hash_api_key("seed-nonsecret-key-4-pr-bot"),
        "key_prefix": f"{API_KEY_PREFIX}••••••••••2v9c",
        "rpm_limit_override": 250,
        "status": "Active",
        "request_count": 88_400,
    },
    {
        "id": "key_5",
        "team_id": "tm_hr_07",
        "name": "Legacy HR Bot (Old)",
        "key_hash": hash_api_key("seed-nonsecret-key-5-legacy-hr"),
        "key_prefix": f"{API_KEY_PREFIX}••••••••••1z0w",
        "rpm_limit_override": 60,
        "status": "Revoked",
        "request_count": 42_000,
    },
]

SEED_PROMPTS = [
    {
        "id": "pr_refund",
        "name": "refund_resolution",
        "description": "Primary system prompt for the Tomato customer refund-resolution agent.",
        "owner": "Priya Nair",
        "production_version": "v3",
        "status": "Production",
        "variables": ["{{customer_name}}", "{{order_id}}", "{{refund_status}}"],
        "versions": [
            {
                "version": "v1",
                "summary": "Initial prompt",
                "model": "auto",
                "temperature": 0.3,
                "system_template": (
                    "You are a helpful support assistant for Tomato. Help customers with their "
                    "refunds using order details."
                ),
                "user_template": "Customer {{customer_name}} asks about order {{order_id}}.",
            },
            {
                "version": "v2",
                "summary": "Improved refund reasoning",
                "model": "auto",
                "temperature": 0.2,
                "system_template": (
                    "You are a refund-resolution assistant for Tomato. Check order status via "
                    "tools before responding. Do not approve refunds manually unless eligible."
                ),
                "user_template": (
                    "Customer {{customer_name}} inquired about order {{order_id}} "
                    "(current status: {{refund_status}})."
                ),
            },
            {
                "version": "v3",
                "summary": "Strict eligibility guardrails & concise tone",
                "model": "auto",
                "temperature": 0.1,
                "system_template": (
                    "You are a professional refund-resolution assistant.\n\n"
                    "Use supplied order information to help customers.\n\n"
                    "Never promise a refund unless the order is eligible.\n\n"
                    "Explain refund status clearly and politely without exposing internal system IDs."
                ),
                "user_template": (
                    "Customer: {{customer_name}}\n"
                    "Order ID: {{order_id}}\n"
                    "Current Refund Status: {{refund_status}}\n"
                    "Assist the customer accurately."
                ),
            },
        ],
    },
    {
        "id": "pr_support",
        "name": "customer_support",
        "description": "General L1 support triage and FAQ resolution.",
        "owner": "Priya Nair",
        "production_version": "v2",
        "status": "Production",
        "variables": ["{{customer_name}}", "{{ticket_category}}"],
        "versions": [
            {
                "version": "v1",
                "summary": "Basic FAQ responder",
                "model": "gemini-2.0-flash",
                "temperature": 0.4,
                "system_template": "Answer general Tomato customer questions concisely.",
                "user_template": "Category: {{ticket_category}} | User: {{customer_name}}",
            },
            {
                "version": "v2",
                "summary": "Added escalation rules",
                "model": "auto",
                "temperature": 0.2,
                "system_template": (
                    "Answer Tomato customer support questions using verified policies. Escalate "
                    "billing disputes over ₹5,000 to a human supervisor."
                ),
                "user_template": "Category: {{ticket_category}} | User: {{customer_name}}",
            },
        ],
    },
    {
        "id": "pr_tracking",
        "name": "order_tracking",
        "description": "Formats courier tracking milestones into plain-language ETAs.",
        "owner": "Siddharth Rao",
        "production_version": "v1",
        "status": "Production",
        "variables": ["{{order_id}}", "{{eta_date}}"],
        "versions": [
            {
                "version": "v1",
                "summary": "Initial ETA summary prompt",
                "model": "gpt-4o-mini",
                "temperature": 0.1,
                "system_template": (
                    "Summarize shipment tracking status clearly. Include expected delivery date."
                ),
                "user_template": "Order {{order_id}}, ETA {{eta_date}}.",
            },
        ],
    },
    {
        "id": "pr_classifier",
        "name": "complaint_classifier",
        "description": "Strict JSON-schema classifier for incoming support tickets.",
        "owner": "Vikram Deshmukh",
        "production_version": "v2",
        "status": "Production",
        "variables": ["{{ticket_text}}"],
        "versions": [
            {
                "version": "v1",
                "summary": "Basic 4-class taxonomy",
                "model": "gemini-2.0-flash",
                "temperature": 0.0,
                "system_template": (
                    "Classify the ticket into refund, delivery, billing, or other in JSON."
                ),
                "user_template": "Ticket: {{ticket_text}}",
            },
            {
                "version": "v2",
                "summary": "Enforced urgency score & schema compliance",
                "model": "auto",
                "temperature": 0.0,
                "system_template": (
                    'Return valid JSON matching {"category": string, "urgency": '
                    '"low"|"medium"|"high", "requires_human": boolean}.'
                ),
                "user_template": "Ticket: {{ticket_text}}",
            },
        ],
    },
    {
        "id": "pr_sales",
        "name": "sales_assistant",
        "description": "Outbound follow-up drafting for enterprise prospects.",
        "owner": "Rohan Mehta",
        "production_version": "v1",
        "status": "Draft",
        "variables": ["{{prospect_name}}", "{{company}}"],
        "versions": [
            {
                "version": "v1",
                "summary": "Initial enterprise outreach template",
                "model": "gpt-4o",
                "temperature": 0.5,
                "system_template": "Draft concise, professional B2B follow-ups without hype.",
                "user_template": "Prospect: {{prospect_name}} at {{company}}.",
            },
        ],
    },
]

SEED_EVAL_DATASETS = [
    {
        "id": "ds_refund_golden_v2",
        "name": "refund_golden_set_v2",
        "description": "Golden refund resolution dataset covering processing, eligible, and expired orders.",
        "items": [
            {
                "input_vars": {
                    "customer_name": "Rahul Verma",
                    "order_id": "ORD-1001",
                    "refund_status": "Processing",
                },
                "expected_keywords_or_json": ["Processing", "3–5 business days", "ORD-1001"],
                "expected_category": "refund_processing",
            },
            {
                "input_vars": {
                    "customer_name": "Sneha Kulkarni",
                    "order_id": "ORD-1002",
                    "refund_status": "Not Initiated",
                },
                "expected_keywords_or_json": ["eligible", "ORD-1002", "5 business days"],
                "expected_category": "refund_eligible",
            },
            {
                "input_vars": {
                    "customer_name": "Arjun Nair",
                    "order_id": "ORD-1003",
                    "refund_status": "Ineligible (Past 30-day window)",
                },
                "expected_keywords_or_json": ["ineligible", "30-day", "ORD-1003"],
                "expected_category": "refund_ineligible",
            },
        ],
    }
]

SEED_MOCK_ORDERS = [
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


async def seed_database(session: AsyncSession) -> None:
    """Idempotently populate initial demo teams, keys, prompts, datasets, orders, and settings."""
    for team_data in SEED_TEAMS:
        existing_team = await session.get(Team, team_data["id"])
        if existing_team is None:
            session.add(Team(**team_data))

    await session.flush()

    for key_data in SEED_API_KEYS:
        existing_key = await session.get(ApiKey, key_data["id"])
        if existing_key is None:
            session.add(ApiKey(**key_data))

    for prompt_data in SEED_PROMPTS:
        versions = prompt_data["versions"]
        prompt_fields = {k: v for k, v in prompt_data.items() if k != "versions"}
        existing_prompt = await session.get(Prompt, prompt_fields["id"])
        if existing_prompt is None:
            session.add(Prompt(**prompt_fields))
            await session.flush()

        for ver_data in versions:
            existing_ver = await session.scalar(
                select(PromptVersion).where(
                    PromptVersion.prompt_id == prompt_fields["id"],
                    PromptVersion.version == ver_data["version"],
                )
            )
            if existing_ver is None:
                session.add(PromptVersion(prompt_id=prompt_fields["id"], **ver_data))

    for dataset_data in SEED_EVAL_DATASETS:
        existing_ds = await session.get(EvalDataset, dataset_data["id"])
        if existing_ds is None:
            session.add(EvalDataset(**dataset_data))

    for order_data in SEED_MOCK_ORDERS:
        existing_order = await session.get(MockOrder, order_data["order_id"])
        if existing_order is None:
            session.add(MockOrder(**order_data))

    existing_settings = await session.get(PlatformSetting, 1)
    if existing_settings is None:
        session.add(
            PlatformSetting(
                id=1,
                cache_enabled=True,
                cache_threshold=0.92,
                cache_ttl_minutes=60,
                pii_rules_json={"phone": True, "email": True, "pan": True, "aadhaar": True},
                json_repair_retries=1,
            )
        )

    await session.commit()


async def run_seed() -> None:
    """Create a database session from Settings and run seed_database."""
    settings = get_settings()
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            await seed_database(session)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_seed())
