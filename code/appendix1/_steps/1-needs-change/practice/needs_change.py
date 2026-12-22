"""직접 써 보기: 지금 바꿔야 하는 계정을 고른다."""


def needs_change(changed, texts, cut_day):
    """바꿔야 할 계정 이름을 가나다(abc)순 목록으로 돌려준다.

    changed: {계정 이름: 마지막으로 바꾼 날 "2026-12-18"}
    texts:   에이전트가 읽을 수 있던 파일의 내용 목록
    cut_day: 에이전트의 접근을 끊은 날
    """
    picked = []
    for name, day in changed.items():
        seen = any(name in text for text in texts)
        # 끊은 날 바꾼 것은 앞뒤를 모르므로 다시 바꾼다
        if seen and day <= cut_day:
            picked.append(name)
    return sorted(picked)
