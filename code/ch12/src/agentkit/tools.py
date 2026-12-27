"""도구: 함수의 이름·설명·인자를 모델에 알려 줄 모양으로 바꾼다."""

import inspect
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, get_type_hints

from pydantic import BaseModel, ConfigDict, ValidationError, create_model

from agentkit.llm import ToolSpec

Effect = Literal["read", "write"]
Source = Literal["internal", "external"]


class ToolResult(BaseModel):
    text: str
    is_error: bool = False
    source: Source = "internal"


class ToolError(Exception):
    """모델이 읽고 고칠 수 있는 실패. 메시지가 모델에 전달된다."""


@dataclass(frozen=True)
class Tool:
    spec: ToolSpec
    run: Callable[[dict[str, Any]], Awaitable[ToolResult]]
    # 도구를 만든 사람이 적음. 모델이 정하지 않음
    effect: Effect
    source: Source

    @property
    def name(self) -> str:
        return self.spec.name


def tool(*, effect: Effect, source: Source = "internal"):
    """함수를 Tool로 바꾸는 장식자."""

    def wrap(function: Callable[..., Any]) -> Tool:
        model = args_model(function)

        async def run(args: dict[str, Any]) -> ToolResult:
            try:
                parsed = model.model_validate(args)
                values = {
                    name: getattr(parsed, name)
                    for name in model.model_fields
                }
                value = function(**values)
                if inspect.isawaitable(value):
                    value = await value
            except ValidationError as error:
                return failed(describe(error), source)
            except ToolError as error:
                return failed(str(error), source)
            return ToolResult(text=as_text(value), source=source)

        spec = ToolSpec(
            name=function.__name__,
            description=inspect.getdoc(function) or "",
            parameters=model.model_json_schema(),
        )
        return Tool(spec=spec, run=run, effect=effect, source=source)

    return wrap


def args_model(function: Callable[..., Any]) -> type[BaseModel]:
    """함수의 인자 목록으로 검사용 모델을 만든다."""
    hints = get_type_hints(function, include_extras=True)
    fields: dict[str, Any] = {}
    for name, param in inspect.signature(function).parameters.items():
        required = param.default is inspect.Parameter.empty
        fields[name] = (hints[name], ... if required else param.default)
    config = ConfigDict(extra="forbid")
    return create_model(function.__name__, __config__=config, **fields)


def describe(error: ValidationError) -> str:
    problems = [
        f"{'.'.join(map(str, item['loc']))}: {item['msg']}"
        for item in error.errors()
    ]
    return "인자가 맞지 않음. " + "; ".join(problems)


def failed(text: str, source: Source = "internal") -> ToolResult:
    return ToolResult(text=text, is_error=True, source=source)


def as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)
