from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException

from .auctions import assert_open, locked_product, server_now
from .auth import buyer
from .db import one, pool, rows
from .realtime import publish_product
from .schemas import CartInput, PaymentInput, Quantity

router = APIRouter(prefix="/api", dependencies=[Depends(buyer)])


async def lock_buyer(conn, user_id):
    # Serialize one buyer's cart edits, checkout attempts, and payment retries.
    await one(conn, "SELECT id FROM users WHERE id=%s FOR NO KEY UPDATE", (user_id,))


async def cart_rows(conn, user_id):
    return await rows(conn, """
        SELECT p.id AS product_id, p.title, p.images[1] AS image, c.quantity,
               coalesce(p.price,p.buy_now_price)::text AS unit_price,
               p.listing_type, p.stock, p.status, p.starts_at, p.ends_at, p.current_bid::text AS current_bid
        FROM cart_items c JOIN products p ON p.id=c.product_id WHERE c.user_id=%s ORDER BY p.id
    """, (user_id,))


def purchasable(value, quantity, now):
    if value["stock"] < quantity or value["status"] != "active":
        raise HTTPException(409, f'{value["title"]} no longer has enough stock.')
    if value["listing_type"] == "fixed":
        return value["price"]
    if value["listing_type"] != "auction_buy_now" or quantity != 1:
        raise HTTPException(409, "Only one Buy Now item can be purchased per auction.")
    assert_open(value, now)
    if value["current_bid"] is not None and value["current_bid"] >= value["buy_now_price"]:
        raise HTTPException(409, "Buy Now is unavailable because the current bid reached its price.")
    return value["buy_now_price"]


async def set_quantity(conn, user_id, product_id, quantity, existing=False):
    await lock_buyer(conn, user_id)
    if existing and not await one(conn, "SELECT 1 FROM cart_items WHERE user_id=%s AND product_id=%s",
                                  (user_id, product_id)):
        raise HTTPException(404, "Item not in your cart.")
    value = await locked_product(conn, product_id)
    purchasable(value, quantity, await server_now(conn))
    await conn.execute("""
        INSERT INTO cart_items VALUES (%s,%s,%s)
        ON CONFLICT (user_id,product_id) DO UPDATE SET quantity=EXCLUDED.quantity
    """, (user_id, product_id, quantity))


@router.get("/cart/items")
async def get_cart(user=Depends(buyer)):
    async with pool.connection() as conn:
        return await cart_rows(conn, user["id"])


@router.post("/cart/items", status_code=201)
async def add_cart(body: CartInput, user=Depends(buyer)):
    async with pool.connection() as conn:
        await set_quantity(conn, user["id"], body.product_id, body.quantity)
        return await cart_rows(conn, user["id"])


@router.patch("/cart/items/{product_id}")
async def edit_cart(product_id: int, body: Quantity, user=Depends(buyer)):
    async with pool.connection() as conn:
        await set_quantity(conn, user["id"], product_id, body.quantity, existing=True)
        return await cart_rows(conn, user["id"])


@router.delete("/cart/items/{product_id}", status_code=204)
async def remove_cart(product_id: int, user=Depends(buyer)):
    async with pool.connection() as conn:
        await lock_buyer(conn, user["id"])
        await conn.execute("DELETE FROM cart_items WHERE user_id=%s AND product_id=%s", (user["id"], product_id))


async def order_for_request(conn, user_id, request_id):
    return await one(conn, """
        SELECT id, kind, total::text AS total, created_at FROM orders WHERE user_id=%s AND request_id=%s
    """, (user_id, request_id))


async def create_order(conn, user_id, body, kind, items):
    total = sum((price * quantity for _, quantity, price in items), Decimal(0))
    if total != body.expected_total:
        raise HTTPException(409, "The price changed. Review the updated total before paying.")
    order = await one(conn, """
        INSERT INTO orders (user_id,request_id,kind,total) VALUES (%s,%s,%s,%s)
        RETURNING id,kind,total::text AS total,created_at
    """, (user_id, body.request_id, kind, total))
    for value, quantity, price in items:
        await conn.execute("INSERT INTO order_items VALUES (%s,%s,%s,%s,%s)",
                           (order["id"], value["id"], value["title"], price, quantity))
    return order


async def checkout_cart(conn, user_id, body):
    await lock_buyer(conn, user_id)
    previous = await order_for_request(conn, user_id, body.request_id)
    if previous:
        if previous["kind"] != "cart" or Decimal(previous["total"]) != body.expected_total:
            raise HTTPException(409, "This payment request ID was used for another payment.")
        return previous, []
    cart = await rows(conn, "SELECT product_id,quantity FROM cart_items WHERE user_id=%s ORDER BY product_id",
                      (user_id,))
    if not cart:
        raise HTTPException(409, "Your cart is empty.")
    locked = [(await locked_product(conn, item["product_id"]), item["quantity"]) for item in cart]
    now = await server_now(conn)
    items = [(value, quantity, purchasable(value, quantity, now)) for value, quantity in locked]
    order = await create_order(conn, user_id, body, "cart", items)
    changes = []
    for value, quantity, price in items:
        updated = await one(conn, """
            UPDATE products SET stock=stock-%s, status=%s, version=version+1
            WHERE id=%s AND stock >= %s RETURNING id
        """, (quantity, "purchased" if value["listing_type"] != "fixed" else "active", value["id"], quantity))
        if not updated:
            raise HTTPException(409, "Stock changed during checkout.")
        if value["listing_type"] == "auction_buy_now":
            await conn.execute("""
                INSERT INTO auction_results VALUES (%s,'bought_now',%s,%s,%s,%s)
            """, (value["id"], user_id, price, order["id"], now))
            changes.append((value["id"], "auction.bought_now"))
        else:
            changes.append((value["id"], "product.updated"))
    await conn.execute("DELETE FROM cart_items WHERE user_id=%s", (user_id,))
    return order, changes


@router.post("/checkout")
async def checkout(body: PaymentInput, user=Depends(buyer)):
    async with pool.connection() as conn:
        order, changes = await checkout_cart(conn, user["id"], body)
    for product_id, event in changes:
        await publish_product(product_id, event)
    return order


@router.get("/orders")
async def orders(user=Depends(buyer)):
    async with pool.connection() as conn:
        return await rows(conn, """
            SELECT o.id,o.kind,o.total::text AS total,o.created_at,
                   json_agg(json_build_object('product_id',i.product_id,'title',i.title,
                                              'unit_price',i.unit_price::text,'quantity',i.quantity)
                            ORDER BY i.product_id) AS items
            FROM orders o JOIN order_items i ON o.id=i.order_id WHERE o.user_id=%s
            GROUP BY o.id ORDER BY o.created_at DESC, o.id DESC
        """, (user["id"],))


@router.get("/wins")
async def wins(user=Depends(buyer)):
    async with pool.connection() as conn:
        return await rows(conn, """
            SELECT a.product_id,p.title,p.images[1] AS image,a.amount::text AS amount,a.order_id,a.closed_at
            FROM auction_results a JOIN products p ON p.id=a.product_id
            WHERE a.winner_id=%s AND a.outcome='sold' ORDER BY a.closed_at DESC
        """, (user["id"],))


async def pay_win(conn, user_id, product_id, body):
    await lock_buyer(conn, user_id)
    value = await locked_product(conn, product_id)
    win = await one(conn, """
        SELECT * FROM auction_results WHERE product_id=%s AND winner_id=%s AND outcome='sold'
    """, (product_id, user_id))
    if not win:
        raise HTTPException(404, "This auction win was not found.")
    previous = await order_for_request(conn, user_id, body.request_id)
    if previous:
        if win["order_id"] != previous["id"] or Decimal(previous["total"]) != body.expected_total:
            raise HTTPException(409, "This payment request ID was used for another payment.")
        return previous, []
    if win["order_id"]:
        raise HTTPException(409, "This auction win has already been paid.")
    order = await create_order(conn, user_id, body, "win", [(value, 1, win["amount"])])
    updated = await one(conn, """
        UPDATE products SET stock=stock-1, version=version+1 WHERE id=%s AND stock=1 RETURNING id
    """, (product_id,))
    if not updated:
        raise HTTPException(409, "The auction item is unavailable.")
    await conn.execute("UPDATE auction_results SET order_id=%s WHERE product_id=%s", (order["id"], product_id))
    return order, [(product_id, "product.updated")]


@router.post("/wins/{product_id}/pay")
async def win_payment(product_id: int, body: PaymentInput, user=Depends(buyer)):
    async with pool.connection() as conn:
        order, changes = await pay_win(conn, user["id"], product_id, body)
    for changed_id, event in changes:
        await publish_product(changed_id, event)
    return order
