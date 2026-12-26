"""2-prompt x 2-model offline evaluation runner and dataset management."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
import math
import time
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.core.pricing import calculate_cost_inr, get_model_pricing
from app.db.models import EvalDataset, EvalResult, EvalRun, Prompt
from app.prompts.service import render_prompt_pair
from app.providers.base import NormalizedChatRequest, NormalizedMessage
from app.providers.registry import ProviderRegistry

logger = logging.getLogger(__name__)

EVAL_JOBS_STREAM_KEY = "tomato:eval_jobs"
EVAL_JOBS_GROUP = "eval_workers"
EVAL_STREAM_MAXLEN = 2_000


@dataclass(frozen=True)
class EvalExecutionOutput:
    """Normalized output from a single evaluation LLM call."""

    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    resolved_model: str | None = None


EvalExecutorFn = Callable[
    [str, str, str, float],
    Awaitable[EvalExecutionOutput],
]


def _normalize_dash_text(text: str) -> str:
    return text.replace("–", "-").replace("—", "-").lower()


def score_eval_output(
    output_text: str,
    expected_keywords_or_json: Any,
) -> tuple[bool, float]:
    """Score model output against expected keyword list or expected JSON dict."""
    if not output_text or not output_text.strip():
        return False, 0.0

    if isinstance(expected_keywords_or_json, list):
        if not expected_keywords_or_json:
            return True, 1.0
        norm_out = _normalize_dash_text(output_text)
        matched = sum(
            1
            for kw in expected_keywords_or_json
            if _normalize_dash_text(str(kw)) in norm_out
        )
        score = round(matched / len(expected_keywords_or_json), 4)
        threshold = math.ceil(len(expected_keywords_or_json) * 0.6)
        return matched >= threshold, score

    if isinstance(expected_keywords_or_json, dict):
        try:
            parsed = json.loads(output_text)
        except ValueError:
            return False, 0.0
        if not isinstance(parsed, dict) or not expected_keywords_or_json:
            return False, 0.0
        matched = sum(
            1
            for k, v in expected_keywords_or_json.items()
            if k in parsed and str(parsed[k]).lower() == str(v).lower()
        )
        score = round(matched / len(expected_keywords_or_json), 4)
        return score >= 0.6, score

    return True, 1.0


async def create_dataset(
    session: AsyncSession,
    *,
    name: str,
    items: list[dict[str, Any]],
    description: str = "",
) -> EvalDataset:
    """Create and persist a golden evaluation dataset."""
    ds = EvalDataset(
        id=f"ds_{uuid4().hex[:10]}",
        name=name.strip(),
        description=description,
        items=items,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    return ds


async def list_datasets(session: AsyncSession) -> list[EvalDataset]:
    """Return all evaluation datasets."""
    return list(
        (await session.scalars(select(EvalDataset).order_by(EvalDataset.created_at.desc()))).all()
    )


async def get_dataset(session: AsyncSession, dataset_id_or_name: str) -> EvalDataset | None:
    """Resolve an EvalDataset by id or unique name."""
    ds = await session.get(EvalDataset, dataset_id_or_name)
    if ds is not None:
        return ds
    return await session.scalar(
        select(EvalDataset).where(EvalDataset.name == dataset_id_or_name)
    )


async def create_eval_run(
    session: AsyncSession,
    *,
    prompt_name_or_id: str,
    dataset_id_or_name: str,
    versions: list[str],
    models: list[str],
) -> EvalRun:
    """Validate prompt versions & dataset and create a queued EvalRun."""
    prompt = await session.scalar(
        select(Prompt)
        .options(selectinload(Prompt.versions))
        .where((Prompt.id == prompt_name_or_id) | (Prompt.name == prompt_name_or_id))
    )
    if prompt is None:
        raise ValueError(f"Prompt '{prompt_name_or_id}' not found")

    available_versions = {v.version for v in prompt.versions}
    missing_versions = [v for v in versions if v not in available_versions]
    if missing_versions:
        raise ValueError(
            f"Versions {missing_versions} not found for prompt '{prompt.name}'"
        )

    dataset = await get_dataset(session, dataset_id_or_name)
    if dataset is None:
        raise ValueError(f"Dataset '{dataset_id_or_name}' not found")

    run = EvalRun(
        id=f"eval_{uuid4().hex[:12]}",
        prompt_id=prompt.id,
        dataset_id=dataset.id,
        versions=list(versions),
        models=list(models),
        status="queued",
        summary_matrix=None,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return run


async def enqueue_eval_run(
    session: AsyncSession,
    redis_client: Any,
    *,
    prompt_name_or_id: str,
    dataset_id_or_name: str,
    versions: list[str],
    models: list[str],
) -> EvalRun:
    """Create a queued EvalRun and publish it onto the Redis `tomato:eval_jobs` stream."""
    run = await create_eval_run(
        session,
        prompt_name_or_id=prompt_name_or_id,
        dataset_id_or_name=dataset_id_or_name,
        versions=versions,
        models=models,
    )
    if redis_client is not None:
        await redis_client.xadd(
            EVAL_JOBS_STREAM_KEY,
            {"data": json.dumps({"eval_run_id": run.id})},
            maxlen=EVAL_STREAM_MAXLEN,
            approximate=True,
        )
    return run


def build_registry_executor(
    provider_registry: ProviderRegistry,
    settings: Settings,
) -> EvalExecutorFn:
    """Create an EvalExecutorFn backed by the configured ProviderRegistry adapters."""

    async def _execute(
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> EvalExecutionOutput:
        pricing = get_model_pricing(model)
        if pricing is not None:
            provider_name = pricing.provider
        else:
            lowered = model.lower()
            if lowered.startswith("gpt-"):
                provider_name = "openai"
            elif lowered.startswith("openrouter/") or "/" in lowered:
                provider_name = "openrouter"
            else:
                provider_name = "gemini"
        adapter = provider_registry.get(provider_name)
        if adapter is None:
            raise RuntimeError(f"Provider '{provider_name}' is not registered for model '{model}'")

        t0 = time.perf_counter()
        resp = await adapter.chat_completion(
            NormalizedChatRequest(
                model=model,
                messages=[
                    NormalizedMessage(role="system", content=system_prompt),
                    NormalizedMessage(role="user", content=user_prompt),
                ],
                temperature=temperature,
                max_tokens=256,
            ),
            timeout_sec=settings.PROVIDER_READ_TIMEOUT_SEC,
        )
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        content = resp.choices[0].message.content if resp.choices else ""
        return EvalExecutionOutput(
            text=content or "",
            prompt_tokens=resp.usage.prompt_tokens,
            completion_tokens=resp.usage.completion_tokens,
            latency_ms=latency_ms,
            resolved_model=resp.model or model,
        )

    return _execute


async def execute_eval_run(
    session_factory: async_sessionmaker[AsyncSession],
    eval_run_id: str,
    *,
    provider_registry: ProviderRegistry | None = None,
    settings: Settings | None = None,
    executor_fn: EvalExecutorFn | None = None,
) -> dict[str, Any]:
    """Execute a 2-prompt x 2-model evaluation run and persist results + summary matrix."""
    resolved_settings = settings or get_settings()
    if executor_fn is None:
        if provider_registry is None:
            raise ValueError("Either executor_fn or provider_registry must be supplied")
        executor_fn = build_registry_executor(provider_registry, resolved_settings)

    async with session_factory() as session:
        run = await session.get(EvalRun, eval_run_id)
        if run is None:
            raise ValueError(f"EvalRun '{eval_run_id}' not found")

        prompt = await session.scalar(
            select(Prompt)
            .options(selectinload(Prompt.versions))
            .where(Prompt.id == run.prompt_id)
        )
        dataset = await session.get(EvalDataset, run.dataset_id)
        if prompt is None or dataset is None:
            run.status = "failed"
            await session.commit()
            raise ValueError(f"Missing prompt or dataset for EvalRun '{eval_run_id}'")

        version_map = {v.version: v for v in prompt.versions}
        items: list[dict[str, Any]] = list(dataset.items or [])

        run.status = "running"
        await session.execute(delete(EvalResult).where(EvalResult.eval_run_id == run.id))
        await session.commit()

        summary_matrix: list[dict[str, Any]] = []

        try:
            for version_name in run.versions:
                ver_obj = version_map.get(version_name)
                if ver_obj is None:
                    raise ValueError(f"Version '{version_name}' missing on prompt '{prompt.name}'")

                for model_name in run.models:
                    cell_scores: list[float] = []
                    cell_passed = 0
                    cell_latencies: list[int] = []
                    cell_total_cost = Decimal("0.000000")

                    for idx, item in enumerate(items):
                        input_vars = item.get("input_vars") or {}
                        sys_prompt, usr_prompt = render_prompt_pair(
                            ver_obj.system_template,
                            ver_obj.user_template,
                            input_vars,
                        )
                        try:
                            out = await executor_fn(
                                model_name,
                                sys_prompt,
                                usr_prompt,
                                float(ver_obj.temperature),
                            )
                            passed, score = score_eval_output(
                                out.text, item.get("expected_keywords_or_json")
                            )
                            cost_inr = calculate_cost_inr(
                                model=out.resolved_model or model_name,
                                prompt_tokens=out.prompt_tokens,
                                completion_tokens=out.completion_tokens,
                                usd_to_inr_rate=resolved_settings.USD_TO_INR_RATE,
                            )
                            latency_ms = out.latency_ms
                            snippet = out.text[:500]
                        except Exception as case_exc:
                            logger.warning(
                                "Eval case failed (%s, %s, %s, case %d): %s",
                                eval_run_id,
                                version_name,
                                model_name,
                                idx,
                                case_exc,
                            )
                            passed = False
                            score = 0.0
                            cost_inr = Decimal("0.000000")
                            latency_ms = 0
                            snippet = f"ERROR: {case_exc}"[:500]

                        cell_scores.append(score)
                        if passed:
                            cell_passed += 1
                        cell_latencies.append(latency_ms)
                        cell_total_cost += cost_inr

                        session.add(
                            EvalResult(
                                eval_run_id=run.id,
                                version=version_name,
                                model=model_name,
                                case_index=idx,
                                passed=passed,
                                score=score,
                                latency_ms=latency_ms,
                                cost_inr=cost_inr,
                                output_snippet=snippet,
                            )
                        )

                    total_cases = len(items)
                    avg_accuracy = (
                        round(sum(cell_scores) / total_cases, 4) if total_cases else 0.0
                    )
                    pass_rate = (
                        round(cell_passed / total_cases, 4) if total_cases else 0.0
                    )
                    avg_latency = (
                        int(round(sum(cell_latencies) / total_cases)) if total_cases else 0
                    )
                    avg_cost = (
                        float(round(cell_total_cost / total_cases, 6))
                        if total_cases
                        else 0.0
                    )
                    summary_matrix.append(
                        {
                            "version": version_name,
                            "model": model_name,
                            "total_cases": total_cases,
                            "passed_cases": cell_passed,
                            "accuracy": avg_accuracy,
                            "pass_rate": pass_rate,
                            "avg_latency_ms": avg_latency,
                            "total_cost_inr": float(cell_total_cost),
                            "avg_cost_inr": avg_cost,
                        }
                    )

            run.status = "completed"
            run.summary_matrix = summary_matrix
            run.completed_at = datetime.now(timezone.utc)
            await session.commit()
            return {
                "id": run.id,
                "prompt_id": run.prompt_id,
                "dataset_id": run.dataset_id,
                "status": run.status,
                "versions": list(run.versions),
                "models": list(run.models),
                "summary_matrix": summary_matrix,
                "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            }
        except Exception:
            run.status = "failed"
            await session.commit()
            raise


async def get_eval_run_detail(
    session: AsyncSession, eval_run_id: str
) -> dict[str, Any] | None:
    """Fetch an EvalRun along with its individual EvalResult rows."""
    run = await session.scalar(
        select(EvalRun)
        .options(selectinload(EvalRun.results))
        .where(EvalRun.id == eval_run_id)
    )
    if run is None:
        return None

    return {
        "id": run.id,
        "prompt_id": run.prompt_id,
        "dataset_id": run.dataset_id,
        "versions": list(run.versions or []),
        "models": list(run.models or []),
        "status": run.status,
        "summary_matrix": run.summary_matrix,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "results": [
            {
                "id": str(r.id),
                "version": r.version,
                "model": r.model,
                "case_index": r.case_index,
                "passed": r.passed,
                "score": float(r.score),
                "latency_ms": r.latency_ms,
                "cost_inr": float(r.cost_inr),
                "output_snippet": r.output_snippet,
            }
            for r in sorted(
                run.results, key=lambda x: (x.version, x.model, x.case_index)
            )
        ],
    }
