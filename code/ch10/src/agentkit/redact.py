"""모델 회사로 나가기 전에 정해진 모양의 개인정보를 가린다.

아래에 적은 모양만 찾는다. 놓치는 값은 tests/test_redact.py에 있다.
"""

import re

from agentkit.llm import ToolCall
from agentkit.loop import Dispatch
from agentkit.state import RunState
from agentkit.tools import ToolResult

PATTERNS = {
    "메일 주소": r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+",
    "전화번호": r"(?<!\d)0\d{1,2}[-.) ]{0,3}\d{3,4}[-. ]{0,3}\d{4}(?!\d)",
    "주소": r"([가-힣]+[시도] )?[가-힣]+[시군구] [가-힣\d]+"
    r"([로길] ?\d+(?![\d개])|동 \d+-\d+)(, ?\d+호)?",
}


def redact(text: str) -> str:
    for kind, pattern in PATTERNS.items():
        text = re.sub(pattern, f"[{kind} 가림]", text)
    return text


def with_redaction(inner: Dispatch) -> Dispatch:
    """실제 도구 바로 바깥에 둔다. 상태에는 가린 결과만 남는다."""

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        result = await inner(call, state)
        return result.model_copy(update={"text": redact(result.text)})

    return dispatch
