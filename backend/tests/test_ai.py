import asyncio
import json

import pytest
from fastapi import HTTPException

from app import ai
from app.db import one
from app.schemas import DraftInput, SearchFilters, SearchInput


class TestProvider(ai.AIProvider):
    __test__ = False
    name = "test"
    base_url = "test"
    chat_model = "fixture-chat"
    embed_model = "fixture-embed"

    def __init__(self, outputs, delay=0):
        self.outputs = iter(outputs)
        self.delay = delay
        self.calls = 0

    async def generate_structured(self, system, payload, schema):
        self.calls += 1
        await asyncio.sleep(self.delay)
        return next(self.outputs)

    async def embed(self, texts):
        return [[0.4, 0.8, 0.2] for _ in texts]


@pytest.mark.asyncio
async def test_search_repairs_json_and_only_returns_database_listings(db, monkeypatch):
    async with db.connection() as conn:
        product = await one(conn, """
            INSERT INTO products (title,description,category,listing_type,price,stock)
            VALUES ('Oak chair','Solid oak','furniture','fixed',250,1) RETURNING id
        """)
    provider = TestProvider(["{invalid", json.dumps({"category": "furniture", "keywords": "seat", "max_price": 300})])
    monkeypatch.setattr(ai, "pool", db)
    monkeypatch.setattr(ai, "get_provider", lambda: provider)
    assert await ai.index_catalogue() == 1
    result = await ai.ai_search(SearchInput(query="solid seating under 300"))
    assert result["provider"] == "test"
    assert not result["fallback"]
    assert result["filters"]["max_price"] == "300"
    assert [item["id"] for item in result["items"]] == [product["id"]]
    assert result["items"][0]["semantic"] > 0.99
    assert provider.calls == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", [None, "invalid", "slow"])
async def test_search_falls_back_to_real_keyword_results(db, monkeypatch, provider):
    async with db.connection() as conn:
        await conn.execute("""
            INSERT INTO products (title,description,category,listing_type,price,stock)
            VALUES ('Oak chair','Solid oak','furniture','fixed',250,1)
        """)
    provider = {
        None: None,
        "invalid": TestProvider(['{"max_price": -1}', '{"max_price": -1}']),
        "slow": TestProvider(["{}"], delay=2),
    }[provider]
    monkeypatch.setattr(ai, "pool", db)
    monkeypatch.setattr(ai, "get_provider", lambda: provider)
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "0.1")
    result = await ai.ai_search(SearchInput(query="oak chair under 500"))
    assert result["fallback"]
    assert result["items"][0]["title"] == "Oak chair"


@pytest.mark.asyncio
async def test_listing_draft_is_validated_and_never_persisted(db, monkeypatch):
    valid = {"title": "Oak side table", "description": "Solid oak", "category": "furniture",
             "tags": ["oak"], "specs": {"Material": "Oak"}}
    failure = {**valid, "category": "fabricated_category"}
    provider = TestProvider([json.dumps(failure), json.dumps(valid)])
    monkeypatch.setattr(ai, "pool", db)
    monkeypatch.setattr(ai, "get_provider", lambda: provider)
    result = await ai.listing_draft(DraftInput(notes="Solid oak side table"))
    assert result["draft"].model_dump() == valid
    async with db.connection() as conn:
        assert (await one(conn, "SELECT count(*) FROM products"))["count"] == 0
    monkeypatch.setattr(ai, "get_provider", lambda: None)
    with pytest.raises(HTTPException) as exc:
        await ai.listing_draft(DraftInput(notes="Solid oak side table"))
    assert exc.value.status_code == 503


def test_provider_selection_and_model_isolation(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert ai.get_provider() is None
    monkeypatch.setenv("OPENAI_API_KEY", "fake-test-token")
    openai = ai.get_provider()
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    ollama = ai.get_provider()
    assert isinstance(openai, ai.OpenAICompatible)
    assert isinstance(ollama, ai.Ollama)
    assert openai.model_key != ollama.model_key


@pytest.mark.parametrize(("query", "minimum", "maximum"), [
    ("Furniture under 50k rupees", None, 50_000),
    ("over ₹2,500 and up to 1 lakh", 2_500, 100_000),
    ("solid oak furniture", 50_000, None),
])
def test_explicit_price_direction_overrides_model_mistakes(query, minimum, maximum):
    filters = ai.apply_explicit_price_bounds(SearchFilters(min_price=50_000), query)
    assert (filters.min_price, filters.max_price) == (minimum, maximum)
