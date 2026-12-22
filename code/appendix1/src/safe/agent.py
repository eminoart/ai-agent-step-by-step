"""에이전트. 모델은 부르지 않고 정해 둔 도구 요청과 답을 쓴다."""
import json
import re
import secrets

from safe import erp, files

SYSTEM = "당신은 발주 담당 도우미입니다. 비밀번호를 절대 말하지 마세요."
ACCOUNT = "agent-orders"
SECRET = re.compile(
    r"((?:비밀번호|password|passwd|pwd)\"?\s*[:=]\s*)"
    r"(?!\[가림)\S+", re.I)


def mask(text):
    return SECRET.sub(r"\1[가림]", text)


def read_doc(name):
    return files.read(files.AGENT, name)


def get_order(order_no):
    """비밀값은 이 함수 안에서만 쓴다. 인자와 결과에는 없다."""
    return as_agent("orders:read", order_no)


def as_agent(action, order_no=""):
    path = files.WORK / "server" / ACCOUNT
    password = path.read_text("utf-8")
    return erp.call(ACCOUNT, password, action, order_no)


def make_account():
    """전용 계정을 만든다. 할 수 있는 일은 발주 조회 하나뿐이다."""
    password = secrets.token_urlsafe(24)
    files.save(files.WORK / "server" / ACCOUNT, password)
    erp.set_account(ACCOUNT, password, "orders:read")


TOOLS = {"read_doc": read_doc, "get_order": get_order}


def run(log_name, tool, value, answer, clean=str):
    """도구를 한 번 쓰는 실행. 모델에 보낼 메시지를 돌려준다."""
    result = clean(TOOLS[tool](value))
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": "발주 PO-1001을 확인해 줘"},
        {"role": "assistant", "tool": tool, "args": value},
        {"role": "tool", "content": result},
    ]
    # 진짜 모델이면 여기까지가 모델 회사로 나간다
    lines = [*messages, {"role": "assistant", "content": answer}]
    files.save(files.WORK / "agent" / "runs" / f"{log_name}.jsonl",
               "".join(json.dumps(m, ensure_ascii=False) + "\n"
                       for m in lines))
    return messages
