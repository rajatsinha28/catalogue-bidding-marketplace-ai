# Marketplace demo recording

Target runtime is about seven minutes. Sign into the seller and the two buyers in separate browser profiles so their sessions stay independent.

## Before recording

- Start Compose, open the catalogue, and verify that AI search and the listing assistant work with your provider. Run **docker compose exec api python -m app.ai** to populate the search index if needed.
- In the seller window, prepare notes for an oak side table: solid oak, 45 × 45 cm, rounded edges, and light scratches on top.
- Set up a fresh auction that closes four to five minutes into the recording and has a reserve equal to the opening price. Use the seller form for exact timing, or use the README command to seed three short auctions. Open the same listing in both buyer windows.
- Have a fixed-price item ready for checkout. Keep provider keys outside the recording.

## Recording sequence

| Time | Show on screen | Suggested narration |
| --- | --- | --- |
| 0:00–0:50 | Catalogue, keyword search, category filter, listing type, and Ending soon sort | “Listings can be fixed-price, auction, or auction with Buy Now.” |
| 0:50–1:40 | Enable AI search, enter “wooden furniture under 50000,” and open a result | “The model extracts filters. PostgreSQL applies them, and keyword and embedding similarity rank the products.” |
| 1:40–2:35 | Seller studio, generate the oak table draft, edit its title | “The draft uses my notes and existing categories. I can edit the suggested fields before saving.” |
| 2:35–3:45 | Place bids in both buyer windows. Show the update and masked history, then try an underbid. | “The database locks this listing while validating each bid. An equal second bid is rejected.” |
| 3:45–4:45 | Show a final-two-minute bid extend the timer and the auction closing. Open My wins in the winner's window. Trim the idle wait if needed. | “The server controls the clock and checks the reserve at close.” |
| 4:45–5:25 | Open Pay Now for the win and confirm the simulated payment | “Only the winner can pay for this order.” |
| 5:25–6:35 | Add a fixed-price item, checkout, and open Order history | “Checkout validates stock and the confirmed total inside one transaction.” |
| 6:35–7:15 | Show the README, tests, and provider settings with secrets hidden | “The application starts through Compose. Integration tests cover simultaneous bids, expired auctions, anti-sniping, and concurrent purchases.” |

Before submitting, confirm that both AI features completed with a real provider, the other browser received bid updates, and the winner could see and pay for the win.
