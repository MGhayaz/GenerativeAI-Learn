
"""Step 13a: Test a real Tavily API call independently."""

import sys

import requests

from core.config import settings


def main() -> int:
    api_key = settings.tavily_api_key

    if api_key is None or not api_key.get_secret_value().strip():
        print("TAVILY_API_KEY is not set in .env")
        return 1

    query = " ".join(sys.argv[1:]) or "latest AI news"

    try:
        response = requests.post(
            "https://api.tavily.com/search",
            headers={
                "Authorization": (
                    f"Bearer {api_key.get_secret_value()}"
                )
            },
            json={
                "query": query,
                "max_results": 5,
                "search_depth": "basic",
                "include_answer": False,
            },
            timeout=15,
        )

        print(
            f"Status: {response.status_code} "
            f"in {response.elapsed.total_seconds():.2f}s"
        )

        if not response.ok:
            print(response.text[:300])
            return 1

        body = response.json()

        print("Top-level keys:", sorted(body))

        for index, item in enumerate(
            body.get("results", []), start=1
        ):
            print(
                f"{index}. "
                f"title={str(item.get('title'))[:50]!r} "
                f"| url={str(item.get('url'))[:50]!r}"
            )

        print("Usage:", body.get("usage"))
        return 0

    except requests.RequestException as exc:
        print(f"Tavily request failed: {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
