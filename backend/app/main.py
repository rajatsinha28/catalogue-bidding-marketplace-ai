import asyncio
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import ai, auctions, auth, catalogue, commerce, realtime
from .db import migrate, one, pool
from .seed import seed


@asynccontextmanager
async def lifespan(_app):
    await pool.open()
    tasks = []
    try:
        async with pool.connection() as conn:
            await migrate(conn)
            await seed(conn)
        tasks = [
            asyncio.create_task(auctions.sweep_forever()),
            asyncio.create_task(ai.index_catalogue()),
        ]
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await pool.close()


app = FastAPI(title="Lot & Loom Marketplace", lifespan=lifespan)


@app.middleware("http")
async def check_browser_origin(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        host = request.headers.get("host")
        if request.headers.get("sec-fetch-site") == "cross-site" or (
            origin and (urlsplit(origin).netloc != host or urlsplit(origin).scheme not in {"http", "https"})
        ):
            return JSONResponse({"detail": "Cross-origin changes are not allowed."}, status_code=403)
    return await call_next(request)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.get("/api/ready")
async def ready():
    async with pool.connection() as conn:
        await one(conn, "SELECT 1 FROM schema_versions LIMIT 1")
    return {"status": "ready"}


for router in (auth.router, catalogue.router, auctions.router, commerce.router, ai.router, realtime.router):
    app.include_router(router)
