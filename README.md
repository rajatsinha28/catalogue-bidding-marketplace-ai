# Lot & Loom

A local marketplace for fixed-price listings, timed auctions, and auctions with Buy Now. Buyers can search, bid in real time, check out with a simulated payment, and pay for auction wins. Sellers can manage listings and turn product notes into editable drafts.

## Video walkthrough

Follow the buyer and seller workflows through catalogue browsing, live bidding from two buyer accounts, auction closing, and simulated checkout. The demo also shows natural-language search and the seller’s listing assistant.

[Watch the Lot & Loom walkthrough on Google Drive](https://drive.google.com/file/d/1MUJlYJEqY4VxGOsU-OTQgdjdmNDiKpdx/view?usp=sharing)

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

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. The template uses `gpt-6-luna` for chat and `text-embedding-3-small` for embeddings. If your API key or endpoint does not expose `gpt-6-luna`, set `OPENAI_CHAT_MODEL` to a model you can access, such as `gpt-4o-mini`. Set `OPENAI_BASE_URL` and `OPENAI_EMBED_MODEL` as needed for your endpoint. Run **docker compose up -d api** to apply the settings. The configured provider receives the search text, seller notes, and product text used for embedding.

- **Natural-language search** extracts filters as validated JSON, then combines PostgreSQL text ranking and pgvector cosine similarity over real products. Try **wooden furniture under 50000**, with the AI search toggle enabled. The results show the extracted constraints. Failure or an unavailable index falls back to keyword search and shows a status message.
- **Listing assistant** accepts a few seller notes. It fills the title, description, category, tags, and specifications in the normal edit form. The seller can revise the draft before saving. If the provider fails, the form and notes stay available.

The first embedding pass runs in the background on startup. To finish or refresh indexing explicitly:

    docker compose exec api python -m app.ai

### Run with local Ollama

Run this from the project folder with Docker Desktop running:

    docker compose -f compose.yaml -f compose.ollama.yaml --profile ollama up --build -d

Compose starts Ollama, downloads any missing models, then starts the marketplace in local mode. Qwen2.5 1.5B runs both structured generation features, and Nomic Embed Text generates the catalogue and search embeddings. Ollama is reachable only from the Compose network. Both model files are kept in the named Docker volume. Set OLLAMA_CHAT_MODEL or OLLAMA_EMBED_MODEL in .env to change them, and OLLAMA_TIMEOUT_SECONDS to change the local request deadline.

After the images and models have been cached, start offline with PowerShell:

    $env:OLLAMA_ALLOW_DOWNLOADS = '0'
    docker compose -f compose.yaml -f compose.ollama.yaml --profile ollama up --no-build --pull never -d
    Remove-Item Env:OLLAMA_ALLOW_DOWNLOADS

Offline startup uses cached images and models and fails with a missing-model message if the cache is incomplete. Catalogue images are bundled, payments are simulated, and Ollama cloud features are disabled. To rerun indexing after a model change:

    docker compose exec api python -m app.ai

Ollama uses JSON Schema decoding for search and JSON mode for drafts, which have dynamic specification keys. The backend validates both outputs with Pydantic, restricts category slugs to the catalogue, and allows one repair attempt inside the same request deadline. Explicit INR bounds such as “under 50k” are checked against the query so a small model cannot invert a clear price limit. Provider, endpoint, and embedding model changes use a distinct embedding namespace. Use the base Compose file alone to switch to hosted AI, or set AI_PROVIDER=none for core-only mode.

To compare local and hosted AI, wait for indexing and run the same smoke check once in each mode. It times two calls per feature, checks that search preserves the category and price constraints, and checks that the draft keeps the key product facts. Review the draft text for invented claims. Treat this as a small demo comparison, with the first run potentially including model load time.

    docker compose exec api python -m app.ai_smoke

On this machine, Ollama indexed all 34 seed products. Two searches each found three furniture listings within the ₹50,000 cap in 7.83–8.26 seconds. Two drafts preserved the oak material, 45 × 45 cm dimensions, rounded edges, and light scratches in 10.86–10.99 seconds. These timings reflect a repeated demo sample. Hosted measurements are pending local OpenAI configuration.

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
