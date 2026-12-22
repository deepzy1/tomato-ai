"""SQLAlchemy 2.0 ORM models for the Tomato AI Gateway Platform."""

from datetime import date, datetime
from decimal import Decimal
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    REAL,
    String,
    Text,
    UniqueConstraint,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Team(Base):
    """Tenant team configuration, routing policy, budgets, and topic guardrails."""

    __tablename__ = "teams"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    owner: Mapped[str] = mapped_column(
        String(120), nullable=False, server_default=text("'Platform Admin'")
    )
    routing_policy: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'CHEAPEST'")
    )
    rpm_limit: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("60"))
    monthly_budget_inr: Mapped[Decimal] = mapped_column(
        Numeric(12, 4), nullable=False, server_default=text("5000.0")
    )
    current_spend_inr: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0.0")
    )
    token_budget: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("10000000")
    )
    tokens_used: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    blocked_topics: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'Active'")
    )
    is_demo_seed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    api_keys: Mapped[list["ApiKey"]] = relationship(
        back_populates="team", cascade="all, delete-orphan"
    )
    traces: Mapped[list["Trace"]] = relationship(back_populates="team")
    semantic_cache_entries: Mapped[list["SemanticCache"]] = relationship(
        back_populates="team", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="team")


class ApiKey(Base):
    """Hashed Bearer API key credential scoped to a team."""

    __tablename__ = "api_keys"
    __table_args__ = (
        Index("idx_api_keys_hash", "key_hash", unique=True),
        Index("idx_api_keys_team", "team_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    team_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    key_prefix: Mapped[str] = mapped_column(String(32), nullable=False)
    rpm_limit_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'Active'")
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    request_count: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    team: Mapped["Team"] = relationship(back_populates="api_keys")
    traces: Mapped[list["Trace"]] = relationship(back_populates="api_key")


class Trace(Base):
    """Async observability and billing record per gateway request (PII-redacted)."""

    __tablename__ = "traces"
    __table_args__ = (
        Index("idx_traces_team_created", "team_id", desc("created_at")),
        Index("idx_traces_created", desc("created_at")),
        Index("idx_traces_provider", "provider"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    team_id: Mapped[str] = mapped_column(String(36), ForeignKey("teams.id"), nullable=False)
    api_key_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("api_keys.id"), nullable=True
    )
    request_route: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default=text("'/v1/chat/completions'")
    )
    requested_model: Mapped[str] = mapped_column(String(64), nullable=False)
    resolved_model: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    routing_policy: Mapped[str] = mapped_column(String(32), nullable=False)
    input_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    output_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    cost_inr: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0.0")
    )
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    gateway_overhead_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    cache_hit: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    fallback_used: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    fallback_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pii_redacted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    redacted_types: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    prompt_redacted: Mapped[str] = mapped_column(Text, nullable=False)
    response_redacted: Mapped[str] = mapped_column(Text, nullable=False)
    timeline_json: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    is_demo_seed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    team: Mapped["Team"] = relationship(back_populates="traces")
    api_key: Mapped["ApiKey | None"] = relationship(back_populates="traces")


class SemanticCache(Base):
    """Team-isolated pgvector semantic cache entries."""

    __tablename__ = "semantic_cache"
    __table_args__ = (
        Index("idx_semcache_team_expires", "team_id", "expires_at"),
        Index(
            "idx_semcache_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    team_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False
    )
    query_text_redacted: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(384), nullable=False)
    response_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    hit_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    team: Mapped["Team"] = relationship(back_populates="semantic_cache_entries")


class Prompt(Base):
    """Prompt registry entry supporting versioned templates and live promotion."""

    __tablename__ = "prompts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    owner: Mapped[str] = mapped_column(
        String(120), nullable=False, server_default=text("'Platform Admin'")
    )
    production_version: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'v1'")
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'Draft'")
    )
    variables: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    versions: Mapped[list["PromptVersion"]] = relationship(
        back_populates="prompt", cascade="all, delete-orphan"
    )
    eval_runs: Mapped[list["EvalRun"]] = relationship(back_populates="prompt")


class PromptVersion(Base):
    """Immutable version snapshot of a prompt template."""

    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint("prompt_id", "version", name="uq_prompt_versions_prompt_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    prompt_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prompts.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(16), nullable=False)
    summary: Mapped[str] = mapped_column(String(255), nullable=False, server_default=text("''"))
    model: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default=text("'auto'")
    )
    temperature: Mapped[float] = mapped_column(
        REAL, nullable=False, server_default=text("0.2")
    )
    system_template: Mapped[str] = mapped_column(Text, nullable=False)
    user_template: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    prompt: Mapped["Prompt"] = relationship(back_populates="versions")


class EvalDataset(Base):
    """Offline evaluation dataset storing structured golden test cases."""

    __tablename__ = "eval_datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    items: Mapped[list[dict[str, object]]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    eval_runs: Mapped[list["EvalRun"]] = relationship(back_populates="dataset")


class EvalRun(Base):
    """2-prompt x 2-model evaluation execution run."""

    __tablename__ = "eval_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    prompt_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prompts.id"), nullable=False
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("eval_datasets.id"), nullable=False
    )
    versions: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    models: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'queued'")
    )
    summary_matrix: Mapped[list[dict[str, object]] | None] = mapped_column(
        JSONB, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    prompt: Mapped["Prompt"] = relationship(back_populates="eval_runs")
    dataset: Mapped["EvalDataset"] = relationship(back_populates="eval_runs")
    results: Mapped[list["EvalResult"]] = relationship(
        back_populates="eval_run", cascade="all, delete-orphan"
    )


class EvalResult(Base):
    """Per-case evaluation result for a single (version, model) matrix cell."""

    __tablename__ = "eval_results"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    eval_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("eval_runs.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    case_index: Mapped[int] = mapped_column(Integer, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    score: Mapped[float] = mapped_column(REAL, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    output_snippet: Mapped[str] = mapped_column(Text, nullable=False)

    eval_run: Mapped["EvalRun"] = relationship(back_populates="results")


class MockOrder(Base):
    """Mock order records queried and updated by the Reference Refund Agent."""

    __tablename__ = "mock_orders"

    order_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    item: Mapped[str] = mapped_column(String(200), nullable=False)
    amount_inr: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    order_status: Mapped[str] = mapped_column(String(40), nullable=False)
    refund_status: Mapped[str] = mapped_column(String(80), nullable=False)
    eligible_for_new_refund: Mapped[bool] = mapped_column(Boolean, nullable=False)
    eta_days: Mapped[str] = mapped_column(String(80), nullable=False)


class PlatformSetting(Base):
    """Singleton platform configuration for semantic cache and guardrails."""

    __tablename__ = "platform_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    cache_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    cache_threshold: Mapped[float] = mapped_column(
        REAL, nullable=False, server_default=text("0.92")
    )
    cache_ttl_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("60")
    )
    pii_rules_json: Mapped[dict[str, object]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text(
            '\'{"phone": true, "email": true, "pan": true, "aadhaar": true}\'::jsonb'
        ),
    )
    json_repair_retries: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class AuditLog(Base):
    """Control-plane and system audit trail."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    team_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    target: Mapped[str] = mapped_column(String(255), nullable=False)
    source_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    team: Mapped["Team | None"] = relationship(back_populates="audit_logs")
