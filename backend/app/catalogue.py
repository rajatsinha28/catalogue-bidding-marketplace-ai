from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from psycopg.types.json import Jsonb

from .auth import admin
from .db import one, pool, rows
from .schemas import ListingType, ProductInput, SearchFilters, Sort

router = APIRouter(prefix="/api")

PRODUCT_FIELDS = """
    id, title, description, category, tags, specs, images, listing_type, status,
    price::text AS price, buy_now_price::text AS buy_now_price,
    starting_price::text AS starting_price, minimum_increment::text AS minimum_increment,
    current_bid::text AS current_bid, starts_at, ends_at, stock, bid_count, version, created_at,
    clock_timestamp() AS server_time, coalesce(current_bid,price,starting_price)::text AS display_price
"""
COLUMNS = """
    title, description, category, tags, specs, images, listing_type, price, buy_now_price,
    starting_price, reserve_price, minimum_increment, starts_at, ends_at, stock
""".replace("\n", "").replace(" ", "").split(",")
TERMS = COLUMNS[6:]
PRODUCT_BRAND = "trim(coalesce(specs->>'Brand', specs->>'brand'))"


async def product(conn, product_id, seller=False):
    fields = PRODUCT_FIELDS + (", reserve_price::text AS reserve_price" if seller else "")
    result = await one(conn, f"SELECT {fields} FROM products WHERE id = %s", (product_id,))
    if not result:
        raise HTTPException(404, "Listing not found.")
    return result


def vector_literal(vector):
    return "[" + ",".join(str(value) for value in vector) + "]"


async def find_products(conn, filters, page=1, limit=12, vector=None, model_key=None, broad=False):
    filters_sql = []
    params = []
    search_params = []
    price = "coalesce(current_bid, price, starting_price)"
    lexical = "0::real"
    semantic = "NULL::double precision"
    embeddings = ""
    keywords = filters.keywords.strip()
    if keywords:
        query = "plainto_tsquery('english', %s)"
        if broad:
            query = """to_tsquery('simple', (
                SELECT string_agg(quote_literal(word), ' | ')
                FROM unnest(tsvector_to_array(to_tsvector('english', %s))) AS word
                WHERE word ~ '[[:alpha:]]' AND word NOT IN ('under','over','look','less','find')
            ))"""
        lexical = """
            coalesce(ts_rank_cd(to_tsvector('english', title || ' ' || description || ' ' || array_to_string(tags,' ')),
                """ + query + """), 0) +
            CASE WHEN strpos(lower(title || ' ' || description || ' ' || array_to_string(tags,' ')),
                lower(%s)) > 0 THEN 0.5 ELSE 0 END
        """
        search_params += [keywords, keywords]
    if vector is not None:
        semantic = "CASE WHEN e.embedding IS NOT NULL AND vector_dims(e.embedding) = %s THEN 1 - (e.embedding <=> %s::vector) END"
        search_params += [len(vector), vector_literal(vector), model_key]
        embeddings = "LEFT JOIN product_embeddings e ON e.product_id=p.id AND e.model_key=%s"
    if filters.category:
        filters_sql.append("category = %s")
        params.append(filters.category)
    if filters.brand:
        filters_sql.append(f"lower({PRODUCT_BRAND}) = lower(%s)")
        params.append(filters.brand)
    if filters.listing_types:
        filters_sql.append("listing_type = ANY(%s)")
        params.append(filters.listing_types)
    if filters.min_price is not None:
        filters_sql.append(price + " >= %s")
        params.append(filters.min_price)
    if filters.max_price is not None:
        filters_sql.append(price + " <= %s")
        params.append(filters.max_price)
    where = "WHERE " + " AND ".join(filters_sql) if filters_sql else ""
    if keywords:
        match = "WHERE lexical > 0 OR semantic >= 0.32" if vector is not None else "WHERE lexical > 0"
    else:
        match = ""
    sorts = {
        "newest": "created_at DESC, id ASC",
        "price_asc": "display_price::numeric ASC, id ASC",
        "price_desc": "display_price::numeric DESC, id ASC",
        "ending_soon": "CASE WHEN status='active' AND ends_at > server_time THEN ends_at END ASC NULLS LAST, id ASC",
        "relevance": "score DESC, created_at DESC, id ASC",
    }
    # Compute count and page from the same database snapshot, including out-of-range pages.
    return await one(conn, f"""
        WITH candidates AS (
            SELECT {PRODUCT_FIELDS}, ({lexical}) AS lexical, ({semantic}) AS semantic
            FROM products p {embeddings} {where}
        ), matching AS (
            SELECT *, (lexical + greatest(coalesce(semantic, 0),0) * 0.65) AS score
            FROM candidates {match}
        )
        SELECT (SELECT count(*) FROM matching) AS total,
               coalesce((SELECT json_agg(result ORDER BY result.page_order) FROM (
                   SELECT *, row_number() OVER (ORDER BY {sorts[filters.sort]}) AS page_order
                   FROM matching ORDER BY {sorts[filters.sort]} LIMIT %s OFFSET %s
               ) result), '[]'::json) AS items
    """, (*search_params, *params, limit, (page - 1) * limit))


@router.get("/categories")
async def categories():
    async with pool.connection() as conn:
        return await rows(conn, "SELECT slug, name FROM categories ORDER BY name")


@router.get("/products")
async def products(
    q: str = Query("", max_length=200), category: str | None = None,
    listing_type: ListingType | None = None, sort: Sort = "newest",
    page: int = Query(1, ge=1, le=100_000), limit: int = Query(12, ge=1, le=50),
):
    filters = SearchFilters(keywords=q, category=category or None,
                            listing_types=[listing_type] if listing_type else [], sort=sort)
    async with pool.connection() as conn:
        result = await find_products(conn, filters, page, limit)
    return {**result, "page": page, "limit": limit}


@router.get("/products/{product_id}")
async def detail(product_id: int):
    async with pool.connection() as conn:
        return await product(conn, product_id)


@router.get("/admin/products/{product_id}", dependencies=[Depends(admin)])
async def admin_detail(product_id: int):
    async with pool.connection() as conn:
        return await product(conn, product_id, seller=True)


async def save_product(conn, value, product_id=None):
    if not await one(conn, "SELECT slug FROM categories WHERE slug=%s", (value.category,)):
        raise HTTPException(422, "Select an existing category.")
    data = value.model_dump()
    data["specs"] = Jsonb(data["specs"])
    if product_id is None:
        if value.ends_at and value.ends_at <= (await one(conn, "SELECT clock_timestamp() AS now"))["now"]:
            raise HTTPException(422, "Choose a future auction end time.")
        saved = await one(conn, f"""
            INSERT INTO products ({','.join(COLUMNS)}) VALUES ({','.join(['%s'] * len(COLUMNS))})
            RETURNING id
        """, tuple(data[key] for key in COLUMNS))
        return saved["id"]

    old = await one(conn, "SELECT * FROM products WHERE id=%s FOR UPDATE", (product_id,))
    if old is None:
        raise HTTPException(404, "Listing not found.")
    now = (await one(conn, "SELECT clock_timestamp() AS now"))["now"]
    frozen = old["bid_count"] > 0 or old["status"] != "active" or (
        old["ends_at"] is not None and old["ends_at"] <= now
    )
    if frozen:
        changed = any(data[key] != old[key] for key in TERMS if key != "stock")
        if changed:
            raise HTTPException(409, "Auction terms are locked. You can still edit listing details.")
        columns = COLUMNS[:6]
    else:
        if value.ends_at and value.ends_at <= now:
            raise HTTPException(422, "Choose a future auction end time.")
        columns = COLUMNS
    await conn.execute(
        f"UPDATE products SET {','.join(key + '=%s' for key in columns)}, version=version+1 WHERE id=%s",
        (*[data[key] for key in columns], product_id),
    )
    await conn.execute("DELETE FROM product_embeddings WHERE product_id=%s", (product_id,))
    return product_id


@router.post("/admin/products", status_code=201, dependencies=[Depends(admin)])
@router.put("/admin/products/{product_id}", dependencies=[Depends(admin)])
async def edit(body: ProductInput, tasks: BackgroundTasks, product_id: int | None = None):
    from .ai import index_product
    from .realtime import publish_product

    async with pool.connection() as conn:
        saved = await save_product(conn, body, product_id)
        result = await product(conn, saved, seller=True)
    await publish_product(saved, "product.updated")
    tasks.add_task(index_product, saved)
    return result
