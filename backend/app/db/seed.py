"""Idempotent database seed script for Tomato AI demo and reference data."""

import asyncio
from datetime import date
from decimal import Decimal
import logging

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings, is_production_env, redact_url_credentials
from app.core.security import API_KEY_PREFIX, generate_api_key, hash_api_key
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

_ADDITIONAL_DEMO_TEAM_SPECS = [
    ("tm_prod_08", "Payments Risk", "Transaction anomaly scoring and chargeback triage.", "Aarav Kulkarni", "BEST_QUALITY", 180, "18000.0000", "6300.000000", 14_000_000, 4_900_000, ["gambling", "unapproved_financial_advice"], "Active"),
    ("tm_prod_09", "Catalog Search", "Semantic query expansion and attribute enrichment.", "Divya Menon", "FASTEST", 400, "16000.0000", "5400.000000", 16_000_000, 5_400_000, ["violence"], "Active"),
    ("tm_prod_10", "Checkout Assistant", "Cart recovery prompts and payment guidance.", "Karan Malhotra", "FASTEST", 320, "14000.0000", "4100.000000", 14_000_000, 4_100_000, ["competitor_pricing", "gambling"], "Active"),
    ("tm_prod_11", "Logistics Dispatch", "Route exception summaries and hub escalations.", "Neha Joshi", "CHEAPEST", 220, "12000.0000", "3800.000000", 12_000_000, 3_800_000, ["violence"], "Active"),
    ("tm_prod_12", "Fraud Detection", "Account takeover detection and KYC review.", "Arjun Bansal", "BEST_QUALITY", 260, "25000.0000", "11200.000000", 22_000_000, 9_800_000, ["gambling", "unapproved_financial_advice"], "Active"),
    ("tm_prod_13", "Seller Onboarding", "Catalog compliance checks and onboarding Q&A.", "Pooja Verma", "CHEAPEST", 140, "9000.0000", "2950.000000", 9_000_000, 2_950_000, ["competitor_pricing"], "Active"),
    ("tm_prod_14", "Merchant Support", "Payout clarifications and settlement ticket triage.", "Rahul Sengupta", "FASTEST", 240, "15000.0000", "6100.000000", 15_000_000, 6_100_000, ["unapproved_financial_advice"], "Active"),
    ("tm_prod_15", "Trust & Safety", "Review moderation and policy enforcement classifiers.", "Shruti Kapoor", "BEST_QUALITY", 200, "18000.0000", "15100.000000", 16_000_000, 13_400_000, ["violence", "political_endorsement"], "Near Limit"),
    ("tm_prod_16", "Pricing Intelligence", "Margin guardrails and promotional elasticity briefs.", "Nikhil Agarwal", "BEST_QUALITY", 120, "11000.0000", "3200.000000", 10_000_000, 3_200_000, ["competitor_pricing"], "Active"),
    ("tm_prod_17", "Ad Creative Studio", "Sponsored listing headlines and festive copy.", "Tanvi Deshpande", "BEST_QUALITY", 160, "13000.0000", "4750.000000", 12_000_000, 4_500_000, ["political_endorsement", "violence"], "Active"),
    ("tm_prod_18", "Supply Chain Ops", "Supplier delay digests and replenishment alerts.", "Varun Bhatia", "CHEAPEST", 150, "8500.0000", "2400.000000", 8_000_000, 2_400_000, ["gambling"], "Active"),
    ("tm_prod_19", "Inventory Forecasting", "Seasonal demand anomaly explanations.", "Ishita Chatterjee", "BEST_QUALITY", 90, "10000.0000", "3600.000000", 9_000_000, 3_100_000, ["unapproved_financial_advice"], "Active"),
    ("tm_prod_20", "Voice Support Bot", "Real-time IVR transcripts and intent resolution.", "Manish Tiwari", "FASTEST", 350, "22000.0000", "9400.000000", 24_000_000, 10_200_000, ["violence", "personal_medical_advice"], "Active"),
    ("tm_prod_21", "Mobile Growth", "Push notification variants and onboarding nudges.", "Sneha Reddy", "CHEAPEST", 180, "7500.0000", "1950.000000", 7_000_000, 1_950_000, ["gambling", "political_endorsement"], "Active"),
    ("tm_prod_22", "Loyalty & Rewards", "Membership tier queries and cashback explanations.", "Deepak Choudhary", "CHEAPEST", 140, "6000.0000", "5100.000000", 6_000_000, 5_100_000, ["gambling"], "Near Limit"),
    ("tm_prod_23", "Partner Integrations", "Webhook payload mapping and partner API docs Q&A.", "Ritu Saxena", "FASTEST", 200, "12000.0000", "4300.000000", 11_000_000, 4_000_000, ["competitor_pricing"], "Active"),
    ("tm_prod_24", "Legal & Compliance", "Contract clause extraction and DPDP policy checks.", "Sanjay Kulkarni", "BEST_QUALITY", 60, "9500.0000", "2150.000000", 6_000_000, 1_600_000, ["unapproved_financial_advice", "political_endorsement"], "Active"),
    ("tm_prod_25", "Data Platform", "SQL lineage explanations and pipeline alert triage.", "Aditi Ghosh", "BEST_QUALITY", 210, "16000.0000", "5800.000000", 16_000_000, 5_200_000, ["gambling"], "Active"),
    ("tm_prod_26", "Platform SRE", "Incident timeline summaries and runbook lookups.", "Harshvardhan Patil", "FASTEST", 280, "14000.0000", "4900.000000", 14_000_000, 4_900_000, ["violence"], "Active"),
    ("tm_prod_27", "Developer Experience", "Internal SDK doc search and changelog synthesis.", "Kavya Subramanian", "BEST_QUALITY", 190, "12500.0000", "3750.000000", 12_000_000, 3_500_000, ["gambling"], "Active"),
    ("tm_prod_28", "Security Operations", "Vulnerability triage and SIEM alert enrichment.", "Pranav Gokhale", "BEST_QUALITY", 150, "20000.0000", "7200.000000", 15_000_000, 5_800_000, ["violence", "gambling"], "Active"),
    ("tm_prod_29", "QA Automation", "Synthetic test case generation and regression triage.", "Nandini Pillai", "CHEAPEST", 300, "6500.0000", "2100.000000", 10_000_000, 3_300_000, ["violence"], "Active"),
    ("tm_prod_30", "Localization Hub", "Regional Indian language storefront translations.", "Gaurav Mishra", "CHEAPEST", 170, "8000.0000", "2650.000000", 9_000_000, 2_900_000, ["political_endorsement"], "Active"),
    ("tm_prod_31", "Recommendations AI", "Personalized bundle explanations and ranking copy.", "Swati Krishnan", "FASTEST", 380, "24000.0000", "10800.000000", 25_000_000, 11_400_000, ["competitor_pricing"], "Active"),
    ("tm_prod_32", "Billing & Tax", "GST invoice parsing and credit-note reconciliation.", "Vivek Nambiar", "BEST_QUALITY", 100, "10000.0000", "3100.000000", 8_000_000, 2_700_000, ["unapproved_financial_advice"], "Active"),
    ("tm_prod_33", "Procurement", "Vendor quote comparison and PO summary drafts.", "Megha Singhal", "CHEAPEST", 80, "5500.0000", "1450.000000", 5_000_000, 1_450_000, ["gambling"], "Active"),
    ("tm_prod_34", "Enterprise Sales", "RFP response drafting and account research briefs.", "Rajeshwari Hegde", "BEST_QUALITY", 160, "15000.0000", "6400.000000", 14_000_000, 5_600_000, ["competitor_pricing"], "Active"),
    ("tm_prod_35", "Customer Insights", "NPS survey clustering and theme extraction.", "Tarun Bhardwaj", "CHEAPEST", 130, "7000.0000", "2300.000000", 7_000_000, 2_300_000, ["personal_medical_advice"], "Active"),
    ("tm_prod_36", "Knowledge Base", "Help-center article drafting and FAQ updates.", "Pallavi Deshmukh", "FASTEST", 220, "9000.0000", "3150.000000", 10_000_000, 3_500_000, ["political_endorsement"], "Active"),
    ("tm_prod_37", "Courier Tracking", "Last-mile delay notifications and ETA rewrites.", "Saurabh Jain", "FASTEST", 260, "8500.0000", "7100.000000", 9_000_000, 7_400_000, ["violence"], "Near Limit"),
    ("tm_prod_38", "Returns Processing", "Return reason classification and inspection notes.", "Ankita Sinha", "CHEAPEST", 190, "7500.0000", "2800.000000", 8_000_000, 2_800_000, ["gambling"], "Active"),
    ("tm_prod_39", "Vendor Portal", "Seller policy assistant and dispute summaries.", "Kunal Chopra", "CHEAPEST", 110, "5000.0000", "1650.000000", 5_000_000, 1_650_000, ["competitor_pricing"], "Active"),
    ("tm_prod_40", "Legacy Batch Sandbox", "Deprecated nightly summarization batch job.", "Devendra Rawat", "CHEAPEST", 40, "3000.0000", "3180.000000", 2_000_000, 1_950_000, ["gambling", "violence"], "Suspended"),
    ("tm_prod_41", "Growth Experiments", "A/B copy generation and landing page summaries.", "Shreya Banerjee", "FASTEST", 210, "11000.0000", "3900.000000", 11_000_000, 3_900_000, ["political_endorsement"], "Active"),
    ("tm_prod_42", "Voice Commerce", "Multilingual voice-cart intent and order lookup.", "Aditya Kulkarni", "FASTEST", 290, "17500.0000", "6250.000000", 18_000_000, 6_400_000, ["violence", "gambling"], "Active"),
    ("tm_prod_43", "Fraud Analytics", "Post-incident fraud pattern clustering and memos.", "Simran Kaur", "BEST_QUALITY", 140, "14500.0000", "4850.000000", 12_000_000, 4_100_000, ["unapproved_financial_advice"], "Active"),
    ("tm_prod_44", "Marketplace Trust", "Counterfeit listing detection and seller warnings.", "Yashwant Verma", "BEST_QUALITY", 175, "13500.0000", "4400.000000", 13_000_000, 4_200_000, ["violence", "competitor_pricing"], "Active"),
]

SEED_TEAMS.extend(
    {
        "id": team_id,
        "name": name,
        "description": description,
        "owner": owner,
        "routing_policy": policy,
        "rpm_limit": rpm,
        "monthly_budget_inr": Decimal(budget_inr),
        "current_spend_inr": Decimal(spend_inr),
        "token_budget": token_budget,
        "tokens_used": tokens_used,
        "blocked_topics": blocked_topics,
        "status": status,
        "is_demo_seed": True,
    }
    for (
        team_id,
        name,
        description,
        owner,
        policy,
        rpm,
        budget_inr,
        spend_inr,
        token_budget,
        tokens_used,
        blocked_topics,
        status,
    ) in _ADDITIONAL_DEMO_TEAM_SPECS
)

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

_INSECURE_DEMO_KEY_HASHES = frozenset(item["key_hash"] for item in SEED_API_KEYS)
_SEED_ADVISORY_LOCK_ID = 84291045

logger = logging.getLogger(__name__)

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


async def seed_database(
    session: AsyncSession,
    *,
    production: bool | None = None,
) -> dict[str, int]:
    """Idempotently populate initial demo teams, keys, prompts, datasets, orders, and settings."""
    is_prod = is_production_env() if production is None else production
    counts: dict[str, int] = {
        "teams": 0,
        "api_keys": 0,
        "rotated_insecure_keys": 0,
        "prompts": 0,
        "prompt_versions": 0,
        "eval_datasets": 0,
        "mock_orders": 0,
        "platform_settings": 0,
    }

    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        await session.execute(text(f"SELECT pg_advisory_xact_lock({_SEED_ADVISORY_LOCK_ID})"))

    for team_data in SEED_TEAMS:
        existing_team = await session.scalar(
            select(Team).where(
                or_(Team.id == team_data["id"], Team.name == team_data["name"])
            )
        )
        if existing_team is None:
            session.add(Team(**team_data))
            counts["teams"] += 1

    await session.flush()

    for key_data in SEED_API_KEYS:
        existing_key = await session.get(ApiKey, key_data["id"])
        if existing_key is None:
            payload = dict(key_data)
            if is_prod:
                # Never expose hardcoded repository tokens in production; assign a discarded
                # cryptographically random SHA-256 hash so showcase rows cannot authenticate.
                payload["key_hash"] = hash_api_key(generate_api_key())
            session.add(ApiKey(**payload))
            counts["api_keys"] += 1
        elif is_prod and existing_key.key_hash in _INSECURE_DEMO_KEY_HASHES:
            existing_key.key_hash = hash_api_key(generate_api_key())
            counts["rotated_insecure_keys"] += 1

    for prompt_data in SEED_PROMPTS:
        versions = prompt_data["versions"]
        prompt_fields = {k: v for k, v in prompt_data.items() if k != "versions"}
        existing_prompt = await session.scalar(
            select(Prompt).where(
                or_(
                    Prompt.id == prompt_fields["id"],
                    Prompt.name == prompt_fields["name"],
                )
            )
        )
        if existing_prompt is None:
            session.add(Prompt(**prompt_fields))
            await session.flush()
            counts["prompts"] += 1
            target_prompt_id = prompt_fields["id"]
        else:
            target_prompt_id = existing_prompt.id

        for ver_data in versions:
            existing_ver = await session.scalar(
                select(PromptVersion).where(
                    PromptVersion.prompt_id == target_prompt_id,
                    PromptVersion.version == ver_data["version"],
                )
            )
            if existing_ver is None:
                session.add(PromptVersion(prompt_id=target_prompt_id, **ver_data))
                counts["prompt_versions"] += 1

    for dataset_data in SEED_EVAL_DATASETS:
        existing_ds = await session.scalar(
            select(EvalDataset).where(
                or_(
                    EvalDataset.id == dataset_data["id"],
                    EvalDataset.name == dataset_data["name"],
                )
            )
        )
        if existing_ds is None:
            session.add(EvalDataset(**dataset_data))
            counts["eval_datasets"] += 1

    for order_data in SEED_MOCK_ORDERS:
        existing_order = await session.get(MockOrder, order_data["order_id"])
        if existing_order is None:
            session.add(MockOrder(**order_data))
            counts["mock_orders"] += 1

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
        counts["platform_settings"] += 1

    await session.commit()
    return counts


async def run_seed() -> None:
    """Create a database session from Settings and run seed_database."""
    settings = get_settings()
    is_prod = is_production_env(settings)
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            counts = await seed_database(session, production=is_prod)
        logger.info(
            "Seed completed (mode=%s): %s",
            "production" if is_prod else "development",
            counts,
        )
    except Exception as exc:
        logger.error(
            "Seed failed (%s): %s",
            type(exc).__name__,
            redact_url_credentials(str(exc)),
        )
        raise
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)-5.5s [%(name)s] %(message)s",
    )
    try:
        asyncio.run(run_seed())
    except Exception as exc:
        raise SystemExit(1) from exc
