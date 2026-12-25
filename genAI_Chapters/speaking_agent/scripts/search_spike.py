"""Step 13a: ek real Tavily call ka raw shape dekho (koi app code use nahi hota).

Run: python -m scripts.search_spike "who won the most recent Formula 1 race"
Ek call = 1 credit (basic search).
"""
import sys

import requests

from core.config import settings


def main() -> int:
    if not settings.tavily_api_key:
        print("TAVILY_API_KEY is not set in .env")
        return 1

    query = " ".join(sys.argv[1:]) or "who won the most recent Formula 1 race"
    response = requests.post(
        "https://api.tavily.com/search",
        headers={"Authorization": f"Bearer {settings.tavily_api_key}"},
        json={"query": query, "max_results": 5, "search_depth": "basic", "include_answer": False},
        timeout=15,
    )
    print(f"status {response.status_code} in {response.elapsed.total_seconds():.2f}s")
    if not response.ok:
        print(response.text[:300])
        return 1

    body = response.json()
    print("top-level keys:", sorted(body))
    for index, item in enumerate(body.get("results", []), start=1):
        print(
            f"{index}. keys={sorted(item)} | title={str(item.get('title'))[:50]!r} "
            f"| url={str(item.get('url'))[:50]!r} | content_chars={len(item.get('content') or '')}"
        )
    print("usage:", body.get("usage"))
    return 0


if __name__ == "__main__":
    sys.exit(main())