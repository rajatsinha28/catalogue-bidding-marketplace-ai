"""Run the same small AI demo against whichever provider the API is using."""
import json
import sys
from decimal import Decimal
from time import perf_counter

import httpx

from .seed import DEMO_PASSWORD


def timed_post(client, path, payload):
    started = perf_counter()
    response = client.post(path, json=payload)
    return response, round(perf_counter() - started, 2)


def main():
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=130) as client:
        client.post("/api/auth/login", json={
            "email": "seller@example.com", "password": DEMO_PASSWORD,
        }).raise_for_status()
        cases = []
        for _ in range(2):
            response, seconds = timed_post(client, "/api/ai/search", {
                "query": "Show me furniture under 50k rupees",
            })
            response.raise_for_status()
            data = response.json()
            filters = data["filters"]
            cases.append({
                "feature": "search", "provider": data["provider"], "seconds": seconds,
                "passed": not data["fallback"] and filters["category"] == "furniture"
                and Decimal(filters["max_price"] or 0) == 50_000
                and not filters["listing_types"] and bool(data["items"])
                and all(item["category"] == "furniture"
                        and Decimal(item["display_price"]) <= 50_000 for item in data["items"]),
                "filters": filters, "matches": data["total"],
            })
            response, seconds = timed_post(client, "/api/admin/ai/listing-draft", {
                "notes": "Solid oak side table, 45 × 45 cm, rounded edges, light scratches on top.",
            })
            data = response.json()
            draft = data.get("draft", {})
            text = json.dumps(draft, ensure_ascii=False).lower()
            cases.append({
                "feature": "listing draft", "provider": data.get("provider"), "seconds": seconds,
                "passed": response.is_success and draft.get("category") == "furniture"
                and all(fact in text for fact in ("oak", "45", "scratch")),
                "draft": draft or data.get("detail"),
            })
        print(json.dumps(cases, ensure_ascii=False, indent=2))
        return 0 if all(case["passed"] for case in cases) else 1


if __name__ == "__main__":
    sys.exit(main())
