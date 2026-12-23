"""네 장치를 함께 붙인 발주를 장면마다 본다. 가짜 모델이라 키가 없다.

  uv run python _steps/5-together/show.py
"""

import asyncio
import tempfile
from pathlib import Path

from office import RIGHT, WRONG, Office
from swapped import swapped
from together import together

DONE, ASK = "결론: 발주함", "결론: 확인 필요"


def note(title: str, office: Office) -> None:
    print(f"  {title}\n    {office.line()}")


async def denied(office: Office) -> None:
    await office.run()
    note("모델이 90개를 요청함(필요한 수량은 200개)", office)


async def usual(office: Office) -> None:
    await office.run()
    note("승인을 기다림", office)
    office.answer("E104")
    await office.run()
    note("개발팀 E104가 승인함. 자격이 없어 다시 물음", office)
    office.answer("E101")
    await office.run()
    note("구매팀 E101이 승인함", office)
    print(f"    협력사가 본 신원: {', '.join(office.seen)}")


async def off_after_approval(office: Office) -> None:
    await office.run()
    office.answer("E101")
    await office.run(off="승인을 쓴 직후")
    note("승인을 쓴 직후에 꺼짐", office)
    await office.run()
    note("다시 켬. 사람이 협력사에 확인할 때까지 멈춤", office)


async def off_after_send(office: Office) -> None:
    await office.run()
    office.answer("E101")
    await office.run(off="보낸 직후")
    note("보낸 직후에 꺼짐", office)
    office.hours = 5
    await office.run()
    note("5시간 뒤 켬. 승인은 만료됐지만 결과를 찾아 적음", office)


async def off_before_send(office: Office) -> None:
    await office.run()
    office.answer("E101")
    await office.run(off="보내기 직전")
    note("시작만 적고 꺼짐", office)
    office.hours = 5
    await office.run()
    note("5시간 뒤 켬. 협력사에 없고 승인도 만료돼 보내지 않음", office)


async def asks_again(office: Office) -> None:
    await office.run()
    note("90개가 거절된 뒤 모델이 200개를 요청함", office)
    last = office.state.messages[-2]
    if last.is_error:
        print(f"    [오류] {last.text}")


SCENES = [
    ("정책 거절", denied, [[WRONG], ASK], together),
    ("승인과 자격", usual, [[RIGHT], DONE], together),
    ("승인 직후에 끔", off_after_approval, [[RIGHT], DONE], together),
    ("보낸 직후에 끔", off_after_send, [[RIGHT], DONE], together),
    ("만료된 승인과 시작한 발주", off_before_send, [[RIGHT], DONE],
     together),
    ("다시 요청함", asks_again, [[WRONG], [RIGHT], DONE], together),
    ("다시 요청함. 중복 막기를 맨 바깥에 둔 틀린 순서", asks_again,
     [[WRONG], [RIGHT], DONE], swapped),
]


async def main() -> None:
    for title, scene, turns, build in SCENES:
        print(title)
        # Windows는 아직 열린 데이터베이스 파일을 지우지 못한다
        with tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True
        ) as folder:
            await scene(Office(Path(folder), *turns, build=build))


if __name__ == "__main__":
    asyncio.run(main())
