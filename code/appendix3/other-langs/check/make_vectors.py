"""파이썬이 만든 예시와 기대 값을 vectors.json에 적는다."""

import json
import unicodedata
from pathlib import Path

from agentkit.approval import fingerprint
from agentkit.llm import ToolCall

OUT = Path(__file__).parents[1] / "vectors.json"
TOOL, VERSION, REASON = "refund", "2026-12-01", "MO-24101 기록과 기한·금액이 맞음"

BASE = '{"request_id": "R-01", "amount": 38000, "reason": "변심"}'
# 옮겨도 같은 값이 나와야 하는 것
SAME: dict[str, str] = {
    "기본": BASE,
    "키 순서만 바꿈":
        '{"reason": "변심", "amount": 38000, "request_id": "R-01"}',
    "원문의 띄어쓰기만 바꿈":
        '{"request_id":"R-01","amount":38000,"reason":"변심"}',
    "한글을 이스케이프로 보냄":
        json.dumps(json.loads(BASE), ensure_ascii=True),
    "겹친 객체":
        '{"items": [{"sku": "MP-1007", "count": 2}], "a": {"나": 1, "가": 2}}',
    "빈 값": '{"memo": "", "items": [], "extra": {}, "coupon": null}',
    "인자 없음": "{}",
    "참과 거짓, 0과 음수":
        '{"open": true, "gift": false, "fee": 0, "diff": -500}',
    "따옴표, 줄바꿈, 제어 문자":
        json.dumps({"memo": "\"급함\"\\ 1층\n2층\t\r\b\f\x01\x7f"}),
    "꺾쇠, 앰퍼샌드, 빗금": '{"memo": "<b>A&B</b> 1/2 \'급함\'+"}',
    "이모지, 확장 한자, 줄 구분 문자": '{"memo": "🙂 𠮷野 \u2028끝"}',
    "확장 한자가 든 키": '{"𠮷": 1, "（주）": 2}',
    "자모가 나뉜 한글(맥의 파일 이름)":
        unicodedata.normalize("NFD", '{"memo": "환불"}'),
    "소수를 글자로 보냄": '{"rate": "1.50"}',
    "안전한 가장 큰 정수": '{"n": 9007199254740991}',
}
# 언어마다 달라질 수 있는 것. 인자에 쓰지 않기로 정한다
RISKY: dict[str, str] = {
    "금액이 38000.0으로 옴": '{"amount": 38000.0}',
    "소수 1.50": '{"rate": 1.50}',
    "소수 0.1": '{"rate": 0.1}',
    "지수 1e16": '{"n": 1e16}',
    "작은 소수 0.0000001": '{"rate": 0.0000001}',
    "음수 영 -0.0": '{"diff": -0.0}',
    "2의 53제곱보다 큰 정수": '{"n": 9007199254740993}',
    "같은 키가 두 번": '{"amount": 38000, "amount": 1}',
}


def sign(name: str, args_json: str, portable: bool) -> dict:
    call = ToolCall(id="c1", name=TOOL, args=json.loads(args_json))
    return {
        "name": name, "portable": portable, "tool": TOOL,
        "args_json": args_json, "policy_version": VERSION,
        "reason": REASON,
        "sha256": fingerprint(call, VERSION, REASON),
    }


def main() -> None:
    signs = [sign(n, a, True) for n, a in SAME.items()]
    signs += [sign(n, a, False) for n, a in RISKY.items()]
    # 8장 order_key와 같은 값. 재료가 비면 키를 만들지 않는다(null)
    keys = [
        {"name": "기본", "request_id": "P-01", "sku": "MP-1007",
         "key": "P-01/MP-1007"},
        {"name": "한글", "request_id": "P-02", "sku": "머그-대",
         "key": "P-02/머그-대"},
        {"name": "상품 번호가 없음", "request_id": "P-03", "sku": None,
         "key": None},
        {"name": "상품 번호가 빈 글", "request_id": "P-04", "sku": "",
         "key": None},
    ]
    OUT.write_text(
        json.dumps({"fingerprint": signs, "order_key": keys},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"지문 {len(signs)}개, 키 {len(keys)}개를 적음")


if __name__ == "__main__":
    main()
