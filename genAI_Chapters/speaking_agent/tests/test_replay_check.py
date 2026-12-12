
from google.genai import types

from scripts import replay_check


def test_report_roundtrip_comparison_passes_when_contents_match(monkeypatch, capsys):
    content = types.Content(
        role="user",
        parts=[types.Part(text="hello")],
    )
    stored = [content.model_dump(mode="json", exclude_none=True)]

    signatures_reported = []
    monkeypatch.setattr(
        replay_check,
        "report_signatures",
        lambda stored, rebuilt: signatures_reported.append((stored, rebuilt)),
    )

    result = replay_check._report_roundtrip_comparison(stored, [content])

    assert result is True
    assert "PASS round trip equal" in capsys.readouterr().out
    assert len(signatures_reported) == 1


def test_report_roundtrip_comparison_reports_mismatch(monkeypatch, capsys):
    content = types.Content(
        role="user",
        parts=[types.Part(text="hello")],
    )
    stored = [{"role": "user", "parts": [{"text": "different"}]}]

    differences = []
    signatures_reported = []

    monkeypatch.setattr(
        replay_check,
        "print_first_difference",
        lambda expected, actual: differences.append((expected, actual)),
    )
    monkeypatch.setattr(
        replay_check,
        "report_signatures",
        lambda stored, rebuilt: signatures_reported.append((stored, rebuilt)),
    )

    result = replay_check._report_roundtrip_comparison(stored, [content])

    assert result is False
    assert "FAIL round trip equal" in capsys.readouterr().out
    assert len(differences) == 1
    assert len(signatures_reported) == 1


def test_report_roundtrip_comparison_reports_signatures_even_on_match(monkeypatch):
    content = types.Content(
        role="user",
        parts=[types.Part(text="hello")],
    )
    stored = [content.model_dump(mode="json", exclude_none=True)]

    called = []
    monkeypatch.setattr(
        replay_check,
        "report_signatures",
        lambda stored, rebuilt: called.append(True),
    )

    replay_check._report_roundtrip_comparison(stored, [content])

    assert called == [True]
