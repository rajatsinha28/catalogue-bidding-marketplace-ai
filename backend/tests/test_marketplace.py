import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.auctions import close_due, place_bid
from app.commerce import checkout_cart, pay_win, set_quantity
from app.db import one
from app.schemas import BidInput, PaymentInput

pytestmark = pytest.mark.asyncio


async def listing(db, *, start=-30, end=600, reserve=100, buy_now=False, fixed=False):
    async with db.connection() as conn:
        if fixed:
            result = await one(conn, """
                INSERT INTO products (title,description,category,listing_type,price,stock)
                VALUES ('Oak chair','Solid oak','furniture','fixed',250,1) RETURNING id
            """)
        else:
            result = await one(conn, """
                INSERT INTO products (title,description,category,listing_type,buy_now_price,starting_price,
                    minimum_increment,reserve_price,starts_at,ends_at,stock)
                VALUES ('Oak chair','Solid oak','furniture',%s,%s,100,10,%s,
                    clock_timestamp()+%s*interval '1 second',clock_timestamp()+%s*interval '1 second',1)
                RETURNING id,ends_at
            """, ("auction_buy_now" if buy_now else "auction", 300 if buy_now else None,
                  reserve, start, end))
    return result


async def bid(db, product_id, user, amount, request_id=None):
    async with db.connection() as conn:
        return await place_bid(conn, product_id, user,
                               BidInput(amount=amount, request_id=request_id or uuid4()))


def payment(amount):
    return PaymentInput(expected_total=amount, confirmed=True, request_id=uuid4())


async def checkout(db, user_id, amount):
    async with db.connection() as conn:
        return await checkout_cart(conn, user_id, payment(amount))


async def test_starting_price_and_minimum_increment(db):
    product_id = (await listing(db))["id"]
    with pytest.raises(HTTPException, match="minimum accepted bid is ₹100.00"):
        await bid(db, product_id, 1, "99.99")
    await bid(db, product_id, 1, "100")
    with pytest.raises(HTTPException, match="minimum accepted bid is ₹110.00"):
        await bid(db, product_id, 2, "109.99")
    await bid(db, product_id, 2, "110")


async def test_scheduled_and_closed_auctions(db):
    for start, end, message in [(60, 600, "not started"), (-60, -1, "closed")]:
        product_id = (await listing(db, start=start, end=end))["id"]
        with pytest.raises(HTTPException, match=message):
            await bid(db, product_id, 1, "100")


async def test_equal_bids_race_and_duplicate_id(db):
    product_id = (await listing(db))["id"]
    tokens = [uuid4(), uuid4()]
    results = await asyncio.gather(
        bid(db, product_id, 1, 100, tokens[0]), bid(db, product_id, 2, 100, tokens[1]),
        return_exceptions=True,
    )
    assert sum(isinstance(result, HTTPException) for result in results) == 1
    winner = next(index for index, result in enumerate(results) if not isinstance(result, Exception))
    accepted = results[winner]
    assert await bid(db, product_id, winner + 1, 100, tokens[winner]) == (accepted[0], None)
    with pytest.raises(HTTPException, match="different amount"):
        await bid(db, product_id, winner + 1, 200, tokens[winner])
    async with db.connection() as conn:
        assert (await one(conn, "SELECT count(*) FROM bids WHERE product_id=%s", (product_id,)))["count"] == 1


async def test_waiting_bid_uses_current_clock_after_lock(db):
    product_id = (await listing(db, end=1))["id"]
    async with db.connection() as conn:
        await one(conn, "SELECT id FROM products WHERE id=%s FOR UPDATE", (product_id,))
        pending = asyncio.create_task(bid(db, product_id, 1, 100))
        await asyncio.sleep(1.12)
    with pytest.raises(HTTPException, match="closed"):
        await pending


async def test_anti_sniping_adds_two_minutes_to_existing_end(db):
    initial = await listing(db, end=90)
    _, event = await bid(db, initial["id"], 1, 100)
    assert event == "auction.extended"
    async with db.connection() as conn:
        current = await one(conn, "SELECT ends_at FROM products WHERE id=%s", (initial["id"],))
    assert current["ends_at"] - initial["ends_at"] == timedelta(minutes=2)


async def test_close_reserve_and_pay_win(db):
    product_ids = [(await listing(db, reserve=reserve))["id"] for reserve in (100, 200)]
    for product_id in product_ids:
        await bid(db, product_id, 1, 100)
    async with db.connection() as conn:
        for product_id in product_ids:
            await conn.execute("UPDATE products SET ends_at=clock_timestamp()-interval '1 second' WHERE id=%s",
                               (product_id,))
        assert set(await close_due(conn)) == set(product_ids)
        assert await close_due(conn) == []
        no_sale = await one(conn, "SELECT outcome,winner_id FROM auction_results WHERE product_id=%s",
                            (product_ids[1],))
        assert no_sale == {"outcome": "no_sale", "winner_id": None}
    async with db.connection() as conn:
        with pytest.raises(HTTPException, match="not found"):
            await pay_win(conn, 2, product_ids[0], payment(100))
    async with db.connection() as conn:
        request = payment(100)
        order, _ = await pay_win(conn, 1, product_ids[0], request)
        assert (await pay_win(conn, 1, product_ids[0], request))[0]["id"] == order["id"]
        assert order["total"] == "100.00"
        with pytest.raises(HTTPException, match="already been paid"):
            await pay_win(conn, 1, product_ids[0], payment(100))


async def test_concurrent_fixed_purchases_do_not_oversell(db):
    product_id = (await listing(db, fixed=True))["id"]
    async with db.connection() as conn:
        for user in (1, 2):
            await set_quantity(conn, user, product_id, 1)
    results = await asyncio.gather(checkout(db, 1, 250), checkout(db, 2, 250), return_exceptions=True)
    assert sum(isinstance(result, HTTPException) for result in results) == 1
    async with db.connection() as conn:
        stock = await one(conn, "SELECT stock FROM products WHERE id=%s", (product_id,))
        assert stock["stock"] == 0
        assert (await one(conn, "SELECT count(*) FROM orders"))["count"] == 1


async def test_buy_now_races_with_bid(db):
    product_id = (await listing(db, buy_now=True))["id"]
    async with db.connection() as conn:
        await set_quantity(conn, 1, product_id, 1)
    results = await asyncio.gather(checkout(db, 1, 300), bid(db, product_id, 2, 300),
                                   return_exceptions=True)
    assert sum(isinstance(result, HTTPException) for result in results) == 1
    async with db.connection() as conn:
        value = await one(conn, "SELECT status,stock,current_bid FROM products WHERE id=%s", (product_id,))
    assert value in ({"status": "purchased", "stock": 0, "current_bid": None},
                     {"status": "active", "stock": 1, "current_bid": Decimal(300)})


async def test_price_change_preserves_stock_and_cart(db):
    product_id = (await listing(db, fixed=True))["id"]
    async with db.connection() as conn:
        await set_quantity(conn, 1, product_id, 1)
        await conn.execute("UPDATE products SET price=300 WHERE id=%s", (product_id,))
    with pytest.raises(HTTPException, match="price changed"):
        await checkout(db, 1, 250)
    async with db.connection() as conn:
        assert (await one(conn, "SELECT stock FROM products WHERE id=%s", (product_id,)))["stock"] == 1
        assert (await one(conn, "SELECT count(*) FROM cart_items"))["count"] == 1
