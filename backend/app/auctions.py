import asyncio
import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query

from .auth import buyer
from .catalogue import product
from .db import one, pool, rows
from .realtime import mask, publish_product
from .schemas import BidInput

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)
extension = timedelta(minutes=2)


async def locked_product(conn, product_id):
    value = await one(conn, "SELECT * FROM products WHERE id=%s FOR UPDATE", (product_id,))
    if value is None:
        raise HTTPException(404, "Listing not found.")
    return value


async def server_now(conn):
    return (await one(conn, "SELECT clock_timestamp() AS now"))["now"]


def assert_open(value, now):
    if value["listing_type"] == "fixed":
        raise HTTPException(409, "This listing does not accept bids.")
    if value["status"] != "active" or value["ends_at"] <= now:
        raise HTTPException(409, "This auction is closed.")
    if value["starts_at"] > now:
        raise HTTPException(409, "This auction has not started yet.")


async def place_bid(conn, product_id, bidder_id, body):
    value = await locked_product(conn, product_id)
    previous = await one(conn, """
        SELECT id, amount FROM bids WHERE product_id=%s AND bidder_id=%s AND request_id=%s
    """, (product_id, bidder_id, body.request_id))
    if previous:
        if previous["amount"] != body.amount:
            raise HTTPException(409, "This bid request ID was used for a different amount.")
        return previous["id"], None
    now = await server_now(conn)
    assert_open(value, now)
    minimum = (
        value["starting_price"] if value["current_bid"] is None
        else value["current_bid"] + value["minimum_increment"]
    )
    if body.amount < minimum:
        raise HTTPException(409, f"The minimum accepted bid is ₹{minimum:,.2f}.")
    extended = value["ends_at"] - now <= extension
    ends_at = value["ends_at"] + extension if extended else value["ends_at"]
    bid = await one(conn, """
        INSERT INTO bids (product_id, bidder_id, request_id, amount, created_at)
        VALUES (%s,%s,%s,%s,%s) RETURNING id
    """, (product_id, bidder_id, body.request_id, body.amount, now))
    await conn.execute("""
        UPDATE products SET current_bid=%s, highest_bidder_id=%s, ends_at=%s,
            bid_count=bid_count+1, version=version+1 WHERE id=%s
    """, (body.amount, bidder_id, ends_at, product_id))
    return bid["id"], "auction.extended" if extended else "bid.accepted"


@router.post("/products/{product_id}/bids")
async def bid(product_id: int, body: BidInput, user=Depends(buyer)):
    async with pool.connection() as conn:
        bid_id, event = await place_bid(conn, product_id, user["id"], body)
        result = await product(conn, product_id)
    if event:
        await publish_product(product_id, event)
    return {"id": bid_id, "replayed": event is None, "product": result}


@router.get("/products/{product_id}/bids")
async def bid_history(product_id: int, limit: int = Query(50, ge=1, le=100),
                      before: int | None = Query(None, ge=1)):
    async with pool.connection() as conn:
        await product(conn, product_id)
        result = await rows(conn, """
            SELECT b.id, u.name, b.amount::text AS amount, b.created_at
            FROM bids b JOIN users u ON u.id=b.bidder_id WHERE b.product_id=%s
                AND (%s::bigint IS NULL OR b.id < %s) ORDER BY b.id DESC LIMIT %s
        """, (product_id, before, before, limit))
    return [{**{key: row[key] for key in ("id", "amount", "created_at")},
             "bidder": mask(row["name"])} for row in result]


async def close_due(conn):
    due = await rows(conn, """
        SELECT * FROM products WHERE status='active' AND ends_at <= clock_timestamp()
        ORDER BY ends_at, id LIMIT 50 FOR UPDATE SKIP LOCKED
    """)
    for value in due:
        won = value["current_bid"] is not None and (
            value["reserve_price"] is None or value["current_bid"] >= value["reserve_price"]
        )
        outcome = "sold" if won else "no_sale"
        await conn.execute("""
            INSERT INTO auction_results (product_id, outcome, winner_id, amount, closed_at)
            VALUES (%s,%s,%s,%s,clock_timestamp())
        """, (value["id"], outcome, value["highest_bidder_id"] if won else None,
              value["current_bid"] if won else None))
        await conn.execute("""
            UPDATE products SET status=%s, version=version+1 WHERE id=%s
        """, (outcome, value["id"]))
    return [value["id"] for value in due]


async def sweep_forever():
    while True:
        try:
            async with pool.connection() as conn:
                closed = await close_due(conn)
            for product_id in closed:
                await publish_product(product_id, "auction.closed")
        except Exception:
            log.exception("Auction sweep failed; retrying on the next interval")
        await asyncio.sleep(1)
