"""승인 명령: uv run python -m agentkit.approve [번호 --yes | --no 까닭]

--void는 쓴 승인으로 실행되지 않은 것을 확인했을 때만 쓴다.
"""

import argparse
import json
import unicodedata

from agentkit.approval import ApprovalDesk, Ticket, one_line
from agentkit.store import open_agent_db

LONG = 300  # 화면에서 한 줄을 여기까지만 보여 줌

VOID_WARNING = """
[주의] 무효로 하면 같은 일을 다시 승인받아 실행할 수 있다.
이 명령은 받는 쪽 기록을 보지 않는다. 우리 기록에 없어도 처리됐을 수 있다.
받는 쪽(결제사, 협력사 등)에서 처리되지 않았고
처리 중도 아님을 확인한 뒤에만 쓴다."""


def visible(text: str, full: bool = False) -> str:
    """화면을 속이는 글자는 표기로 바꾸고, 긴 줄은 잘렸다고 적는다."""
    lines = []
    for line in text.split("\n"):
        if len(line) > LONG and not full:
            line = f"{line[:LONG]} [잘림: 이 줄은 모두 {len(line):,}자]"
        lines.append("".join(
            # C는 제어 문자와 글 방향 바꾸기, Zl·Zp는 줄을 나누는 글자
            char.encode("unicode_escape").decode()
            if unicodedata.category(char)[0] == "C"
            or unicodedata.category(char) in ("Zl", "Zp") else char
            for char in line
        ))
    return "\n".join(lines)


def screen(desk: ApprovalDesk, ticket: Ticket, full: bool = False) -> str:
    """승인하는 사람이 보는 화면. 여는 것만으로 바뀌는 것은 없다."""
    left = int((ticket.expires_at - desk.now()).total_seconds() // 60)
    if left < 0:
        return f"승인 요청 {ticket.id}번: 기한이 지남"
    # 이름과 값에 줄바꿈을 섞어 화면을 꾸며 낼 수 없게 함
    args = "\n".join(
        f"  {one_line(name)}: {json.dumps(value, ensure_ascii=False)}"
        for name, value in ticket.args.items()
    )
    return visible(
        f"승인 요청 {ticket.id}번 ({ticket.run_id})\n"
        f"도구: {ticket.tool}\n{args}\n"
        f"정책 검사({ticket.policy_version}판)\n  {ticket.reason}\n"
        f"남은 시간: {left // 60}시간 {left % 60}분", full,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("ticket", type=int, nargs="?")
    parser.add_argument("--by", help="승인하는 사람의 사번")
    answer = parser.add_mutually_exclusive_group()
    answer.add_argument("--yes", action="store_true")
    answer.add_argument("--no", metavar="까닭")
    answer.add_argument(
        "--void", metavar="까닭", help="쓴 승인을 무효로 하고 다시 묻게 함"
    )
    parser.add_argument(
        "--checked", action="store_true",
        help="--void와 함께. 받는 쪽(결제사, 협력사 등)을 확인했음",
    )
    parser.add_argument(
        "--full", action="store_true", help="긴 글을 자르지 않고 보여 줌"
    )
    parser.add_argument("--db", default="agent.db")
    args = parser.parse_args()
    desk = ApprovalDesk(open_agent_db(args.db))

    wanted = "waiting" if args.void is None else "used"
    waiting = desk.tickets("status = ?", wanted)
    if args.ticket is not None:
        waiting = [item for item in waiting if item.id == args.ticket]
    if not waiting:
        raise SystemExit("기다리는 요청이 없음")
    print("\n\n".join(screen(desk, item, args.full) for item in waiting))
    if not args.yes and args.no is None and args.void is None:
        return
    if args.ticket is None or not args.by:
        parser.error("답하려면 번호와 --by가 필요함")
    if args.void is not None:
        print(VOID_WARNING)
        if not args.checked:
            raise SystemExit("확인했으면 --checked를 붙여 다시 실행")
        desk.void(waiting[0], f"{args.by}: {args.void}")
        return print("\n무효로 함. 이어 하면 승인을 다시 요청함")
    done = desk.decide(args.ticket, args.yes, args.by, args.no or "")
    word = "승인" if args.yes else "거절"
    print(f"\n{word} 기록함" if done else "\n이미 답했거나 기한이 지남")


if __name__ == "__main__":
    main()
