"""응답 저장: 새로 부른 응답을 파일에 남기고 그대로 다시 본다."""

import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from agentkit.llm import (
    LLM, GeminiLLM, LocalLLM, OpenAILLM, Reply, Request
)


class MissingRecording(LookupError):
    """다시 보기에 맞는 응답이 파일에 없음."""


class Recorder:
    """실험 하나의 응답을 파일 하나에 담는다."""

    def __init__(self, path: str | Path, llm: LLM | None, model: str):
        self.path = Path(path)
        self.part = self.path.with_suffix(".part")  # 끝나기 전까지
        self.llm = llm  # None이면 다시 보기
        self.model = model
        self.recorded_on = ""
        self._replies: dict[str, Reply] = {}
        self._used: set[str] = set()

    def __enter__(self) -> "Recorder":
        if self.llm is None:
            self._load(self.path)
        elif drop_cut_line(self.part):
            self._load(self.part)  # 끊긴 실험을 이어 감
        else:
            self.recorded_on = date.today().isoformat()
            self.path.parent.mkdir(parents=True, exist_ok=True)
        return self

    def __exit__(self, error_type, error, trace) -> None:
        if self.llm is None:
            return
        if error_type is None:
            self._save()  # 끝까지 간 실험만 이전 파일을 덮어씀
        elif self.part.exists():
            print(
                f"받은 응답 {len(self._replies)}개는 {self.part}에 있음. "
                "같은 명령을 다시 실행하면 이어 감", file=sys.stderr,
            )

    def run(self, name: str, trial: int = 1) -> "RecordedRun":
        """실행 하나가 쓸 모델. 실행마다 새로 만든다."""
        return RecordedRun(self, name, trial)

    async def call(self, key: str, request: Request) -> None:
        """새로 불러 받는 대로 적는다. 이미 받은 것은 건너뛴다."""
        if key in self._used:
            raise ValueError(f"실행 이름과 시도 번호가 겹침: {key}")
        self._used.add(key)
        if key not in self._replies:
            self._replies[key] = await self.llm.ask(request)
            self._append(key)

    def _load(self, path: Path) -> None:
        if not path.exists():
            raise MissingRecording(f"저장한 응답이 없음: {path}")
        with path.open(encoding="utf-8") as file:
            head = json.loads(next(file))
            self.model = self.model or head["model"]
            self.recorded_on = head["recorded_on"]
            for line in file:
                row = json.loads(line)
                reply = Reply.model_validate(row["reply"])
                self._replies[row["key"]] = reply

    def _append(self, key: str) -> None:
        lines = [self._line(key)]
        if not self.part.exists():
            lines.insert(0, self._head())
        with self.part.open("a", encoding="utf-8") as file:
            file.writelines(lines)

    def _save(self) -> None:
        lines = [self._line(key) for key in sorted(self._used)]
        with self.path.open("w", encoding="utf-8") as file:
            file.writelines([self._head(), *lines])
        self.part.unlink(missing_ok=True)

    def _head(self) -> str:
        head = {"model": self.model, "recorded_on": self.recorded_on}
        return json.dumps(head) + "\n"

    def _line(self, key: str) -> str:
        reply = self._replies[key].model_dump(exclude_defaults=True)
        row = {"key": key, "reply": reply}
        return json.dumps(row, ensure_ascii=False) + "\n"


class RecordedRun:
    """LLM과 같은 모양이라 부르는 쪽은 차이를 모른다."""

    def __init__(self, recorder: Recorder, name: str, trial: int):
        self.recorder = recorder
        self.model = recorder.model
        self.name = name
        self.trial = trial
        self.step = 0
        self.seconds = 0.0  # 모델을 기다린 시간의 합

    async def ask(self, request: Request) -> Reply:
        self.step += 1
        key = self._key(request)
        if self.recorder.llm is not None:
            await self.recorder.call(key, request)
        replies = self.recorder._replies
        if key not in replies:
            raise MissingRecording(
                f"{key}: 요청이 저장할 때와 다름. --live로 새로 부르기"
            )
        self.seconds += replies[key].seconds
        return replies[key].model_copy(deep=True)

    def _key(self, request: Request) -> str:
        body = f"{self.model}\n{request.model_dump_json()}"
        digest = hashlib.sha256(body.encode()).hexdigest()[:16]
        # 실행 이름, 시도 번호, 실행 안에서의 순서, 모델과 요청 내용
        return f"{self.name}#{self.trial}/{self.step:02d}-{digest}"


def open_recorder(
    path: str | Path, live: bool, model: str | None = None
) -> Recorder:
    """--live면 새로 부르고, 아니면 저장한 응답을 다시 본다."""
    if not live:
        return Recorder(path, llm=None, model="")
    llm = new_llm(model)
    return Recorder(path, llm=llm, model=llm.model)


def new_llm(model: str | None = None) -> LLM:
    """모델 이름으로 부를 곳을 고른다. 자료를 받는 곳도 함께 바뀐다."""
    load_dotenv()
    name = model or os.getenv("AGENT_MODEL", "")
    if ":" in name:  # '모델:크기' 모양은 Ollama. gpt-oss:20b도 여기로
        return LocalLLM(name)
    if name.startswith("gpt-"):
        return OpenAILLM(name)
    return GeminiLLM(model)


def ask_llm(path: str | Path, name: str, live: bool) -> LLM:
    """묻기 명령이 쓰는 모델. 새로 부른 답은 저장하지 않는다."""
    if live:
        return new_llm()
    with open_recorder(path, live=False) as recorder:
        return recorder.run(name)


def drop_cut_line(part: Path) -> bool:
    """강제로 꺼져 잘린 마지막 줄만 버린다. 이어 갈 것이 있으면 True."""
    if not part.exists():
        return False
    body = part.read_bytes()
    whole = body.rfind(b"\n") + 1  # 온전한 줄은 줄바꿈으로 끝남
    if whole < len(body):
        with part.open("r+b") as file:
            file.truncate(whole)
        print("잘린 마지막 줄 하나를 버리고 이어 감", file=sys.stderr)
    if whole == 0:
        part.unlink()
    return whole > 0
