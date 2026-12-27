"""직접 써 보기: 배차를 스스로 바꿔도 되는지 판정한다."""

UNDO_MINUTES = 120  # 출발까지 이만큼은 남아야 되돌릴 수 있음


def why_ask(change: dict) -> list[str]:
    """사람에게 물어야 하는 까닭. 빈 목록이면 스스로 바꿔도 된다."""
    reasons = []
    if change["outside_riders"] > 0:
        reasons.append("외부 동승자가 이미 안내를 받음")
    if change["key_taken"]:
        reasons.append("차 열쇠를 이미 가져감")
    if change["minutes_left"] < UNDO_MINUTES:
        reasons.append("되돌릴 시간이 모자람")
    return reasons
