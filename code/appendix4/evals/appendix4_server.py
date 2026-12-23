"""--live로 잴 때 서버를 살핀다. 고장이면 까닭을 알리고 멈춘다."""

import hashlib
import json
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from openai import APIConnectionError, APIStatusError

from agentkit.llm import Reply, ToolSpec
from agentkit.recorder import Recorder

AGAIN = "같은 명령을 다시 실행하면 이어서 잼"
CONTEXT = "OLLAMA_CONTEXT_LENGTH=32768"
TOO_MANY = 3  # 서버 오류가 잇달아 이만큼 나면 고장으로 본다


class Stopped(RuntimeError):
    """더 재지 않고 멈춤. 글이 그대로 화면에 나온다."""


def check_url(url: str) -> None:
    try:
        parts = urlsplit(url)
        good = parts.scheme in ("http", "https") and parts.hostname
        parts.port  # 숫자가 아니면 ValueError
    except ValueError:
        good = False
    if not good:
        raise Stopped("--url은 http://나 https://로 시작하는 주소여야 함")


def show_url(url: str) -> str:
    """화면에 보일 주소. 주소에 든 키와 비밀번호는 가린다."""
    parts = urlsplit(url)
    user, _, place = parts.netloc.rpartition("@")
    shown = f"{parts.scheme}://{'***@' if user else ''}{place}{parts.path}"
    return shown + ("?***" if parts.query else "")


def sends_key_openly(url: str, key: str) -> bool:
    """다른 컴퓨터로 가는 키가 암호화되지 않는가."""
    parts = urlsplit(url)
    if parts.scheme == "https" or not (key or parts.password):
        return False
    if parts.hostname == "localhost":
        return False
    try:
        return not ip_address(parts.hostname).is_loopback
    except ValueError:  # 숫자가 아니라 이름인 주소
        return True


def explain(error: Exception, url: str, model: str, key: str) -> str:
    """openai 오류를 한국어로. 부른 곳은 OpenAI가 아니라 url이다."""
    place = show_url(url)
    if isinstance(error, APIConnectionError):
        return (f"모델 서버에 연결하지 못함: {place}\n"
                f"서버가 켜져 있는지, 주소가 맞는지 확인하기. {AGAIN}")
    code = error.status_code
    if code in (401, 403):  # 서버의 글에 키가 섞일 수 있어 보이지 않음
        return (f"모델 서버가 키를 받지 않음({code}): {place}\n"
                f"code/.env의 LOCAL_API_KEY를 확인하기. {AGAIN}")
    said = server_words(str(error), key)
    if code == 404:
        return (f"모델 서버에 그런 모델이나 주소가 없음(404): {place}\n{said}\n"
                f"모델 이름({model}), 주소 끝의 /v1, 서버가 Responses 방식"
                "(/v1/responses)을 받는지 확인하기")
    if code == 400 and "context" in str(error).lower():
        return (f"글이 서버의 문맥 길이를 넘음(400): {place}\n{said}\n"
                f"Ollama면 {CONTEXT}로 서버를 다시 띄우기. 그대로 다시 "
                f"실행하면 같은 곳에서 또 멈춤. 띄운 뒤 {AGAIN}")
    return f"모델 서버가 요청을 거절함({code}): {place}\n{said}"


def server_words(text: str, key: str) -> str:
    text = " ".join(text.split())
    return "서버의 글: " + (text.replace(key, "***") if key else text)[:200]


class Health:
    """서버 오류를 센다. 첫 호출부터, 또는 잇달아 3번이면 멈춘다."""

    def __init__(self, url: str, model: str, key: str = ""):
        self.url, self.model, self.key = url, model, key
        self.calls = self.failures = 0

    def refuse(self, error: APIConnectionError | APIStatusError) -> Stopped:
        return Stopped(explain(error, self.url, self.model, self.key))

    def check(self, reply: Reply) -> None:
        self.calls += 1
        self.failures = self.failures + 1 if server_failed(reply) else 0
        first = self.calls == 1 and self.failures
        if first or self.failures >= TOO_MANY:
            when = "첫 호출부터" if first else f"잇달아 {TOO_MANY}번"
            said = server_words(reply.message.raw[0]["text"], self.key)
            raise Stopped(
                f"모델 서버가 {when} 오류를 내서 멈춤: {show_url(self.url)}\n"
                f"{said}\n모델의 성적이 아니므로 이 실패는 저장하지 않음. "
                f"서버를 고친 뒤 {AGAIN}"
            )


def server_failed(reply: Reply) -> bool:
    raw = reply.message.raw
    return bool(raw) and raw[0].get("type") == "server_error"


def forget_failures(recorder: Recorder) -> None:
    """끝에 잇달아 적힌 서버 오류를 지운다. 이어 갈 때 다시 부른다."""
    keys = list(recorder._replies)  # 받은 순서
    while keys and server_failed(recorder._replies[keys[-1]]):
        del recorder._replies[keys.pop()]
    if not keys:
        recorder.part.unlink(missing_ok=True)
    elif recorder.part.exists():
        with recorder.part.open(encoding="utf-8") as file:
            lines = file.readlines()
        with recorder.part.open("w", encoding="utf-8") as file:
            file.writelines(lines[:len(keys) + 1])  # 첫 줄은 머리글


class Setup:
    """재는 조건을 적어 두고, 이어 갈 때 같은지 본다."""

    def __init__(self, path: Path, url: str, tools: list[ToolSpec], **more):
        self.path = path
        self.part = path.with_suffix(".part")
        self.note = path.with_suffix(".setup.part")
        body = json.dumps([tool.model_dump() for tool in tools])
        self.now = {
            "서버 주소": show_url(url),
            "도구 정의": hashlib.sha256(body.encode()).hexdigest()[:16],
            **more,
        }

    def check(self) -> None:
        if self.path.exists():
            raise Stopped(
                f"이미 끝난 결과가 있어 멈춤: {self.path}\n"
                "다시 보려면 --live와 --url을 빼기. 새로 재려면 "
                "--name our처럼 이름을 붙여 다른 파일에 남기기"
            )
        if self.part.exists():
            self.compare()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.now, ensure_ascii=False)
        self.note.write_text(text, encoding="utf-8")

    def compare(self) -> None:
        before = {}
        if self.note.exists():
            before = json.loads(self.note.read_text(encoding="utf-8"))
        changed = [
            f"{name}: {before.get(name, '모름')} -> {value}"
            for name, value in self.now.items() if before.get(name) != value
        ]
        if changed:
            raise Stopped("\n".join([
                "재던 조건이 바뀌어 이어 가지 않음", *changed,
                "이어 가려면 조건을 되돌리기. 새로 재려면 --name으로 다른 "
                f"이름을 붙이거나 {self.part}를 지우기",
            ]))

    def done(self) -> None:
        self.note.unlink(missing_ok=True)
