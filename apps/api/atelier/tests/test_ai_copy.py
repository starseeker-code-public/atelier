"""Phase 7 DoD: 3+3+3 variants, photo handled, cost logged, AI_ENABLED gate."""

import json
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from atelier.ai import service as ai_service
from atelier.ai.service import GenerationResult
from atelier.db import PlatformSessionLocal
from atelier.main import app
from atelier.models import AICall
from atelier.settings import settings

from .test_catalog import create_product_with_variant
from .util import PLATFORM_HOST, signup_owner_and_login, unique_slug

VALID_COPY = {
    "marketing_variants": ["a" * 60, "b" * 60, "c" * 60],
    "seo_titles": ["Walnut Board — oiled", "Walnut Serving Board", "Hand-cut Walnut Board"],
    "social_posts": ["Fresh from the workshop.", "A board for slow mornings.", "Cut by hand."],
}


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def fake_claude(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    calls: dict[str, Any] = {"count": 0, "kwargs": None, "text": json.dumps(VALID_COPY)}

    def fake_generate(*, title: str, description: str, image_url: str | None) -> GenerationResult:
        calls["count"] += 1
        calls["kwargs"] = {"title": title, "description": description, "image_url": image_url}
        return GenerationResult(text=calls["text"], input_tokens=1200, output_tokens=800)

    monkeypatch.setattr(ai_service, "_generate_sync", fake_generate)
    return calls


async def owner_with_product(c: AsyncClient) -> tuple[dict[str, str], dict[str, Any]]:
    slug = unique_slug("ai")
    token = await signup_owner_and_login(c, slug)
    auth = {**PLATFORM_HOST, "Authorization": f"Bearer {token}"}
    product, _ = await create_product_with_variant(c, auth, sku=f"AI-{slug}")
    r = await c.patch(
        f"/dashboard/products/{product['id']}",
        json={"primary_image_url": "https://images.example/board.jpg"},
        headers=auth,
    )
    return auth, r.json()


async def test_generates_3x3_and_logs_cost(fake_claude: dict[str, Any]) -> None:
    async with client() as c:
        auth, product = await owner_with_product(c)
        r = await c.post(f"/dashboard/products/{product['id']}/marketing-copy", headers=auth)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["cached"] is False
        for field in ("marketing_variants", "seo_titles", "social_posts"):
            assert len(body["copy"][field]) == 3

    # photo reached the model
    assert fake_claude["kwargs"]["image_url"] == "https://images.example/board.jpg"

    # cost logged: 1200 in + 800 out → 1200*1 + 800*5 = 5200 µUSD (~$0.005 target)
    async with PlatformSessionLocal() as s:
        call = (await s.scalars(select(AICall).where(AICall.product_id == product["id"]))).one()
    assert call.purpose == "marketing_copy"
    assert call.input_tokens == 1200 and call.output_tokens == 800
    assert call.cost_usd_micros == 5200


async def test_cache_hits_until_product_changes(fake_claude: dict[str, Any]) -> None:
    async with client() as c:
        auth, product = await owner_with_product(c)
        url = f"/dashboard/products/{product['id']}/marketing-copy"
        r1 = await c.post(url, headers=auth)
        r2 = await c.post(url, headers=auth)
        assert r1.json()["cached"] is False
        assert r2.json()["cached"] is True
        assert r2.json()["copy"] == r1.json()["copy"]
        assert fake_claude["count"] == 1

        # editing the product invalidates the cache (content-hash key)
        await c.patch(
            f"/dashboard/products/{product['id']}",
            json={"description": "Now with juniper oil finish."},
            headers=auth,
        )
        r3 = await c.post(url, headers=auth)
        assert r3.json()["cached"] is False
        assert fake_claude["count"] == 2


async def test_ai_disabled_hides_endpoint(
    fake_claude: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ai_enabled", False)
    async with client() as c:
        auth, product = await owner_with_product(c)
        r = await c.post(f"/dashboard/products/{product['id']}/marketing-copy", headers=auth)
    assert r.status_code == 404
    assert fake_claude["count"] == 0


async def test_invalid_model_output_is_502(fake_claude: dict[str, Any]) -> None:
    fake_claude["text"] = "Sorry, I cannot help with that."
    async with client() as c:
        auth, product = await owner_with_product(c)
        r = await c.post(f"/dashboard/products/{product['id']}/marketing-copy", headers=auth)
    assert r.status_code == 502
    assert r.json()["detail"] == "ai_invalid_response"


async def test_markdown_fenced_json_is_tolerated(fake_claude: dict[str, Any]) -> None:
    fake_claude["text"] = f"```json\n{json.dumps(VALID_COPY)}\n```"
    async with client() as c:
        auth, product = await owner_with_product(c)
        r = await c.post(f"/dashboard/products/{product['id']}/marketing-copy", headers=auth)
    assert r.status_code == 200


async def test_cannot_generate_for_foreign_product(fake_claude: dict[str, Any]) -> None:
    async with client() as c:
        _, product_a = await owner_with_product(c)
        slug_b = unique_slug("aib")
        token_b = await signup_owner_and_login(c, slug_b)
        r = await c.post(
            f"/dashboard/products/{product_a['id']}/marketing-copy",
            headers={**PLATFORM_HOST, "Authorization": f"Bearer {token_b}"},
        )
    assert r.status_code == 404
    assert fake_claude["count"] == 0
