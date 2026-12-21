import asyncio
from collections import defaultdict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder

from .catalogue import PRODUCT_FIELDS
from .db import one, pool

router = APIRouter()
subscribers = defaultdict(set)


def mask(name):
    if not name:
        return None
    if len(name) == 1:
        return name[0] + "***"
    return name[0] + "***" + name[-1]


async def snapshot(product_id, event):
    async with pool.connection() as conn:
        data = await one(conn, f"""
            SELECT {PRODUCT_FIELDS}, (SELECT u.name FROM users u WHERE u.id=p.highest_bidder_id) AS bidder
            FROM products p WHERE p.id=%s
        """, (product_id,))
    bidder = mask(data.pop("bidder"))
    return jsonable_encoder({
        "schema_version": 1, "type": event, "product_id": product_id,
        "version": data["version"], "current_bid": data["current_bid"],
        "masked_bidder": bidder,
        "ends_at": data["ends_at"], "bid_count": data["bid_count"],
        "product": data,
    })


async def publish_product(product_id, event):
    clients = list(subscribers.get(product_id, ()))
    if clients:
        payload = await snapshot(product_id, event)
        for queue in clients:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(payload)


@router.websocket("/ws/products/{product_id}")
async def product_stream(ws: WebSocket, product_id: int):
    async with pool.connection() as conn:
        found = await one(conn, "SELECT id FROM products WHERE id=%s", (product_id,))
    if not found:
        await ws.close(code=1008)
        return
    await ws.accept()
    queue = asyncio.Queue(maxsize=16)
    subscribers[product_id].add(queue)
    receiver = asyncio.create_task(ws.receive_text())
    try:
        await ws.send_json(await snapshot(product_id, "product.snapshot"))
        while True:
            incoming = asyncio.create_task(queue.get())
            try:
                done, _ = await asyncio.wait((receiver, incoming), timeout=20,
                                              return_when=asyncio.FIRST_COMPLETED)
                if receiver in done:
                    receiver.result()
                    receiver = asyncio.create_task(ws.receive_text())
                if incoming in done:
                    await ws.send_json(incoming.result())
                if not done:
                    await ws.send_json(await snapshot(product_id, "product.snapshot"))
            finally:
                if not incoming.done():
                    incoming.cancel()
                    await asyncio.gather(incoming, return_exceptions=True)
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        receiver.cancel()
        await asyncio.gather(receiver, return_exceptions=True)
        subscribers[product_id].discard(queue)
        if not subscribers[product_id]:
            subscribers.pop(product_id)
