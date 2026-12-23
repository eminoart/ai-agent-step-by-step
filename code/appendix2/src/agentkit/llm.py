"""공급자 인터페이스: 모델 회사가 달라도 같은 모양으로 부른다."""

import json
import os
import time
from typing import Any, Literal, Protocol

from dotenv import load_dotenv
from google import genai
from openai import (
    APITimeoutError, AsyncOpenAI, DefaultAsyncHttpx2Client,
    InternalServerError,
)
from pydantic import BaseModel, Field

DEFAULT_MODEL = "gemini-3.5-flash-lite"

# 100만 토큰당 달러: 입력, 저장된 입력, 출력 (2026-12-22 확인)
PRICES = {
    "gemini-3.5-flash-lite": (0.30, 0.03, 2.50),
    "gemini-3.8-flash": (0.75, 0.075, 3.75),
    "gemini-3.6-flash": (0.75, 0.075, 3.75),
    "gpt-6-luna": (0.10, 0.01, 0.50),
    # 내 컴퓨터의 모델: 모델 사용료가 없음. 컴퓨터 비용은 세지 않음
    "qwen3.5:4b": (0, 0, 0),
    "gemma4:e4b": (0, 0, 0),
}
LOCAL_URL = "http://127.0.0.1:11434/v1"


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


class OpenAILLM:
    """같은 요청을 OpenAI에 보낸다. 자료를 받는 회사가 바뀐다."""

    provider = "openai"
    extra: dict[str, Any] = {}

    def __init__(self, model: str):
        load_dotenv()
        self.model = model
        if self.model not in PRICES:
            raise ValueError(f"{self.model}: PRICES에 가격을 먼저 적기")
        self._client = AsyncOpenAI(timeout=60)

    async def ask(self, request: Request) -> Reply:
        started = time.perf_counter()
        with CreditCheck():
            response = await self._client.responses.create(
                model=self.model,
                store=False,  # 대화를 공급자 서버에 남기지 않음
                # 요청을 캐시에도 넣지 않음. 저장된 입력 할인도 없음
                prompt_cache_options={"mode": "explicit"},
                input=to_openai(request.messages),
                **openai_options(request),
                **self.extra,
            )
        return Reply(
            message=from_openai(response),
            usage=openai_usage(response.usage),
            model=self.model,
            seconds=time.perf_counter() - started,
            finished=response.status == "completed",
        )


def inside_http(timeout: float) -> DefaultAsyncHttpx2Client:
    """적은 주소로만 보낸다. 환경 변수의 대리 서버도 거치지 않는다."""
    return DefaultAsyncHttpx2Client(
        timeout=timeout, trust_env=False, follow_redirects=False
    )


class LocalLLM(OpenAILLM):
    """내 컴퓨터나 사내 서버의 모델. 주소가 회사 안인지는 사람이 확인한다."""

    provider = "local"

    def __init__(
        self, model: str, url: str = LOCAL_URL, think: bool = False
    ):
        if "cloud" in model.lower():  # 어느 주소로 불러도 밖에서 실행됨
            raise ValueError(f"{model}: 회사 밖에서 도는 모델")
        self.model = model
        self._client = AsyncOpenAI(
            base_url=url, api_key="ollama",  # 확인하지 않는 자리 채우기
            max_retries=0, http_client=inside_http(timeout=1200),
        )
        if not think:  # 생각을 켜면 CPU에서 몇 배 느림
            self.extra = {"reasoning": {"effort": "none"}}
        # 환경 변수에 있어도 OpenAI의 조직 번호를 사내 서버로 보내지 않음
        self._client.organization = self._client.project = None

    async def ask(self, request: Request) -> Reply:
        """모델이 낸 도구 요청을 서버가 읽지 못한 것도 결과로 남긴다."""
        started = time.perf_counter()
        try:
            return await super().ask(request)
        except (InternalServerError, APITimeoutError) as error:
            note = {"type": "server_error", "text": str(error)[:500]}
            return Reply(
                message=Message(
                    role="model", provider="openai", raw=[note]
                ),
                usage=Usage(), model=self.model, finished=False,
                seconds=time.perf_counter() - started,
            )


def openai_options(request: Request) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if request.system:
        options["instructions"] = request.system
    if request.tools:
        options["tools"] = [
            # strict를 켜면 빼도 되는 인자까지 꼭 채우게 됨
            {"type": "function", "strict": False, **tool.model_dump()}
            for tool in request.tools
        ]
    if request.output_schema:
        options["text"] = {"format": {
            "type": "json_schema", "name": "answer", "strict": False,
            "schema": request.output_schema,
        }}
    return options


def to_openai(messages: list[Message]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "tool":
            # 오류를 적는 칸이 따로 없어 글에 적음
            mark = "[오류] " if message.is_error else ""
            items.append({
                "type": "function_call_output",
                "call_id": message.call_id,
                "output": mark + message.text,
            })
        elif message.provider == "openai":
            items += message.raw  # 암호로 된 생각까지 받은 그대로
        else:
            role = "user" if message.role == "user" else "assistant"
            items.append({"role": role, "content": message.text})
    return items


def from_openai(response: Any) -> Message:
    raw = [
        item.model_dump(mode="json", exclude_none=True)
        for item in response.output or []
    ]
    calls = [
        ToolCall(
            id=item["call_id"], name=item["name"],
            args=read_args(item["arguments"]),
        )
        for item in raw
        if item["type"] == "function_call"
    ]
    return Message(
        role="model", text=response.output_text or "", calls=calls,
        provider="openai", raw=raw,
    )


def read_args(text: str) -> dict[str, Any]:
    """인자가 글로 온다. 틀린 JSON은 도구의 인자 검사에 맡긴다."""
    try:
        args = json.loads(text or "{}")
    except ValueError:
        return {"읽지 못한 인자": text}
    return args if isinstance(args, dict) else {"읽지 못한 인자": text}


def openai_usage(usage: Any) -> Usage:
    if usage is None:  # 끊긴 응답에는 없을 수 있음
        return Usage()
    return Usage(
        input=usage.input_tokens,
        cached=usage.input_tokens_details.cached_tokens,
        output=usage.output_tokens,  # 생각 토큰이 이미 들어 있음
    )


class NoCredit(RuntimeError):
    """선불 잔액이 없음. 다시 불러도 같으므로 실행을 멈춘다."""


class CreditCheck:
    """잔액이 없다는 오류만 한국어 NoCredit으로 바꾼다."""

    def __enter__(self) -> None: ...

    def __exit__(self, error_type, error, trace) -> None:
        if getattr(error, "code", None) == "insufficient_quota":
            raise NoCredit(
                "OpenAI 잔액이나 한도가 없어 멈춤. 결제 화면에서 확인한 뒤 "
                "같은 명령을 다시 실행하기"
            ) from None
        if getattr(error, "status_code", None) == 402:
            raise NoCredit(
                "Gemini 선불 잔액이 없어 멈춤(402). AI Studio의 결제 화면에서 "
                "잔액을 채운 뒤 같은 명령을 다시 실행하기"
            ) from None
