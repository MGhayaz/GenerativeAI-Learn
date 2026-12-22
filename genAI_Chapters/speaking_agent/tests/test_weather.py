from types import SimpleNamespace

import requests

from tools import weather as weather_module


def install_get(monkeypatch, outcome):
    calls = []

    def get(url, params=None, timeout=None):
        calls.append({"url": url, "params": params, "timeout": timeout})
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(weather_module.requests, "get", get)
    return calls


def test_city_is_url_encoded_and_timeout_comes_from_config(monkeypatch):
    response = SimpleNamespace(text=" Pune: +27C \n", raise_for_status=lambda: None)
    calls = install_get(monkeypatch, response)

    result = weather_module.weather("New York/../x?y=1")

    assert result.success is True and result.result == "Pune: +27C"
    assert calls[0]["url"] == "https://wttr.in/New%20York%2F..%2Fx%3Fy%3D1"
    assert calls[0]["params"] == {"format": 3}
    assert calls[0]["timeout"] == weather_module.settings.weather_timeout_seconds


def test_request_failure_becomes_failed_result(monkeypatch):
    install_get(monkeypatch, requests.ConnectionError("down"))
    result = weather_module.weather("Pune")
    assert result.success is False and "Weather request failed" in result.error