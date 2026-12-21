# Lot & Loom

A local marketplace for fixed-price listings, timed auctions, and auctions with Buy Now. Buyers can search, bid in real time, check out with a simulated payment, and pay for auction wins. Sellers can manage listings and turn product notes into editable drafts.

## Run locally

With Docker Desktop or Docker Engine and the Compose plugin running, run this command from the project folder.

    docker compose up --build

Open [Lot & Loom](http://localhost:8080). The first run downloads base images, migrates PostgreSQL, and seeds 34 items across six categories. The app binds to loopback. Set WEB_PORT in your .env file if you need a different port.

| Role | Email | Demo password |
| --- | --- | --- |
| Seller | seller@example.com | DemoMarket2026! |
| Buyer | rohan@example.com | DemoMarket2026! |
| Buyer | anika@example.com | DemoMarket2026! |

These are public, local-only fixture accounts. Register a buyer from the sign-in page. The three short auctions close five, seven, and nine minutes after the initial seed. To add three fresh short auctions while preserving existing bids and orders, run:

    docker compose exec api python -m app.seed --demo-auctions

Sort by **Ending soon** to find them. Ordinary restarts keep existing data and closing times. Stop services with **docker compose down**.

## Enable the two AI features

Copy .env.example to .env and fill OPENAI_API_KEY with your API key. Set OPENAI_BASE_URL, OPENAI_CHAT_MODEL, and OPENAI_EMBED_MODEL if you use another OpenAI-compatible endpoint. Run **docker compose up -d api** to pick up the configuration. The defaults are **gpt-4o-mini** and **text-embedding-3-small**. The configured provider receives the search text, seller notes, and product text used for embedding.

- **Natural-language search** extracts filters as validated JSON, then combines PostgreSQL text ranking and pgvector cosine similarity over real products. Try **wooden furniture under 50000**, with the AI search toggle enabled. The results show the extracted constraints. Failure or an unavailable index falls back to keyword search and shows a status message.
- **Listing assistant** accepts a few seller notes. It fills the title, description, category, tags, and specifications in the normal edit form. The seller can revise the draft before saving. If the provider fails, the form and notes stay available.

The first embedding pass runs in the background on startup. To finish or refresh indexing explicitly:

    docker compose exec api python -m app.ai

To use local AI, set AI_PROVIDER=ollama and AI_TIMEOUT_SECONDS=75 in .env, then run:

    docker compose --profile ollama up --build -d
    docker compose exec ollama ollama pull qwen2.5:3b
    docker compose exec ollama ollama pull nomic-embed-text
    docker compose exec api python -m app.ai

Ollama model downloads need internet on first use. Change the model settings and pull commands together if your machine needs smaller models. Provider, endpoint, and embedding model changes use a distinct embedding namespace. Set AI_PROVIDER=none for core-only mode. The hosted and Ollama adapters share the same contract and Pydantic validation, including one JSON repair attempt within the request timeout.

## Architecture and rules

- React and TypeScript render the catalogue, account, and seller screens. Nginx serves the production build and proxies FastAPI and WebSockets on one origin. PostgreSQL stores users, categories, products, bids, carts, orders, auction results, and embeddings. Money uses decimal columns and decimal strings at transaction boundaries.
- Bids acquire a transaction-scoped row lock on the product, then read the database clock and latest bid. The first bid must meet the starting price. Subsequent bids must meet the highest bid plus the increment. Unique constraints prevent equal accepted amounts and enforce request idempotency. A qualifying bid adds two minutes to the stored end time. A once-per-second sweep closes auctions and catches up after restarts. Only a highest bid meeting the reserve creates an unpaid win.
- WebSockets publish committed, versioned snapshots. They fit the two-second update target without constant polling. Reconnecting clients receive the latest snapshot. A single FastAPI worker handles fanout in-process. Multiple workers would need a shared publication mechanism.
- Checkout serializes changes to each buyer's cart and locks product rows in ID order. It checks the confirmed total and stock, updates stock conditionally, and closes Buy Now auctions in the same transaction. Buy Now is available during an open auction while the highest bid is below its price. Cart placement does not reserve inventory. Only the recorded winner can pay for a win.
- Public responses omit reserves and bidder IDs. Argon2 hashes passwords and signed session tokens use HTTP-only cookies. Admins can edit descriptions, specifications, categories, tags, and images after bidding begins. Timing and pricing terms lock once a bid is accepted or the auction ends. Product images use bundled local paths. Seed photos and sample descriptions use [DummyJSON sample product data](https://dummyjson.com/docs/products).

## Tests

    docker compose exec api python -m pytest -q
    cd frontend
    npm ci
    npm test
    npm run build
    npx playwright install chromium
    npm run e2e

Backend tests create disposable schemas in PostgreSQL. Browser tests create users, listings, bids, and orders. To keep the demo database clean, start a separate Compose project from the repository root with WEB_PORT=8081 and **docker compose -p marketplace-verification up -d --build**. Run Playwright with BASE_URL=http://localhost:8081. On PowerShell, set these values with **$env:WEB_PORT='8081'** and **$env:BASE_URL='http://localhost:8081'**. Set PLAYWRIGHT_CHROMIUM_EXECUTABLE if you want to use an existing Chromium-based browser.

## Trade-offs and next steps

The seed catalogue is small enough for exact vector scoring. At larger scale, add model-scoped approximate nearest-neighbour indexes, relevance evaluation, and job-based reindexing. With another week, add a durable event outbox, multi-worker fanout, production session controls and rate limits, product uploads, and AI quality benchmarks across providers. A production deployment would need TLS, individually provisioned database credentials, a persistent session secret, and accounts provisioned outside the demo seed.

See [DEMO.md](DEMO.md) for the recording script.
