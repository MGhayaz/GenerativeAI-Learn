
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from models.schemas import ToolDefinition, ToolResult
from tools import registry
from tools.executor import _validate_tool_arguments, execute_tool_call


class SampleArgs(BaseModel):
    city: str


def test_valid_arguments_are_normalized() -> None:
    result = _validate_tool_arguments(
        schema=SampleArgs,
        raw_arguments={"city": "Hyderabad"},
    )

    assert result == {"city": "Hyderabad"}


def test_missing_arguments_use_empty_dict_fallback() -> None:
    result = _validate_tool_arguments(
        schema=SampleArgs,
        raw_arguments=None,
    )

    assert isinstance(result, ToolResult)
    assert result.success is False
    assert result.error is not None
    assert result.error.startswith("Invalid tool arguments:")


def test_invalid_arguments_return_validation_error() -> None:
    result = _validate_tool_arguments(
        schema=SampleArgs,
        raw_arguments={"city": 123},
    )

    assert isinstance(result, ToolResult)
    assert result.success is False
    assert result.error is not None
    assert result.error.startswith("Invalid tool arguments:")


def test_execute_tool_call_passes_validated_arguments_to_function(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called_with = {}

    def fake_tool(city: str) -> str:
        called_with["city"] = city
        return f"Weather for {city}"

    monkeypatch.setitem(
        registry.TOOL_REGISTRY,
        "sample",
        ToolDefinition(
            function=fake_tool,
            schemas=SampleArgs,
            description="Test tool",
        ),
    )

    result = execute_tool_call(
        SimpleNamespace(name="sample", args={"city": "Hyderabad"})
    )

    assert result.success is True
    assert result.result == "Weather for Hyderabad"
    assert called_with == {"city": "Hyderabad"}


def test_invalid_tool_arguments_do_not_execute_function(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_tool(city: str) -> str:
        pytest.fail("Tool must not run when arguments fail validation")

    monkeypatch.setitem(
        registry.TOOL_REGISTRY,
        "sample",
        ToolDefinition(
            function=unexpected_tool,
            schemas=SampleArgs,
            description="Test tool",
        ),
    )

    result = execute_tool_call(
        SimpleNamespace(name="sample", args={"city": 123})
    )

    assert result.success is False
    assert result.error is not None
    assert result.error.startswith("Invalid tool arguments:")
