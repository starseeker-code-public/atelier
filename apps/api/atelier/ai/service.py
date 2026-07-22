"""AI marketing copy via Claude Haiku (brief §12).

Synchronous call (the artisan is waiting), cached 24 h in Redis keyed by a
content hash of what the model actually saw (title, description, image URL) —
editing the product invalidates the cache naturally. Every real call is cost-
logged in ai_calls. The raw SDK call is a seam so tests never hit the network.
"""

import asyncio
import hashlib
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import anthropic
from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AICall, Product
from ..redis import redis
from ..settings import settings

CACHE_TTL_SECONDS = 86_400

PROMPT = """\
You are a marketing copywriter for an indie artisan e-commerce store. Read the product \
description and look at the photo if provided.

Output ONLY JSON, no prose, exactly this shape:
{
  "marketing_variants": ["...", "...", "..."],
  "seo_titles": ["...", "...", "..."],
  "social_posts": ["...", "...", "..."]
}

Constraints:
- Marketing variants: 50-80 words each, evocative, no superlatives, no "best", no "perfect".
- SEO titles: under 60 chars, contain the product type and a defining attribute.
- Social posts: 1-2 short sentences, mobile-friendly, no emojis unless the artisan's brand \
uses them.
- Never invent attributes (color, size, material) that aren't in the input.
- Never claim certifications, awards, or origin not stated.
"""


class MarketingCopy(BaseModel):
    marketing_variants: list[str] = Field(min_length=3, max_length=3)
    seo_titles: list[str] = Field(min_length=3, max_length=3)
    social_posts: list[str] = Field(min_length=3, max_length=3)


@dataclass(frozen=True)
class GenerationResult:
    text: str
    input_tokens: int
    output_tokens: int


def _generate_sync(*, title: str, description: str, image_url: str | None) -> GenerationResult:
    if not settings.anthropic_api_key:
        raise HTTPException(status_code=503, detail="ai_not_configured")
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    content: list[dict[str, Any]] = [
        {"type": "text", "text": f"Product title: {title}\n\nProduct description:\n{description}"}
    ]
    if image_url:
        content.append({"type": "image", "source": {"type": "url", "url": image_url}})
    message = client.messages.create(
        model=settings.ai_model,
        max_tokens=2048,
        system=PROMPT,
        messages=[{"role": "user", "content": content}],  # type: ignore[typeddict-item]
    )
    text = "".join(block.text for block in message.content if block.type == "text")
    return GenerationResult(
        text=text,
        input_tokens=message.usage.input_tokens,
        output_tokens=message.usage.output_tokens,
    )


def _parse_copy(raw: str) -> MarketingCopy:
    """Tolerate markdown fences / stray prose around the JSON object."""
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end <= start:
        raise HTTPException(status_code=502, detail="ai_invalid_response")
    try:
        return MarketingCopy.model_validate(json.loads(raw[start : end + 1]))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(status_code=502, detail="ai_invalid_response") from exc


def _cache_key(product: Product) -> str:
    content = json.dumps(
        [product.title, product.description, product.primary_image_url], ensure_ascii=False
    )
    return f"ai:copy:{product.id}:{hashlib.sha256(content.encode()).hexdigest()[:24]}"


async def generate_marketing_copy(
    session: AsyncSession, *, tenant_id: UUID, product: Product
) -> tuple[MarketingCopy, bool]:
    """Returns (copy, cached). Never auto-publishes — the artisan mediates."""
    if not settings.ai_enabled:
        raise HTTPException(status_code=404, detail="ai_disabled")

    key = _cache_key(product)
    cached = await redis.get(key)
    if cached is not None:
        return MarketingCopy.model_validate_json(cached), True

    result = await asyncio.to_thread(
        _generate_sync,
        title=product.title,
        description=product.description,
        image_url=product.primary_image_url,
    )
    copy = _parse_copy(result.text)

    session.add(
        AICall(
            tenant_id=tenant_id,
            product_id=product.id,
            purpose="marketing_copy",
            model=settings.ai_model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd_micros=(
                result.input_tokens * settings.ai_input_cost_micros_per_token
                + result.output_tokens * settings.ai_output_cost_micros_per_token
            ),
        )
    )
    await session.flush()
    # Commit BEFORE caching: if the cache were written first and the commit
    # failed, every later request would cache-hit and the paid model call
    # would never be cost-logged. (Teardown commit becomes a no-op.)
    await session.commit()
    await redis.set(key, copy.model_dump_json(), ex=CACHE_TTL_SECONDS)
    return copy, False
