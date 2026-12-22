"""직접 쓴 검사에 토큰 내용 여덟 가지를 넣어 본다."""

from mulpure.servers.my_check import why_refused

URL, LEDGER = "http://accounts/mcp", "http://ledger/mcp"
NOW = 1_000
GOOD = {"aud": URL, "scope": "access:read access:grant", "exp": 1_300}

CASES = {
    "맞는 토큰": GOOD,
    "대상이 여럿": {**GOOD, "aud": [LEDGER, URL]},
    "장부 서버용": {**GOOD, "aud": LEDGER},
    "주소 앞부분만 같음": {**GOOD, "aud": f"{URL}-test"},
    "대상 없음": {"scope": GOOD["scope"], "exp": 1_300},
    "만료됨": {**GOOD, "exp": 1_000},
    "조회 범위만": {**GOOD, "scope": "access:read"},
    "비슷한 범위": {**GOOD, "scope": "access:grant-list"},
}

for name, claims in CASES.items():
    why = why_refused(claims, URL, "access:grant", NOW)
    print(f"{name}: {why or '통과'}")
