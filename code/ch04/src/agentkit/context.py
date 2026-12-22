"""모델에 넘길 내용 고르기: 지우기, 요약하기, 고정하기."""

import json
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from agentkit.llm import LLM, Message, Reply, Request, Usage
from agentkit.loop import Prepare

CLEARED = "[앞에서 읽은 결과라 지움. 필요하면 다시 조회]"

SUMMARY = """\
아래는 고객과 상담원이 나눈 대화의 앞부분이다.
다음 상담원이 이어받을 수 있게 세 문장으로 요약한다."""

KEEP_REQUESTS = SUMMARY + """
지금도 지켜야 할 고객의 부탁은 하나도 빠뜨리지 않고 적는다.
바뀐 부탁은 마지막 것만 적고, 없던 일로 한 부탁은 적지 않는다."""

REQUESTS = """\
아래 대화에서 고객이 해 달라고 부탁한 것을 빠짐없이 순서대로 적는다.
- no는 글 번호, quote는 부탁한 문장을 한 글자도 바꾸지 않고 옮긴 것이다.
- about은 무엇에 대한 부탁인지다. 앞의 부탁을 바꾸거나 없던 일로 하면
  앞과 똑같은 말로 적는다.
- 없던 일로 해 달라는 글이면 withdrawn을 true로 적는다.
- 질문은 부탁이 아니다. 상담원이 처리했다고 답한 부탁도 적는다."""

REQUEST_LIST = {
    "type": "object",
    "properties": {"requests": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "no": {"type": "integer"},
            "about": {"type": "string"},
            "quote": {"type": "string"},
            "withdrawn": {"type": "boolean"},
        },
        "required": ["no", "about", "quote", "withdrawn"],
    }}},
    "required": ["requests"],
}

# "#11 2026-12-11 고객: ..." 모양의 줄만 고객이 쓴 글로 봄
CUSTOMER = re.compile(r"#(\d+) (?:[\d-]+ )?고객: (.*)")


@dataclass
class View:
    """모델에 보여 줄 글과, 만드는 데 쓴 사용량."""

    text: str
    usage: Usage = field(default_factory=Usage)
    model_calls: int = 0
    note: str = ""  # 만들다가 생긴 문제


def clear_old_results(
    keep: int = 2, always: Collection[str] = ()
) -> Prepare:
    """최근 결과 keep개와 always에 적은 도구의 결과만 남긴다."""

    def prepare(messages: list[Message]) -> list[Message]:
        results = [
            m.call_id for m in messages
            if m.role == "tool" and m.name not in always
        ]
        old = set(results[:-keep])
        return [
            m.model_copy(update={"text": CLEARED})
            if m.role == "tool" and m.call_id in old else m
            for m in messages
        ]

    return prepare


async def summarize(
    lines: Sequence[str], llm: LLM, keep_last: int = 3,
    system: str = SUMMARY,
) -> View:
    """오래된 줄은 요약하고 최근 줄은 그대로 둔다."""
    old, recent = lines[:-keep_last], lines[-keep_last:]
    if not old:
        return View("\n".join(recent))
    reply = await llm.ask(Request(
        system=system,
        messages=[Message(role="user", text="\n".join(old))],
    ))
    text = f"[앞 대화 요약]\n{reply.message.text}\n[최근 대화]\n"
    return View(text + "\n".join(recent), reply.usage, 1)


async def summarize_and_pin(
    lines: Sequence[str], llm: LLM, keep_last: int = 3
) -> View:
    """요약 위에, 지금도 유효한 고객의 부탁을 원문 그대로 붙인다."""
    view = await summarize(lines, llm, keep_last)
    if view.model_calls == 0:
        return view
    reply = await llm.ask(Request(
        system=REQUESTS,
        messages=[Message(role="user", text="\n".join(lines))],
        output_schema=REQUEST_LIST,
    ))
    usage, calls = view.usage + reply.usage, view.model_calls + 1
    found = read_requests(reply)
    if found is None:  # 요약만 넘기고, 못 읽었다고 남김
        return View(view.text, usage, calls, "부탁 목록을 못 읽음")
    pinned = latest_requests(lines, found)
    text = "\n".join(["[고객의 부탁(원문)]", *pinned, view.text])
    return View(text, usage, calls)


def latest_requests(
    lines: Sequence[str], found: Sequence[dict]
) -> list[str]:
    """모델이 찾은 부탁에서 고객이 쓴 마지막 것만 남긴다."""
    said = {
        int(match[1]): match[2] for match in map(CUSTOMER.fullmatch, lines)
        if match
    }
    latest: dict[str, str] = {}
    for item in sorted(found, key=lambda item: item["no"]):
        if item["no"] not in said:
            continue  # 상담원의 글이거나 없는 번호
        latest.pop(item["about"], None)  # 같은 일의 앞선 부탁은 버림
        quote = item["quote"].strip()
        if quote and quote in said[item["no"]] and not item["withdrawn"]:
            latest[item["about"]] = f'- #{item["no"]} 고객: "{quote}"'
    return list(latest.values())


def read_requests(reply: Reply) -> list[dict] | None:
    """빈 답, 끊긴 답, 모양이 다른 답이면 None."""
    kinds = {"no": int, "about": str, "quote": str, "withdrawn": bool}
    try:
        found = json.loads(reply.message.text)["requests"]
        right = all(
            type(item[key]) is kind
            for item in found for key, kind in kinds.items()
        )
    except (ValueError, KeyError, TypeError):
        return None
    return found if reply.finished and right else None
