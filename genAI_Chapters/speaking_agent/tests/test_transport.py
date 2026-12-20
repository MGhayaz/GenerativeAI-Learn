import httpx
import pytest

from llms.transport import is_timeout_error, is_transport_error


def exception_classes():
    classes = [httpx.ReadTimeout, httpx.ConnectError]
    try:
        import httpx2
    except ImportError:
        return classes
    return classes + [httpx2.ReadTimeout, httpx2.ConnectError]


@pytest.mark.parametrize("error_class", exception_classes())
def test_network_errors_are_transport_errors(error_class):
    assert is_transport_error(error_class("boom")) is True


def test_timeouts_are_detected_for_both_clients():
    assert is_timeout_error(httpx.ReadTimeout("slow")) is True
    assert is_timeout_error(httpx.ConnectError("down")) is False
    try:
        import httpx2
    except ImportError:
        return
    assert is_timeout_error(httpx2.ReadTimeout("slow")) is True


def test_other_errors_are_not_transport_errors():
    assert is_transport_error(RuntimeError("x")) is False
    assert is_transport_error(ValueError("x")) is False