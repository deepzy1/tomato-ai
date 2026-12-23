"""Versioned prompt registry, {{variable}} rendering, diffs, and zero-deploy live promotion."""

import difflib
import json
import logging
import re
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import AuditLog, Prompt, PromptVersion

logger = logging.getLogger(__name__)

PROMPT_PROD_KEY_PREFIX = "prompt:prod:"
PROMPT_PROD_TTL_SECONDS = 300

_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")


def extract_template_variables(*templates: str) -> list[str]:
    """Extract ordered unique `{{variable}}` tokens across prompt templates."""
    seen: set[str] = set()
    ordered: list[str] = []
    for tpl in templates:
        if not tpl:
            continue
        for match in _VAR_RE.finditer(tpl):
            token = f"{{{{{match.group(1)}}}}}"
            if token not in seen:
                seen.add(token)
                ordered.append(token)
    return ordered


def render_template(
    template: str,
    variables: dict[str, Any] | None = None,
    *,
    strict: bool = False,
) -> str:
    """Substitute `{{var}}` placeholders in `template` using `variables`."""
    ctx = variables or {}

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in ctx:
            return str(ctx[name])
        if strict:
            raise ValueError(f"Missing required prompt variable: {name}")
        return match.group(0)

    return _VAR_RE.sub(_replace, template)


def render_prompt_pair(
    system_template: str,
    user_template: str,
    variables: dict[str, Any] | None = None,
    *,
    strict: bool = False,
) -> tuple[str, str]:
    """Render both system and user templates with the provided variables."""
    return (
        render_template(system_template, variables, strict=strict),
        render_template(user_template, variables, strict=strict),
    )


def _version_sort_key(version: str) -> tuple[int, str]:
    stripped = version.strip().lower().lstrip("v")
    if stripped.isdigit():
        return (int(stripped), version)
    return (0, version)


def _serialize_version(ver: PromptVersion) -> dict[str, Any]:
    return {
        "id": str(ver.id),
        "prompt_id": ver.prompt_id,
        "version": ver.version,
        "summary": ver.summary,
        "model": ver.model,
        "temperature": float(ver.temperature),
        "system_template": ver.system_template,
        "user_template": ver.user_template,
        "created_at": ver.created_at.isoformat() if ver.created_at else None,
    }


def _serialize_prompt(prompt: Prompt) -> dict[str, Any]:
    sorted_versions = sorted(prompt.versions, key=lambda v: _version_sort_key(v.version))
    return {
        "id": prompt.id,
        "name": prompt.name,
        "description": prompt.description,
        "owner": prompt.owner,
        "production_version": prompt.production_version,
        "status": prompt.status,
        "variables": list(prompt.variables or []),
        "versions": [_serialize_version(v) for v in sorted_versions],
        "created_at": prompt.created_at.isoformat() if prompt.created_at else None,
        "updated_at": prompt.updated_at.isoformat() if prompt.updated_at else None,
    }


async def list_prompts(session: AsyncSession) -> list[dict[str, Any]]:
    """Return all registered prompts with their ordered versions."""
    rows = (
        await session.scalars(
            select(Prompt).options(selectinload(Prompt.versions)).order_by(Prompt.name.asc())
        )
    ).all()
    return [_serialize_prompt(p) for p in rows]


async def get_prompt(session: AsyncSession, name: str) -> dict[str, Any] | None:
    """Fetch a single prompt and all its versions by unique `name`."""
    prompt = await session.scalar(
        select(Prompt).options(selectinload(Prompt.versions)).where(Prompt.name == name)
    )
    if prompt is None:
        return None
    return _serialize_prompt(prompt)


async def create_prompt(
    session: AsyncSession,
    *,
    name: str,
    system_template: str,
    user_template: str,
    description: str = "",
    owner: str = "Platform Admin",
    model: str = "auto",
    temperature: float = 0.2,
    summary: str = "Initial version",
    variables: list[str] | None = None,
    status: str = "Draft",
) -> dict[str, Any]:
    """Create a new prompt with its initial `v1` version."""
    prompt_id = f"pr_{uuid4().hex[:10]}"
    detected_vars = variables or extract_template_variables(system_template, user_template)
    prompt = Prompt(
        id=prompt_id,
        name=name.strip(),
        description=description,
        owner=owner,
        production_version="v1",
        status=status,
        variables=detected_vars,
    )
    v1 = PromptVersion(
        prompt_id=prompt_id,
        version="v1",
        summary=summary,
        model=model,
        temperature=temperature,
        system_template=system_template,
        user_template=user_template,
    )
    session.add(prompt)
    await session.flush()
    session.add(v1)
    await session.commit()

    created = await get_prompt(session, prompt.name)
    assert created is not None
    return created


async def create_version(
    session: AsyncSession,
    *,
    name: str,
    system_template: str,
    user_template: str,
    summary: str = "",
    model: str = "auto",
    temperature: float = 0.2,
    version: str | None = None,
) -> dict[str, Any]:
    """Create a new immutable version (`vN`) for an existing prompt."""
    prompt = await session.scalar(
        select(Prompt).options(selectinload(Prompt.versions)).where(Prompt.name == name)
    )
    if prompt is None:
        raise ValueError(f"Prompt '{name}' not found")

    if version is None:
        max_num = 0
        for existing in prompt.versions:
            num_part = existing.version.strip().lower().lstrip("v")
            if num_part.isdigit():
                max_num = max(max_num, int(num_part))
        next_version = f"v{max_num + 1}"
    else:
        next_version = version.strip()
        if any(v.version == next_version for v in prompt.versions):
            raise ValueError(f"Version '{next_version}' already exists for prompt '{name}'")

    new_ver = PromptVersion(
        prompt_id=prompt.id,
        version=next_version,
        summary=summary,
        model=model,
        temperature=temperature,
        system_template=system_template,
        user_template=user_template,
    )
    merged_vars = list(prompt.variables or [])
    for tok in extract_template_variables(system_template, user_template):
        if tok not in merged_vars:
            merged_vars.append(tok)
    prompt.variables = merged_vars

    session.add(new_ver)
    await session.commit()
    await session.refresh(new_ver)
    return _serialize_version(new_ver)


async def diff_versions(
    session: AsyncSession,
    *,
    name: str,
    version_a: str,
    version_b: str,
) -> dict[str, Any]:
    """Compare two versions of a prompt returning unified template diffs and metadata."""
    prompt = await session.scalar(
        select(Prompt).options(selectinload(Prompt.versions)).where(Prompt.name == name)
    )
    if prompt is None:
        raise ValueError(f"Prompt '{name}' not found")

    ver_map = {v.version: v for v in prompt.versions}
    if version_a not in ver_map or version_b not in ver_map:
        raise ValueError(f"Requested versions ({version_a}, {version_b}) not found for '{name}'")

    va = ver_map[version_a]
    vb = ver_map[version_b]

    sys_diff = "\n".join(
        difflib.unified_diff(
            va.system_template.splitlines(),
            vb.system_template.splitlines(),
            fromfile=f"{name}:{version_a}/system",
            tofile=f"{name}:{version_b}/system",
            lineterm="",
        )
    )
    user_diff = "\n".join(
        difflib.unified_diff(
            va.user_template.splitlines(),
            vb.user_template.splitlines(),
            fromfile=f"{name}:{version_a}/user",
            tofile=f"{name}:{version_b}/user",
            lineterm="",
        )
    )

    return {
        "prompt": name,
        "from_version": version_a,
        "to_version": version_b,
        "model_changed": va.model != vb.model,
        "temperature_changed": float(va.temperature) != float(vb.temperature),
        "system_diff": sys_diff,
        "user_diff": user_diff,
        "versions": {
            version_a: _serialize_version(va),
            version_b: _serialize_version(vb),
        },
    }


async def promote_version(
    session: AsyncSession,
    redis_client: Any,
    *,
    name: str,
    version: str,
    actor: str = "Platform Admin",
) -> dict[str, Any]:
    """Promote `version` to live production without deployment and invalidate Redis cache."""
    prompt = await session.scalar(
        select(Prompt).options(selectinload(Prompt.versions)).where(Prompt.name == name)
    )
    if prompt is None:
        raise ValueError(f"Prompt '{name}' not found")

    target_ver = next((v for v in prompt.versions if v.version == version), None)
    if target_ver is None:
        raise ValueError(f"Version '{version}' not found for prompt '{name}'")

    previous_version = prompt.production_version
    prompt.production_version = version
    prompt.status = "Production"

    session.add(
        AuditLog(
            actor=actor,
            action="prompt.promote",
            target=f"{name}:{previous_version}->{version}",
        )
    )
    await session.commit()

    cache_key = f"{PROMPT_PROD_KEY_PREFIX}{name}"
    if redis_client is not None:
        try:
            await redis_client.delete(cache_key)
        except Exception as exc:
            logger.warning("Failed to invalidate Redis prompt cache %s: %s", cache_key, exc)

    return {
        "name": prompt.name,
        "previous_version": previous_version,
        "production_version": prompt.production_version,
        "status": prompt.status,
        "version_detail": _serialize_version(target_ver),
    }


async def get_production_prompt(
    session: AsyncSession,
    redis_client: Any,
    *,
    name: str,
) -> dict[str, Any] | None:
    """Resolve the active production prompt template (Redis-cached, DB fallback)."""
    cache_key = f"{PROMPT_PROD_KEY_PREFIX}{name}"
    if redis_client is not None:
        try:
            cached = await redis_client.get(cache_key)
            if cached:
                payload = json.loads(cached)
                payload["from_cache"] = True
                return payload
        except Exception as exc:
            logger.warning("Redis read failed for %s: %s", cache_key, exc)

    prompt = await session.scalar(
        select(Prompt).options(selectinload(Prompt.versions)).where(Prompt.name == name)
    )
    if prompt is None:
        return None

    active_ver = next(
        (v for v in prompt.versions if v.version == prompt.production_version),
        None,
    )
    if active_ver is None:
        return None

    result = {
        "prompt_id": prompt.id,
        "name": prompt.name,
        "production_version": prompt.production_version,
        "status": prompt.status,
        "variables": list(prompt.variables or []),
        "model": active_ver.model,
        "temperature": float(active_ver.temperature),
        "system_template": active_ver.system_template,
        "user_template": active_ver.user_template,
        "from_cache": False,
    }

    if redis_client is not None:
        try:
            to_cache = {k: v for k, v in result.items() if k != "from_cache"}
            await redis_client.set(
                cache_key, json.dumps(to_cache), ex=PROMPT_PROD_TTL_SECONDS
            )
        except Exception as exc:
            logger.warning("Redis write failed for %s: %s", cache_key, exc)

    return result
