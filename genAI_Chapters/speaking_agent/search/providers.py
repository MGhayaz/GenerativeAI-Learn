from typing import Protocol

import requests
from pydantic import SecretStr, ValidationError

from core.config import settings
from core.errors import SearchError
from search.models import SearchResult


class SearchProvider(Protocol):
    def search(self, query: str, max_results: int) -> list[SearchResult]:
        """Return at most max_results results. Raise SearchError on any failure."""


class TavilyProvider:
    URL = "https://api.tavily.com/search"

    def __init__(self, api_key: SecretStr, timeout: float) -> None:
        self._api_key = api_key
        self._timeout = timeout

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        try:
            response = requests.post(
                self.URL,
                headers={
                    "Authorization": (
                        f"Bearer {self._api_key.get_secret_value()}"
                    )
                },
                json={
                    "query": query,
                    "max_results": max_results,
                    "search_depth": "basic",
                    "include_answer": False,
                },
                timeout=self._timeout,
            )
            response.raise_for_status()
            payload = response.json()

        except (requests.RequestException, ValueError) as exc:
            raise SearchError("Tavily request failed") from exc

        return _parse_tavily(payload, max_results)


def _parse_tavily(payload: object, max_results: int) -> list[SearchResult]:
    items = payload.get("results") if isinstance(payload, dict) else None

    if not isinstance(items, list):
        raise SearchError("Tavily response has no results list")

    results: list[SearchResult] = []

    for item in items:
        if not isinstance(item, dict):
            continue

        try:
            results.append(
                SearchResult(
                    title=item.get("title") or "",
                    url=item["url"],
                    snippet=item.get("content") or "",
                )
            )
        except (KeyError, ValidationError):
            continue

    return results[:max_results]


def build_provider() -> SearchProvider:
    if settings.search_provider == "tavily":
        api_key = settings.tavily_api_key

        if api_key is None or not api_key.get_secret_value().strip():
            raise SearchError("TAVILY_API_KEY is not set")

        return TavilyProvider(
            api_key=api_key,
            timeout=settings.search_timeout_seconds,
        )

    raise SearchError(f"Unknown search provider: {settings.search_provider}")