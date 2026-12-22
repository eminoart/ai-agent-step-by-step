"""물푸레살림의 업무마다 쓸 모델. 재지 않은 모델은 적지 않는다."""

from agentkit.routes import Route

ROUTES = {
    # 상품과 재고뿐이라 밖으로 보내도 되는 업무
    "재고 문의": Route(
        inside_only=False, passed=("gemini-3.5-flash-lite",)
    ),
    # 직원의 이름, 입사일, 태어난 해가 나감. 보내도 된다고 정했다고 침
    # 부록 2의 실험에서 다른 모델은 기준을 넘지 못함
    "규정 문의": Route(
        inside_only=False, passed=("gemini-3.5-flash-lite",)
    ),
    # 고객의 문의 이력. 밖으로 보내지 않기로 했다고 침
    "고객 문의 답장": Route(inside_only=True, passed=()),
}
