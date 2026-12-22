"""모델 회사로 나가기 전에 정해진 모양의 개인정보를 가린다.

아래에 적은 모양만 찾는다. 놓치는 값은 tests/test_redact.py에 있다.
"""

import re

from agentkit.llm import ToolCall
from agentkit.loop import Dispatch
from agentkit.state import RunState
from agentkit.tools import ToolResult

# 붙임표, 점, 괄호, 빗금, 빈칸, 길이가 다른 줄표
GAP = r"[-.)/ \u2010-\u2015\u2212]{0,3}"
PHONES = "|".join([
    rf"0\d{{1,2}}{GAP}\d{{3,4}}{GAP}\d{{4}}",
    rf"\+82{GAP}(\(0\){GAP})?\d{{1,2}}{GAP}\d{{3,4}}{GAP}\d{{4}}",
    r"82[- ]\d{1,2}[- ]\d{3,4}[- ]\d{4}",  # +를 뺀 나라 번호
    r"0( \d){8,10}",  # 한 글자씩 띄움
])
PATTERNS = {
    "메일 주소": r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+",
    "전화번호": rf"(?<!\d)({PHONES})(?!\d)",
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
