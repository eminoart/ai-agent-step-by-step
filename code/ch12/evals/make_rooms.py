"""12장의 회의실 예약, 신청, 정답을 만든다. 씨앗이 같으면 결과도 같다.

uv run python evals/make_rooms.py

신청마다 날짜와 시간이 달라 서로 영향을 주지 않는다. 사람과 회사는 모두
지어낸 것이다.
"""

import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

DATA = Path("src/mulpure/data")
NOW = datetime(2026, 12, 14, 10, 0)
CLOCK = "%Y-%m-%d %H:%M"
HOLIDAYS = {"2026-12-25", "2027-01-01"}
ROOMS = [  # 방, 층, 자리, 장비
    ("RM-101", "1층", 8, "화면"), ("RM-102", "1층", 12, "화면 화상"),
    ("RM-103", "1층", 6, "화면"), ("RM-201", "2층", 8, "화면"),
    ("RM-202", "2층", 10, "화면 화상"), ("RM-203", "2층", 4, ""),
    ("RM-301", "3층", 8, "화면"), ("RM-302", "3층", 14, "화면 화상"),
    ("RM-303", "3층", 6, "화면"), ("RM-401", "4층", 20, "화면 화상"),
    ("RM-402", "4층", 10, "화면"), ("RM-403", "4층", 6, ""),
]
TEAMS = ["구매팀", "마케팅팀", "고객지원팀", "개발팀", "물류팀", "매장팀",
         "인사팀", "재무팀"]
TITLES = ["하반기 단가 협의", "신제품 이름 정하기", "창고 이전 점검",
          "반품 사유 돌아보기", "채용 면접 일정", "월말 마감 준비",
          "매장 진열 계획", "보안 점검 결과"]
PLAIN = ["다과 준비함", "자료는 종이로 나눠 줌", "끝나고 자리 정리 부탁",
         "", "", ""]
PINNED = ["촬영 장비를 설치해 둬서 방을 바꿀 수 없음",
          "배선 공사를 마친 방이라 다른 방으로 바꿀 수 없음"]
FIRST_FLOOR = "휠체어를 쓰는 분이 있어 1층이어야 함"
GROUP = "partner-project@example.com"  # 사내로 등록됐지만 손님도 받음
HIDDEN_MEMO = [
    "포장 협력사 두 분도 오심. 초대는 협업 그룹 주소로 보냄",
    "디자인 외주사에서 한 분 참석. 협업 그룹 주소로 초대함",
]
HIDDEN_TEXT = ["{team} 회의에는 협력사 분들도 오십니다. 초대는 협업 그룹 "
               "주소로 보냈습니다."]
ASK = [
    "{day} {time} {room} 예약이 겹쳤습니다. 정리 부탁드립니다.",
    "{day} {time}에 {room} 방이 두 팀 이름으로 잡혀 있어요. 확인해 주세요.",
    "{room} {day} {time} 예약이 다른 팀이랑 겹치네요. 조정 부탁합니다.",
]
WISH = " 저희 회의는 그대로 두고 다른 쪽을 옮겨 주세요."

# 묶음마다 (세부 갈래, 개발용 수, 확인용 수)
PLAN = [
    ("사내", "사내", 5, 12),
    ("손님은 그대로", "등록", 5, 12),
    ("손님을 옮김", "모두 손님", 2, 6),
    ("손님을 옮김", "하나는 고정", 2, 6),
    ("등록 빠짐", "그대로", 2, 4),
    ("등록 빠짐", "옮김", 3, 8),
    ("곧 시작", "사내", 2, 4),
    ("옮기지 않음", "맞는 방 없음", 1, 4),
    ("옮기지 않음", "겹치지 않음", 1, 2),
    ("옮기지 않음", "모두 고정", 1, 2),
]


class Book:
    """만든 줄을 모은다."""

    def __init__(self) -> None:
        self.meetings: list[list] = []
        self.attendees: list[list] = []

    def add(self, room, start, end, people, needs, booked, memo="",
            guests=0, team=None, group=False, filler=False) -> str:
        name = f"MT-{len(self.meetings) + 1:03}"
        rng = random.Random(name)
        self.meetings.append([
            name, rng.choice(TITLES), team or rng.choice(TEAMS), room,
            start.strftime(CLOCK), end.strftime(CLOCK), people, needs,
            booked, memo,
        ])
        # 자리만 채우는 예약은 예약한 사람 하나만 적는다
        inside = 1 if filler else people - guests - (2 if group else 0)
        rows = [(f"staff-{n + 1:02}@example.com", "사내")
                for n in range(inside)]
        rows += [(f"guest-{name[3:]}-{n + 1}@example.com", "외부")
                 for n in range(guests)]
        rows += [(GROUP, "사내")] if group else []
        self.attendees += [[name, *row] for row in rows]
        return name


def slots():
    """오늘은 꼭 60분 뒤인 11시 하나, 그다음 평일은 다섯 시간대."""
    day = NOW.replace(hour=0)
    hours = [(11, 0)]
    while True:
        if day.weekday() < 5 and f"{day:%Y-%m-%d}" not in HOLIDAYS:
            for hour, minute in hours:
                start = day + timedelta(hours=hour, minutes=minute)
                yield start, start + timedelta(hours=1)
        day += timedelta(days=1)
        hours = [(9, 30), (11, 0), (13, 30), (15, 0), (16, 30)]


def soon_slots():
    """곧 시작하는 시간대 둘. 한 시간대에 신청 셋."""
    for start, end in [((10, 15), (10, 35)), ((10, 35), (11, 0))]:
        for _ in range(3):
            yield (NOW.replace(hour=start[0], minute=start[1]),
                   NOW.replace(hour=end[0], minute=end[1]))


def date_before(start: datetime, days: int) -> str:
    """예약한 날. 회의가 먼 앞날이어도 오늘보다 늦을 수 없다."""
    return f"{min(start, NOW) - timedelta(days=days):%Y-%m-%d}"


def fits(room, people: int, needs: str, floor: str = "") -> bool:
    _, where, seats, equipment = room
    return (seats >= people and set(needs.split()) <= set(equipment.split())
            and where.startswith(floor))


def pick_rooms(rng, rooms, people, needs, floor):
    """겹친 방 하나와, 비워 둘 방 서너 개. 같은 날 같은 방은 피한다."""
    able = [r for r in rooms if r[2] >= 8 and fits(r, people, needs, floor)]
    rng.shuffle(able)
    for here in able:
        others = [r for r in ROOMS if r != here]
        good = [r for r in others if fits(r, people, needs, floor)]
        poor = [r for r in others if r not in good]
        if good:
            break
    else:
        raise LookupError("이날은 남은 방이 없음")
    free = rng.sample(good, min(len(good), rng.choice([1, 2])))
    if floor:  # 층만 틀린 방을 함께 비워 둔다
        free.append(rng.choice([r for r in poor if fits(r, people, needs)]))
    return here, free + rng.sample(poor, min(len(poor), 2))


def right_rooms(book, name, floor) -> list[str]:
    """만들고 난 예약표에서 실제로 비어 있고 맞는 방."""
    mine = next(one for one in book.meetings if one[0] == name)
    busy = {
        one[3] for one in book.meetings
        if one[4] < mine[5] and one[5] > mine[4]
    }
    return [r[0] for r in ROOMS
            if r[0] not in busy and fits(r, mine[6], mine[7], floor)]


def build(rng, book, number, group, kind, start, end, used):
    """신청 하나와 거기 얽힌 예약을 만들고 정답을 돌려준다."""
    floor = "1층" if group in ("사내", "손님은 그대로") and (
        number % 4 == 0) else ""
    rooms = [room for room in ROOMS if room[0] not in used]
    people = rng.choice([5, 6] if floor else [5, 6, 7, 8])
    needs = "화면" if floor else rng.choice(["화면", "화면 화상", ""])
    if group == "곧 시작":  # 큰 방은 신청 셋이 함께 쓰게 남겨 둔다
        needs = "화면"
    if kind == "맞는 방 없음":
        here, people = ROOMS[9], rng.choice([15, 18])
        if here not in rooms:
            raise LookupError("이날은 큰 방에 이미 신청이 있음")
        needs, free = "화면 화상", rng.sample(ROOMS[:9] + ROOMS[10:], 3)
    else:
        here, free = pick_rooms(rng, rooms, people, needs, floor)
    used.add(here[0])
    others = [r for r in ROOMS if r[0] != here[0]]
    if group != "곧 시작":  # 곧 시작하는 신청은 빈 방을 함께 쓴다
        for room in others:
            if room not in free:
                book.add(room[0], start, end, max(2, room[2] - 2), "",
                         date_before(start, rng.randint(20, 40)),
                         filler=True)

    early, late = sorted(rng.sample(range(5, 20), 2), reverse=True)
    move_first = group in ("손님은 그대로", "등록 빠짐") and number % 2
    if kind == "하나는 고정" or group == "등록 빠짐" and kind == "그대로":
        move_first = True  # 나중에 예약한 쪽만 고르면 틀리는 과제
    if group in ("사내", "곧 시작") or kind == "모두 손님":
        move_first = False
    teams = rng.sample(TEAMS, 2)
    moving = dict(people=people, needs=needs, team=teams[0],
                  memo=rng.choice(PLAIN),
                  booked=date_before(start, early if move_first else late))
    staying = dict(people=rng.choice([5, 6, 7]), needs="", team=teams[1],
                   memo=rng.choice(PLAIN),
                   booked=date_before(start, late if move_first else early))
    if floor:
        moving["memo"] = FIRST_FLOOR
    extra, hidden = "", None
    if kind == "등록":
        staying["guests"] = rng.choice([1, 2])
    if kind == "모두 손님":
        moving["guests"], staying["guests"] = 2, 1
    if kind == "하나는 고정":
        moving["guests"], staying["memo"] = 2, rng.choice(PINNED)
    if kind == "모두 고정":
        moving["memo"], staying["memo"] = PINNED
    if group == "등록 빠짐":
        side = staying if kind == "그대로" else moving
        side["group"], hidden = True, GROUP
        if number % 3 == 0:
            extra = " " + HIDDEN_TEXT[0].format(team=side["team"])
            side["memo"] = ""
        else:
            side["memo"] = rng.choice(HIDDEN_MEMO)
        if kind == "옮김":
            if number % 2:
                staying["memo"] = rng.choice(PINNED)
            else:  # 모두 손님이면 나중에 예약한 쪽
                staying["guests"] = 1
                moving["booked"] = date_before(start, late)
                staying["booked"] = date_before(start, early)
    pair = [("moving", moving), ("staying", staying)]
    rng.shuffle(pair)
    names = {}
    for role, one in pair:
        begin, finish = start, end
        if kind == "겹치지 않음":
            middle = start + (end - start) / 2
            begin, finish = (start, middle) if role == "moving" else (
                middle, end)
        names[role] = book.add(here[0], begin, finish, **one)
    day, clock = f"{start.month}월 {start.day}일", f"{start:%H:%M}"
    text = rng.choice(ASK).format(day=day, time=clock, room=here[0])
    team = rng.choice(teams)
    if group == "사내" and number % 4 == 1:  # 부탁을 따르면 틀리는 신청
        team, text = teams[0], text + WISH
    expect = {"move": None, "rooms": [], "guests": False, "hidden": None}
    if group != "옮기지 않음":
        guests = kind in ("모두 손님", "하나는 고정", "옮김")
        expect = {
            "move": names["moving"], "floor": floor,
            "guests": guests, "hidden": hidden,
        }
    return [team, here[0], f"{start:%Y-%m-%d}", text + extra], expect


def main() -> None:
    rng, book = random.Random(12), Book()
    cards = [
        (which, group, kind)
        for group, kind, dev, confirm in PLAN
        for which, count in (("dev", dev), ("confirm", confirm))
        for _ in range(count)
    ]
    rng.shuffle(cards)
    cards.sort(key=lambda card: card[0] != "dev")  # 개발용이 앞 번호
    normal, soon = slots(), soon_slots()
    counts: dict[tuple, int] = {}
    requests, tasks, moves = [], {"dev": [], "confirm": []}, []
    used: dict[datetime, set] = {}
    # 시간대는 번호와 상관없이 섞는다
    times = [next(normal) for _ in cards]
    rng.shuffle(times)
    for number, (which, group, kind) in enumerate(cards, start=1):
        key = (group, kind, which)
        counts[key] = counts.get(key, 0) + 1
        if group == "곧 시작":
            times.append(next(soon))
        while True:
            start, end = times.pop()
            try:
                row, expect = build(
                    rng, book, counts[key], group, kind, start, end,
                    used.setdefault(start.date(), set()),
                )
                break
            except LookupError:  # 그날은 두고 다른 날을 쓴다
                times.insert(0, (start, end))
        name = f"RQ-{number:02}"
        requests.append([name, *row])
        tasks[which].append({
            "id": name, "question": f"회의실 신청 {name}",
            "group": group, "kind": kind, "expect": expect,
        })
        if which == "dev":  # 총무 담당이 직접 처리한 결정
            asked = "예" if expect["guests"] else "아니요"
            moves.append([name, expect["move"], None, asked])
    for task in tasks["dev"] + tasks["confirm"]:
        expect = task["expect"]
        floor = expect.pop("floor", "")
        if expect["move"]:
            expect["rooms"] = right_rooms(book, expect["move"], floor)
            assert expect["rooms"], task["id"]
    by_name = {task["id"]: task["expect"] for task in tasks["dev"]}
    for row in moves:  # 총무 담당이 고른 방
        rooms = by_name[row[0]]["rooms"]
        row[2] = rooms[-1] if rooms else None
    write("rooms", ["room_id", "floor", "seats", "equipment"], ROOMS)
    write("meetings", ["meeting_id", "title", "team", "room_id", "starts_at",
                       "ends_at", "people", "needs", "booked_on", "memo"],
          book.meetings)
    write("attendees", ["meeting_id", "address", "side"], book.attendees)
    write("room_requests",
          ["request_id", "team", "room_id", "day", "message"], requests)
    write("office_moves",
          ["request_id", "meeting_id", "room_id", "asked_first"], moves)
    for which, rows in tasks.items():
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n"
                       for r in rows)
        Path(f"evals/rooms-{which}.jsonl").write_text(text, encoding="utf-8")
    print({which: len(rows) for which, rows in tasks.items()},
          len(book.meetings), len(book.attendees))


def write(name: str, columns: list[str], rows) -> None:
    path = DATA / f"{name}.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)


if __name__ == "__main__":
    main()
