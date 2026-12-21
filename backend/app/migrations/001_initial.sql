CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    email text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    role text NOT NULL DEFAULT 'buyer' CHECK (role IN ('buyer', 'admin'))
);

CREATE TABLE categories (
    slug text PRIMARY KEY,
    name text NOT NULL UNIQUE
);

CREATE TABLE products (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    seed_key text UNIQUE,
    title text NOT NULL,
    description text NOT NULL,
    category text NOT NULL REFERENCES categories,
    tags text[] NOT NULL DEFAULT '{}',
    specs jsonb NOT NULL DEFAULT '{}',
    images text[] NOT NULL DEFAULT '{}',
    listing_type text NOT NULL CHECK (listing_type IN ('fixed', 'auction', 'auction_buy_now')),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'sold', 'no_sale', 'purchased')),
    price numeric(12,2) CHECK (price > 0),
    buy_now_price numeric(12,2) CHECK (buy_now_price > 0),
    starting_price numeric(12,2) CHECK (starting_price > 0),
    reserve_price numeric(12,2) CHECK (reserve_price >= starting_price),
    minimum_increment numeric(12,2) CHECK (minimum_increment > 0),
    starts_at timestamptz,
    ends_at timestamptz,
    stock integer NOT NULL CHECK (stock >= 0),
    current_bid numeric(12,2),
    highest_bidder_id bigint REFERENCES users,
    bid_count integer NOT NULL DEFAULT 0 CHECK (bid_count >= 0),
    version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK ((current_bid IS NULL) = (highest_bidder_id IS NULL)),
    CHECK (
        (listing_type = 'fixed' AND price IS NOT NULL AND starting_price IS NULL
            AND reserve_price IS NULL AND minimum_increment IS NULL AND starts_at IS NULL AND ends_at IS NULL)
        OR (listing_type <> 'fixed' AND price IS NULL AND stock <= 1 AND starting_price IS NOT NULL
            AND minimum_increment IS NOT NULL AND starts_at IS NOT NULL AND ends_at > starts_at)
    ),
    CHECK ((listing_type = 'auction_buy_now') = (buy_now_price IS NOT NULL)),
    CHECK (buy_now_price >= coalesce(reserve_price, starting_price))
);
CREATE INDEX auction_due_idx ON products (ends_at) WHERE status = 'active' AND ends_at IS NOT NULL;
CREATE INDEX catalogue_category_idx ON products (category, created_at DESC);

CREATE TABLE bids (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id bigint NOT NULL REFERENCES products,
    bidder_id bigint NOT NULL REFERENCES users,
    request_id uuid NOT NULL,
    amount numeric(12,2) NOT NULL CHECK (amount > 0),
    created_at timestamptz NOT NULL,
    UNIQUE (product_id, bidder_id, request_id),
    UNIQUE (product_id, amount)
);

CREATE TABLE cart_items (
    user_id bigint NOT NULL REFERENCES users,
    product_id bigint NOT NULL REFERENCES products,
    quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 99),
    PRIMARY KEY (user_id, product_id)
);

CREATE TABLE orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users,
    request_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('cart', 'win')),
    total numeric(16,2) NOT NULL CHECK (total > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (user_id, request_id)
);
CREATE INDEX orders_user_idx ON orders (user_id, created_at DESC);

CREATE TABLE order_items (
    order_id bigint NOT NULL REFERENCES orders,
    product_id bigint NOT NULL REFERENCES products,
    title text NOT NULL,
    unit_price numeric(12,2) NOT NULL CHECK (unit_price > 0),
    quantity integer NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (order_id, product_id)
);

CREATE TABLE auction_results (
    product_id bigint PRIMARY KEY REFERENCES products,
    outcome text NOT NULL CHECK (outcome IN ('sold', 'no_sale', 'bought_now')),
    winner_id bigint REFERENCES users,
    amount numeric(12,2),
    order_id bigint UNIQUE REFERENCES orders,
    closed_at timestamptz NOT NULL,
    CHECK ((outcome = 'no_sale') = (winner_id IS NULL AND amount IS NULL))
);
CREATE INDEX wins_user_idx ON auction_results (winner_id) WHERE outcome = 'sold';

CREATE TABLE product_embeddings (
    product_id bigint NOT NULL REFERENCES products ON DELETE CASCADE,
    model_key text NOT NULL,
    product_version integer NOT NULL,
    embedding vector NOT NULL,
    PRIMARY KEY (product_id, model_key)
);
