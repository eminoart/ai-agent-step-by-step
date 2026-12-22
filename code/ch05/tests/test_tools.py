"""도구: 함수에서 설명 만들기, 인자 검사, 오류 돌려주기."""

from typing import Annotated

import pytest
from pydantic import Field

from agentkit.tools import ToolError, tool


@tool(effect="write", source="external")
def move(
    sku: Annotated[str, Field(description="상품 번호")], count: int = 1
) -> dict:
    """재고를 옮긴다."""
    if count > 9:
        raise ToolError("한 번에 9개까지. count를 줄이기")
    return {"sku": sku, "count": count}


def test_spec_comes_from_function():
    spec = move.spec
    assert (spec.name, spec.description) == ("move", "재고를 옮긴다.")
    assert spec.parameters["required"] == ["sku"]
    sku = spec.parameters["properties"]["sku"]
    assert sku["description"] == "상품 번호"


def test_effect_must_be_written_by_developer():
    with pytest.raises(TypeError):
        tool()


async def test_result_carries_source():
    result = await move.run({"sku": "MP-1"})
    assert result.text == '{"sku": "MP-1", "count": 1}'
    assert result.source == "external"
    assert move.effect == "write"


@pytest.mark.parametrize("args", [
    {}, {"sku": "MP-1", "count": "많이"}, {"sku": "MP-1", "모름": 1},
    {"sku": "MP-1", "count": 10},
])
async def test_wrong_args_become_error_for_model(args):
    result = await move.run(args)
    assert result.is_error
    assert result.text


async def test_bug_in_our_code_is_not_hidden():
    @tool(effect="read")
    def broken() -> str:
        """고장 난 도구."""
        raise KeyError("우리 코드의 버그")

    with pytest.raises(KeyError):
        await broken.run({})
