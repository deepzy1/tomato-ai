"""Team-isolated pgvector semantic cache and pluggable embedding service."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import math
import re
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.models import PlatformSetting, SemanticCache
from app.gateway.schemas import ChatMessage

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 384
PLATFORM_SETTINGS_REDIS_KEY = "settings:platform:v1"
PLATFORM_SETTINGS_REDIS_TTL = 15

CACHE_HITS_KEY = "cache:metrics:hits"
CACHE_MISSES_KEY = "cache:metrics:misses"

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "am",
        "i",
        "we",
        "you",
        "your",
        "my",
        "our",
        "me",
        "us",
        "to",
        "for",
        "of",
        "in",
        "on",
        "at",
        "by",
        "with",
        "can",
        "could",
        "would",
        "should",
        "do",
        "does",
        "did",
        "what",
        "which",
        "who",
        "how",
        "please",
        "tell",
        "explain",
        "describe",
        "give",
        "about",
    }
)


@dataclass(frozen=True)
class RuntimePlatformConfig:
    """Resolved runtime cache & guardrail configuration from platform_settings + Settings."""

    cache_enabled: bool
    cache_threshold: float
    cache_ttl_minutes: int
    pii_rules: dict[str, bool]
    json_repair_retries: int


@dataclass(frozen=True)
class CacheLookupResult:
    """Result of a semantic cache lookup."""

    hit: bool
    response_json: dict[str, Any] | None = None
    model: str | None = None
    provider: str | None = None
    similarity: float = 0.0
    entry_id: str | None = None


def _message_text(content: str | list[dict[str, Any]] | None) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
            parts.append(str(block["text"]))
    return " ".join(parts).strip()


def extract_cache_query_text(messages: list[ChatMessage]) -> str:
    """Return the latest user message text for semantic embedding."""
    for msg in reversed(messages):
        if msg.role == "user":
            text = _message_text(msg.content).strip()
            if text:
                return text
    return ""


def build_prompt_context_hash(
    *,
    messages: list[ChatMessage],
    requested_model: str,
    routing_policy: str,
) -> str:
    """Hash system/developer context, prior turns, requested model, and routing policy."""
    last_user_idx = -1
    for idx in range(len(messages) - 1, -1, -1):
        if messages[idx].role == "user":
            last_user_idx = idx
            break

    context_turns = []
    for idx, msg in enumerate(messages):
        if idx == last_user_idx:
            continue
        context_turns.append(
            {
                "role": msg.role,
                "content": _message_text(msg.content),
            }
        )

    payload = {
        "requested_model": (requested_model or "auto").strip().lower(),
        "routing_policy": (routing_policy or "CHEAPEST").strip().upper(),
        "context_turns": context_turns,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class LocalHashEmbedder:
    """Deterministic 384-dim L2-normalized local embedder for fast offline/CI caching."""

    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        self.dim = dim

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        raw_tokens = re.findall(r"[a-z0-9_]+", text.lower())
        content_tokens = [t for t in raw_tokens if t not in _STOPWORDS]
        return content_tokens if content_tokens else raw_tokens

    def _accumulate_feature(self, vec: list[float], feature: str, weight: float) -> None:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "big") % self.dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight

    def embed(self, text: str) -> list[float]:
        """Generate a deterministic 384-dim unit vector for `text`."""
        vec = [0.0] * self.dim
        tokens = self._tokenize(text)
        if not tokens:
            vec[0] = 1.0
            return vec

        for tok in tokens:
            self._accumulate_feature(vec, f"w:{tok}", 3.0)
            if len(tok) >= 3:
                for i in range(len(tok) - 2):
                    self._accumulate_feature(vec, f"c3:{tok[i : i + 3]}", 0.6)

        for i in range(len(tokens) - 1):
            self._accumulate_feature(vec, f"bg:{tokens[i]}_{tokens[i + 1]}", 1.5)

        norm = math.sqrt(sum(v * v for v in vec))
        if norm <= 0.0:
            vec[0] = 1.0
            return vec
        return [round(v / norm, 7) for v in vec]


class EmbeddingService:
    """Pluggable 384-dim embedding generator supporting local, Gemini, and OpenAI."""

    def __init__(
        self,
        *,
        provider: str = "local",
        http_client: httpx.AsyncClient | None = None,
        openai_api_key: str | None = None,
        gemini_api_key: str | None = None,
        timeout_sec: float = 0.25,
    ) -> None:
        self._provider = (provider or "local").strip().lower()
        self._http_client = http_client
        self._openai_api_key = (openai_api_key or "").strip()
        self._gemini_api_key = (gemini_api_key or "").strip()
        self._timeout_sec = timeout_sec
        self._local = LocalHashEmbedder(EMBEDDING_DIM)

    async def embed_text(self, text: str) -> list[float]:
        """Return a 384-dim normalized embedding, failing over to local on timeout/error."""
        if self._provider == "openai" and self._openai_api_key and self._http_client is not None:
            vec = await self._embed_openai(text)
            if vec is not None:
                return vec

        if self._provider == "gemini" and self._gemini_api_key and self._http_client is not None:
            vec = await self._embed_gemini(text)
            if vec is not None:
                return vec

        return self._local.embed(text)

    async def _embed_openai(self, text: str) -> list[float] | None:
        assert self._http_client is not None
        try:
            resp = await self._http_client.post(
                "https://api.openai.com/v1/embeddings",
                headers={
                    "Authorization": f"Bearer {self._openai_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "text-embedding-3-small",
                    "input": text,
                    "dimensions": EMBEDDING_DIM,
                },
                timeout=self._timeout_sec,
            )
            if resp.status_code >= 400:
                logger.warning("OpenAI embedding failed (%s): %s", resp.status_code, resp.text)
                return None
            data = resp.json()
            vec = data["data"][0]["embedding"]
            if len(vec) == EMBEDDING_DIM:
                return [float(x) for x in vec]
        except Exception as exc:
            logger.warning("OpenAI embedding error (failing over to local): %r", exc)
        return None

    async def _embed_gemini(self, text: str) -> list[float] | None:
        assert self._http_client is not None
        for model_name in ("gemini-embedding-001", "text-embedding-004"):
            try:
                resp = await self._http_client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:embedContent",
                    headers={
                        "x-goog-api-key": self._gemini_api_key,
                        "Content-Type": "application/json",
                    },
                    json={
                        "content": {"parts": [{"text": text}]},
                        "outputDimensionality": EMBEDDING_DIM,
                    },
                    timeout=self._timeout_sec,
                )
                if resp.status_code == 404:
                    continue
                if resp.status_code >= 400:
                    logger.warning("Gemini embedding failed (%s): %s", resp.status_code, resp.text)
                    return None
                data = resp.json()
                vec = (data.get("embedding") or {}).get("values") or []
                if len(vec) == EMBEDDING_DIM:
                    return [float(x) for x in vec]
            except Exception as exc:
                logger.warning("Gemini embedding error on %s: %r", model_name, exc)
                return None
        return None


async def get_runtime_platform_config(
    *,
    settings: Settings,
    redis_client: Any,
    session_factory: async_sessionmaker[AsyncSession],
) -> RuntimePlatformConfig:
    """Load singleton platform_settings with short-TTL Redis caching."""
    try:
        cached = await redis_client.get(PLATFORM_SETTINGS_REDIS_KEY)
        if cached:
            data = json.loads(cached)
            return RuntimePlatformConfig(
                cache_enabled=bool(data["cache_enabled"]) and settings.SEMANTIC_CACHE_ENABLED,
                cache_threshold=float(data["cache_threshold"]),
                cache_ttl_minutes=int(data["cache_ttl_minutes"]),
                pii_rules={k: bool(v) for k, v in (data.get("pii_rules") or {}).items()},
                json_repair_retries=int(data["json_repair_retries"]),
            )
    except Exception as exc:
        logger.warning("Failed to read platform settings from Redis: %s", exc)

    row: PlatformSetting | None = None
    try:
        async with session_factory() as session:
            row = await session.get(PlatformSetting, 1)
    except Exception as exc:
        logger.warning("Failed to load platform_settings from Postgres: %s", exc)

    if row is not None:
        config = RuntimePlatformConfig(
            cache_enabled=bool(row.cache_enabled) and settings.SEMANTIC_CACHE_ENABLED,
            cache_threshold=float(row.cache_threshold),
            cache_ttl_minutes=int(row.cache_ttl_minutes),
            pii_rules={k: bool(v) for k, v in (row.pii_rules_json or {}).items()},
            json_repair_retries=int(row.json_repair_retries),
        )
    else:
        config = RuntimePlatformConfig(
            cache_enabled=settings.SEMANTIC_CACHE_ENABLED,
            cache_threshold=settings.SEMANTIC_CACHE_THRESHOLD,
            cache_ttl_minutes=settings.SEMANTIC_CACHE_TTL_MINUTES,
            pii_rules={"phone": True, "email": True, "aadhaar": True, "pan": True},
            json_repair_retries=settings.JSON_REPAIR_MAX_RETRIES,
        )

    try:
        await redis_client.set(
            PLATFORM_SETTINGS_REDIS_KEY,
            json.dumps(
                {
                    "cache_enabled": config.cache_enabled,
                    "cache_threshold": config.cache_threshold,
                    "cache_ttl_minutes": config.cache_ttl_minutes,
                    "pii_rules": config.pii_rules,
                    "json_repair_retries": config.json_repair_retries,
                }
            ),
            ex=PLATFORM_SETTINGS_REDIS_TTL,
        )
    except Exception:
        pass

    return config


def should_bypass_cache(
    payload: Any,
    *,
    cache_header: str | None = None,
    cache_enabled: bool = True,
) -> tuple[bool, str | None]:
    """Determine if semantic cache must be bypassed for safety or caller preference."""
    if not cache_enabled:
        return True, "cache_disabled"

    if cache_header and any(
        token in cache_header.lower() for token in ("bypass", "no-cache", "no-store")
    ):
        return True, "header_bypass"

    if getattr(payload, "tools", None):
        return True, "tools_present"

    for msg in getattr(payload, "messages", []):
        if getattr(msg, "role", "").lower() == "tool" or getattr(msg, "tool_calls", None):
            return True, "tool_history"

    temp = getattr(payload, "temperature", None)
    if temp is not None and temp > 0.7:
        return True, "high_temperature"

    if getattr(payload, "response_format", None) is not None:
        return True, "structured_output"

    if not extract_cache_query_text(getattr(payload, "messages", [])):
        return True, "empty_query"

    return False, None


class SemanticCacheService:
    """Manages team-isolated pgvector cache lookups, writes, TTL, and hit/miss metrics."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: Any,
        embedder: EmbeddingService,
    ) -> None:
        self._session_factory = session_factory
        self._redis = redis_client
        self._embedder = embedder

    @staticmethod
    def _team_hits_key(team_id: str) -> str:
        return f"cache:metrics:team:{team_id}:hits"

    @staticmethod
    def _team_misses_key(team_id: str) -> str:
        return f"cache:metrics:team:{team_id}:misses"

    async def _record_metric(self, team_id: str, *, hit: bool) -> None:
        global_key = CACHE_HITS_KEY if hit else CACHE_MISSES_KEY
        team_key = self._team_hits_key(team_id) if hit else self._team_misses_key(team_id)
        try:
            pipe = self._redis.pipeline()
            pipe.incr(global_key)
            pipe.incr(team_key)
            await pipe.execute()
        except Exception as exc:
            logger.warning("Failed to record cache metric: %s", exc)

    async def lookup(
        self,
        *,
        team_id: str,
        messages: list[ChatMessage],
        requested_model: str,
        routing_policy: str,
        threshold: float = 0.92,
    ) -> CacheLookupResult:
        """Query pgvector strictly scoped to `team_id`, `prompt_context_hash`, and TTL."""
        query_text = extract_cache_query_text(messages)
        if not query_text:
            return CacheLookupResult(hit=False)

        ctx_hash = build_prompt_context_hash(
            messages=messages,
            requested_model=requested_model,
            routing_policy=routing_policy,
        )
        embedding = await self._embedder.embed_text(query_text)
        distance_expr = SemanticCache.embedding.cosine_distance(embedding)
        similarity_expr = (1.0 - distance_expr).label("similarity")

        try:
            async with self._session_factory() as session:
                row = (
                    await session.execute(
                        select(
                            SemanticCache.id,
                            SemanticCache.response_json,
                            SemanticCache.model,
                            SemanticCache.provider,
                            similarity_expr,
                        )
                        .where(
                            SemanticCache.team_id == team_id,
                            SemanticCache.prompt_context_hash == ctx_hash,
                            SemanticCache.expires_at > func.now(),
                        )
                        .order_by(distance_expr.asc())
                        .limit(1)
                    )
                ).first()

                if row is not None and float(row.similarity) >= float(threshold):
                    await session.execute(
                        update(SemanticCache)
                        .where(SemanticCache.id == row.id)
                        .values(hit_count=SemanticCache.hit_count + 1)
                    )
                    await session.commit()
                    await self._record_metric(team_id, hit=True)
                    return CacheLookupResult(
                        hit=True,
                        response_json=dict(row.response_json),
                        model=row.model,
                        provider=row.provider,
                        similarity=float(row.similarity),
                        entry_id=str(row.id),
                    )
        except Exception as exc:
            logger.warning("Semantic cache lookup failed (failing open): %s", exc)
            return CacheLookupResult(hit=False)

        await self._record_metric(team_id, hit=False)
        return CacheLookupResult(hit=False)

    async def store(
        self,
        *,
        team_id: str,
        messages: list[ChatMessage],
        requested_model: str,
        routing_policy: str,
        response_json: dict[str, Any],
        resolved_model: str,
        provider: str,
        ttl_minutes: int = 30,
    ) -> str | None:
        """Persist a redacted, team-isolated semantic cache entry with TTL."""
        query_text = extract_cache_query_text(messages)
        if not query_text:
            return None

        ctx_hash = build_prompt_context_hash(
            messages=messages,
            requested_model=requested_model,
            routing_policy=routing_policy,
        )
        embedding = await self._embedder.embed_text(query_text)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=max(1, int(ttl_minutes)))

        entry = SemanticCache(
            team_id=team_id,
            query_text_redacted=query_text,
            prompt_context_hash=ctx_hash,
            embedding=embedding,
            response_json=response_json,
            model=resolved_model,
            provider=provider,
            hit_count=0,
            expires_at=expires_at,
        )

        try:
            async with self._session_factory() as session:
                session.add(entry)
                await session.commit()
                return str(entry.id)
        except Exception as exc:
            logger.warning("Semantic cache store failed: %s", exc)
            return None

    async def get_stats(self, *, team_id: str | None = None) -> dict[str, Any]:
        """Return semantic cache hits, misses, hit_rate, and active entry count."""
        hits_key = self._team_hits_key(team_id) if team_id else CACHE_HITS_KEY
        misses_key = self._team_misses_key(team_id) if team_id else CACHE_MISSES_KEY

        try:
            raw_hits, raw_misses = await self._redis.mget(hits_key, misses_key)
            hits = int(raw_hits or 0)
            misses = int(raw_misses or 0)
        except Exception:
            hits, misses = 0, 0

        total = hits + misses
        hit_rate = round(hits / total, 4) if total > 0 else 0.0

        async with self._session_factory() as session:
            stmt = select(func.count(SemanticCache.id)).where(
                SemanticCache.expires_at > func.now()
            )
            if team_id:
                stmt = stmt.where(SemanticCache.team_id == team_id)
            active_entries = int(await session.scalar(stmt) or 0)

        return {
            "hits": hits,
            "misses": misses,
            "hit_rate": hit_rate,
            "active_entries": active_entries,
        }

    async def invalidate(
        self,
        *,
        team_id: str | None = None,
        entry_id: str | None = None,
    ) -> int:
        """Delete cache entries (by entry_id, by team_id, or all) and return deleted count."""
        async with self._session_factory() as session:
            stmt = delete(SemanticCache)
            if entry_id is not None:
                stmt = stmt.where(SemanticCache.id == UUID(entry_id))
            elif team_id is not None:
                stmt = stmt.where(SemanticCache.team_id == team_id)
            result = await session.execute(stmt)
            await session.commit()
            return int(result.rowcount or 0)
