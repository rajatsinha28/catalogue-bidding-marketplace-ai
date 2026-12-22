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
    assert result["filters"]["max_price"] == "500"
    assert result["items"][0]["title"] == "Oak chair"


@pytest.mark.asyncio
@pytest.mark.parametrize(("query", "titles", "category", "brand", "cap", "listing_types"), [
    ("furniture under 50000", {"Oak chair", "Desk", "Bed"}, "furniture", None, "50000", []),
    ("Apple products under 20000", {"Earphones", "Charger"}, None, "Apple", "20000", []),
    ("apple items up to ₹1,500", {"Charger"}, None, "Apple", "1500", []),
    ("furniture auctions under ₹50,000", {"Desk", "Bed"}, "furniture", None, "50000", ["auction", "auction_buy_now"]),
])
@pytest.mark.parametrize("search_mode", ["semantic", "missing_provider", "missing_index"])
async def test_search_applies_catalogue_constraints(
    db, monkeypatch, query, titles, category, brand, cap, listing_types, search_mode,
):
    async with db.connection() as conn:
        await conn.execute("INSERT INTO categories VALUES ('mobile-accessories','Mobile Accessories')")
        await conn.execute("""
            INSERT INTO products (title,description,category,listing_type,price,stock,specs) VALUES
              ('Oak chair','Oak','furniture','fixed',2500,1,'{}'),
              ('Large oak table','Oak','furniture','fixed',55000,1,'{}'),
              ('Earphones','Wireless','mobile-accessories','fixed',9600,1,'{"Brand":"Apple"}'),
              ('Charger','Compact','mobile-accessories','fixed',1500,1,'{"brand":" Apple "}'),
              ('Over-ear headphones','Wireless','mobile-accessories','fixed',40700,1,'{"Brand":"Apple"}'),
              ('Other charger','Compact','mobile-accessories','fixed',1000,1,'{"Brand":"Other"}')
        """)
        await conn.execute("""
            INSERT INTO products (title,description,category,listing_type,starting_price,
                                  buy_now_price,minimum_increment,starts_at,ends_at,stock) VALUES
              ('Desk','Oak','furniture','auction_buy_now',7000,15000,100,now(),now() + interval '1 day',1),
              ('Bed','Oak','furniture','auction',10000,NULL,100,now(),now() + interval '1 day',1)
        """)
    raw = json.dumps({"keywords": "Apple products", "min_price": 0, "max_price": 20_000,
                      "listing_types": ["fixed"], "category": "laptops"})
    provider = None if search_mode == "missing_provider" else TestProvider([raw])
    monkeypatch.setattr(ai, "pool", db)
    monkeypatch.setattr(ai, "get_provider", lambda: provider)
    if search_mode == "semantic":
        assert await ai.index_catalogue() == 8
    result = await ai.ai_search(SearchInput(query=query))
    assert result["fallback"] == (search_mode != "semantic")
    assert result["filters"]["min_price"] is None
    assert result["filters"]["max_price"] == cap
    assert result["filters"]["category"] == category
    assert result["filters"]["brand"] == brand
    assert result["filters"]["listing_types"] == listing_types
    assert {item["title"] for item in result["items"]} == titles
    if provider:
        assert provider.calls == 1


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
    filters = SearchFilters(min_price=50_000).model_copy(update=ai.explicit_price_bounds(query))
    assert (filters.min_price, filters.max_price) == (minimum, maximum)
