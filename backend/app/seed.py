import argparse
import asyncio
import json
from pathlib import Path

from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from .auth import hasher
from .db import migrate, one, pool

CATEGORIES = {
    "furniture": "Furniture", "laptops": "Laptops", "home-decoration": "Home décor",
    "sports-accessories": "Sporting goods", "mens-watches": "Watches",
    "mobile-accessories": "Tech accessories",
}
DEMO_PASSWORD = "DemoMarket2026!"


async def seed(conn, fresh_demo_auctions=False):
    await conn.execute("SELECT pg_advisory_xact_lock(672019)")
    for slug, name in CATEGORIES.items():
        await conn.execute("INSERT INTO categories VALUES (%s, %s) ON CONFLICT DO NOTHING", (slug, name))
    accounts = [
        ("Mira Seller", "seller@example.com", "admin"),
        ("Rohan Mehta", "rohan@example.com", "buyer"),
        ("Anika Rao", "anika@example.com", "buyer"),
    ]
    for name, email, role in accounts:
        if not await one(conn, "SELECT id FROM users WHERE email = %s", (email,)):
            password = await run_in_threadpool(hasher.hash, DEMO_PASSWORD)
            await conn.execute("INSERT INTO users (name,email,password_hash,role) VALUES (%s,%s,%s,%s)",
                               (name, email, password, role))
    catalogue = json.loads(Path(__file__).with_name("catalogue_data.json").read_text(encoding="utf-8"))
    for index, item in enumerate(catalogue):
        # Three short demo auctions. Longer auctions keep the catalogue useful after they close.
        auction_no = (0, 5, 10).index(index) if index in (0, 5, 10) else None
        auction = auction_no is not None or index % 7 == 3
        listing_type = "fixed"
        if auction:
            listing_type = "auction_buy_now" if index in (5, 10) or index % 2 else "auction"
        minutes = (5, 7, 9)[auction_no] if auction_no is not None else 1440 + index * 60
        suffix = ""
        if fresh_demo_auctions and auction_no is not None:
            stamp = await one(conn, "SELECT extract(epoch FROM transaction_timestamp())::bigint AS epoch")
            suffix = f'-demo-{stamp["epoch"]}'
        start_price = max(100, item["price"] // 4)
        await conn.execute("""
            INSERT INTO products (
                seed_key, title, description, category, tags, specs, images, listing_type,
                price, buy_now_price, starting_price, reserve_price, minimum_increment,
                starts_at, ends_at, stock
            ) VALUES (
                %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                CASE WHEN %s THEN clock_timestamp() - interval '1 minute' END,
                CASE WHEN %s THEN clock_timestamp() + %s * interval '1 minute' END, %s
            ) ON CONFLICT (seed_key) DO NOTHING
        """, (
            str(item["id"]) + suffix, item["title"], item["description"], item["category"],
            item["tags"], Jsonb(item["specs"]), item["images"], listing_type,
            None if auction else item["price"], item["price"] if listing_type == "auction_buy_now" else None,
            start_price if auction else None, start_price if auction else None,
            max(50, start_price // 20) if auction else None, auction, auction, minutes,
            1 if auction else 2 + index % 5,
        ))


async def run(fresh):
    await pool.open()
    try:
        async with pool.connection() as conn:
            await migrate(conn)
            await seed(conn, fresh)
    finally:
        await pool.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo-auctions", action="store_true", help="Add three fresh short auctions")
    asyncio.run(run(parser.parse_args().demo_auctions))
