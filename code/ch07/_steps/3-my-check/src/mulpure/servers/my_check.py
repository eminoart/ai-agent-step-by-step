"""직접 써 보기: 서명을 확인한 토큰의 내용을 검사한다."""


def why_refused(claims: dict, url: str, scope: str, now: int) -> str:
    """받으면 안 되는 까닭. 괜찮으면 빈 글."""
    if claims.get("exp", 0) <= now:
        return "만료된 토큰"
    aud = claims.get("aud")
    if aud != url:
        return f"이 서버의 토큰이 아님: {aud}"
    if scope not in claims.get("scope", "").split():
        return f"범위가 모자람: {scope}"
    return ""
