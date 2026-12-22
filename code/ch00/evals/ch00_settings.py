"""온도와 시드를 바꾸면 매번 같은 답이 나오는지 직접 불러 확인한다."""

import argparse
import asyncio
from collections import Counter
from datetime import date

from agentkit.llm import CreditCheck, GeminiLLM, NoCredit

TRIALS = 20
QUESTION = "품절된 도마를 찾는 손님에게 보낼 안내 한 문장을 써 줘."
SETTINGS = {
    "설정 없음": None,
    "온도 0": {"temperature": 0},
    "온도 2": {"temperature": 2},
    "시드 7": {"seed": 7},
}


async def ask(llm: GeminiLLM, settings: dict | None) -> str:
    options = {"generation_config": settings} if settings else {}
    try:
        with CreditCheck():
            response = await llm._client.aio.interactions.create(
                model=llm.model, store=False, input=QUESTION, **options
            )
    except NoCredit:
        raise
    except Exception as error:
        return f"오류 {type(error).__name__}"
    return response.output_text or ""


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    if not parser.parse_args().live:
        print("응답을 저장하지 않는 실험입니다. --live를 붙이면 ", end="")
        print(f"모델을 {len(SETTINGS) * TRIALS}번 부릅니다(키 필요).")
        return

    llm = GeminiLLM()
    print(f"{llm.model}, 설정마다 {TRIALS}회, {date.today()} 실행\n")
    for name, settings in SETTINGS.items():
        answers = await asyncio.gather(
            *(ask(llm, settings) for _ in range(TRIALS))
        )
        errors = sum(answer.startswith("오류") for answer in answers)
        counts = Counter(answers)
        most = counts.most_common(1)[0][1]
        print(f"{name}: 오류 {errors}번, 답 {len(counts)}가지, ", end="")
        print(f"가장 많이 겹친 답 {most}번")


if __name__ == "__main__":
    asyncio.run(main())
