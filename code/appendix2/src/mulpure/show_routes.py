"""업무마다 고른 모델: uv run python -m mulpure.show_routes"""

from agentkit.llm import PRICES
from agentkit.routes import INSIDE, NoModel, Route, choose
from mulpure.model_routes import ROUTES

# 사내 모델이 이 업무를 통과했다고 칠 때. 아직 재지 않았음
EXAMPLE = Route(inside_only=True, passed=("qwen3.5:4b", "gpt-6-luna"))


def line(route: Route, alive: set[str]) -> str:
    try:
        return choose(route, alive)
    except NoModel as why:
        return f"[멈춤] {why}"


def main() -> None:
    everything = set(PRICES)
    print("모두 켜져 있을 때")
    for job, route in ROUTES.items():
        print(f"  {job}: {line(route, everything)}")
    print("고객 문의 답장을 사내 모델이 통과했다고 칠 때")
    print(f"  모두 켜짐: {line(EXAMPLE, everything)}")
    print(f"  사내 모델 꺼짐: {line(EXAMPLE, everything - INSIDE)}")


if __name__ == "__main__":
    main()
