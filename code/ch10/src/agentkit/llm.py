"""공급자 인터페이스: 모델 회사가 달라도 같은 모양으로 부른다."""

import os
import time
from typing import Any, Literal, Protocol

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, Field

DEFAULT_MODEL = "gemini-3.5-flash-lite"

# 100만 토큰당 달러: 입력, 저장된 입력, 출력 (2026-12-22 확인)
PRICES = {
    "gemini-3.5-flash-lite": (0.30, 0.03, 2.50),
    "gemini-3.8-flash": (0.75, 0.075, 3.75),
    "gemini-3.6-flash": (0.75, 0.075, 3.75),
}


class Usage(BaseModel):
    input: int = 0  # cached를 포함한 전체 입력
    cached: int = 0
    output: int = 0  # 생각 토큰 포함

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            input=self.input + other.input,
            cached=self.cached + other.cached,
            output=self.output + other.output,
        )


class ToolCall(BaseModel):
    """모델이 실행해 달라고 요청한 도구 하나."""

    id: str
    name: str
    args: dict[str, Any] = Field(default_factory=dict)


class Message(BaseModel):
    """대화 기록 한 줄. 역할에 따라 쓰는 칸이 다르다."""

    role: Literal["user", "model", "tool"]
    text: str = ""
    # model: 요청한 도구, 공급자가 준 원래 응답
    calls: list[ToolCall] = Field(default_factory=list)
    provider: str = ""
    raw: list[dict[str, Any]] = Field(default_factory=list)
    # tool: 어느 요청의 결과이고 어디서 온 자료인가
    call_id: str = ""
    name: str = ""
    is_error: bool = False
    source: Literal["internal", "external"] = "internal"


class ToolSpec(BaseModel):
    """모델에 알려 주는 도구 설명."""

    name: str
    description: str
    parameters: dict[str, Any]


class Request(BaseModel):
    system: str = ""
    messages: list[Message]
    tools: list[ToolSpec] = Field(default_factory=list)
    # 답의 JSON 형식을 정할 때만 씀
    output_schema: dict[str, Any] | None = None


class Reply(BaseModel):
    message: Message
    usage: Usage
    model: str
    seconds: float
    finished: bool = True  # 길이 제한 등으로 끊긴 응답은 False


class LLM(Protocol):
    model: str

    async def ask(self, request: Request) -> Reply: ...


def cost_usd(usage: Usage, model: str) -> float:
    fresh, cached, output = PRICES[model]
    total = (usage.input - usage.cached) * fresh
    total += usage.cached * cached + usage.output * output
    return total / 1_000_000


class GeminiLLM:
    provider = "gemini"

    def __init__(self, model: str | None = None):
        load_dotenv()
        self.model = model or os.getenv("AGENT_MODEL", DEFAULT_MODEL)
        if self.model not in PRICES:  # 부르고 나서 멈추지 않게
            raise ValueError(f"{self.model}: PRICES에 가격을 먼저 적기")
        self._client = genai.Client(http_options={"timeout": 60_000})

    async def ask(self, request: Request) -> Reply:
        started = time.perf_counter()
        with CreditCheck():
            response = await self._client.aio.interactions.create(
                model=self.model,
                store=False,  # 대화를 공급자 서버에 남기지 않음
                input=to_gemini(request.messages),
                **gemini_options(request),
            )
        return Reply(
            message=from_gemini(response),
            usage=gemini_usage(response.usage),
            model=self.model,
            seconds=time.perf_counter() - started,
            finished=response.status in ("completed", "requires_action"),
        )


def gemini_options(request: Request) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if request.system:
        options["system_instruction"] = request.system
    if request.tools:
        options["tools"] = [
            {"type": "function", **tool.model_dump()}
            for tool in request.tools
        ]
    if request.output_schema:
        options["response_format"] = {
            "type": "text",
            "mime_type": "application/json",
            "schema": request.output_schema,
        }
    return options


def to_gemini(messages: list[Message]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for message in messages:
        text = [{"type": "text", "text": message.text}]
        if message.role == "user":
            steps.append({"type": "user_input", "content": text})
        elif message.role == "tool":
            steps.append({
                "type": "function_result",
                "call_id": message.call_id,
                "name": message.name,
                "result": text,
                "is_error": message.is_error,
            })
        elif message.provider == "gemini":
            steps += message.raw  # 생각 서명까지 받은 그대로
        else:
            steps.append({"type": "model_output", "content": text})
    return steps


def from_gemini(response: Any) -> Message:
    raw = [
        step.model_dump(mode="json", exclude_none=True)
        for step in response.steps or []  # 빈 응답도 옴
    ]
    calls = [
        ToolCall(id=s["id"], name=s["name"], args=s["arguments"])
        for s in raw
        if s["type"] == "function_call"
    ]
    return Message(
        role="model",
        text=response.output_text or "",
        calls=calls,
        provider="gemini",
        raw=raw,
    )


def gemini_usage(usage: Any) -> Usage:
    thought = usage.total_thought_tokens or 0
    return Usage(
        input=usage.total_input_tokens or 0,
        cached=usage.total_cached_tokens or 0,
        output=(usage.total_output_tokens or 0) + thought,
    )


class NoCredit(RuntimeError):
    """선불 잔액이 없음. 다시 불러도 같으므로 실행을 멈춘다."""


class CreditCheck:
    """402 오류를 한국어 NoCredit으로 바꾼다. 다른 오류는 그대로 둔다."""

    def __enter__(self) -> None: ...

    def __exit__(self, error_type, error, trace) -> None:
        if getattr(error, "status_code", None) == 402:
            raise NoCredit(
                "Gemini 선불 잔액이 없어 멈춤(402). AI Studio의 결제 화면에서 "
                "잔액을 채운 뒤 같은 명령을 다시 실행하기"
            ) from None
