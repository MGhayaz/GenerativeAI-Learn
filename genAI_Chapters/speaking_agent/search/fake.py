"""Network-free provider for tests and evals."""
from core.errors import SearchError
from search.models import SearchResult


class FakeProvider:
    def __init__(self, results: list[SearchResult] | None = None, error: SearchError | None = None) -> None:
        self.results = results or []
        self.error = error
        self.queries: list[tuple[str, int]] = []

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        self.queries.append((query, max_results))
        if self.error is not None:
            raise self.error
        return self.results[:max_results]