"""Transport-error detection that works with both httpx and httpx2.

Newer google-genai versions vendor their HTTP client as `httpx2`, so
`isinstance(exc, httpx.TransportError)` silently misses their timeouts.
"""


def _has_base(exc: Exception, name: str) -> bool:
    return any(
        cls.__name__ == name and cls.__module__.startswith("httpx")
        for cls in type(exc).__mro__
    )


def is_transport_error(exc: Exception) -> bool:
    """Network or timeout failure from httpx or httpx2."""
    return _has_base(exc, "TransportError")


def is_timeout_error(exc: Exception) -> bool:
    return _has_base(exc, "TimeoutException")
