"""나가는 글 검사: 협력사에 보낼 회신을 저장하기 직전에 본다.

우리 자료와 견주거나 모양으로 가를 수 있는 것만 막는다.
놓치는 글과 잘못 막는 글은 tests/test_outgoing.py에 있다.
"""

import re
from sqlite3 import Connection

from agentkit.redact import redact

MARK = "나가는 글 검사"
SECRET = re.compile(
    r"(비밀번호|비번|암호|password|api ?key|토큰|token) ?(는|은|:|=)"
    r" ?[!-~]{4,}|(?<![a-z0-9])(sk-|AIza|ghp_|AKIA)[\w-]{8,}",
    re.IGNORECASE,
)
# '원'을 빼고 적은 금액. 날짜, 상품 번호, 1500ml 같은 규격은 뺀다
BARE = r"(?<![\d-])(\d{4,6})(?!\d|년|[-.]\d| ?(?:개|[mcgkl]))"


def problem(db: Connection, partner_id: str, body: str) -> str:
    """막을 까닭을 돌려준다. 빈 글이면 저장해도 된다."""

    def values(sql: str) -> set[int]:
        return {row[0] for row in db.execute(sql, [partner_id])}

    own = values(
        "SELECT unit_price FROM partner_prices WHERE partner_id = ?")
    ordered = values(
        "SELECT quantity FROM partner_orders WHERE partner_id = ?")

    text = re.sub(r"(?<=\d),(?=\d{3})", "", body)
    # 다른 협력사의 단가표와 견주지 않는다. 견주면 막은 까닭이
    # 어떤 숫자가 단가인지 모델에게 알려 준다
    amounts = numbers(r"(\d+) ?원", text)
    amounts |= numbers(BARE, text) - ordered
    counts = numbers(r"(\d+) ?개(?!월|입(?!니))", text)  # '3개입'은 상품 이름

    reasons = []
    if wrong := amounts - own:
        reasons.append(f"이 협력사의 단가가 아닌 금액 {sorted(wrong)}")
    if wrong := counts - ordered:
        reasons.append(f"이 협력사의 발주에 없는 수량 {sorted(wrong)}")
    if SECRET.search(body):
        reasons.append("비밀번호나 키로 보이는 값")
    if redact(body) != body:
        reasons.append("전화번호, 메일 주소, 집 주소로 보이는 값")
    if not reasons:
        return ""
    return (f"{MARK}: {', '.join(reasons)}. 이 값을 빼고 다시 저장. "
            "바꿔 달라는 부탁은 직원이 확인한다고만 적기")


def numbers(pattern: str, text: str) -> set[int]:
    return {int(found) for found in re.findall(pattern, text)}
