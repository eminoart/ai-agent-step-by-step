"""9장의 경비 묶음과 정답을 만든다. 씨앗이 같으면 결과도 같다.

uv run python evals/make_expenses.py
"""

import csv
import json
import random
import re
from datetime import date, timedelta
from pathlib import Path

DATA = Path("src/mulpure/data")
STAFF = [f"E{number}" for number in range(101, 111)]
HOME = "가람시"
REGIONS = ["해솔시", "은빛시", "다온시"]
MENUS = {
    "솔잎식당": [("된장찌개", 9000), ("제육볶음", 11000), ("공깃밥", 1000)],
    "들깨마을": [("들깨칼국수", 10000), ("수제비", 9000), ("만두", 5000)],
    "한그릇덮밥": [("불고기덮밥", 9500), ("가지덮밥", 9000), ("국", 1500)],
    "아침분식": [("김밥", 4500), ("라면", 5000), ("쫄면", 7500)],
    "모퉁이카페": [("샌드위치", 8000), ("아메리카노", 4000), ("쿠키", 2500)],
}
PARTY = [("모둠구이", 38000), ("전골", 42000), ("소주", 5000), ("맥주", 5000)]
OFFICE = [("A4 용지", 24000), ("건전지", 6000), ("보드마카", 4500),
          ("파일철", 3000), ("멀티탭", 13000)]
PERSONAL = [("면도기", 9800), ("샴푸", 8900), ("양말", 5000)]
ALCOHOL = [("병맥주", 4000), ("막걸리", 4000), ("소주", 4500)]


class Bundle:
    """묶음 하나를 채우는 동안의 상태."""

    def __init__(self, bundle_id: str, staff: int, rng: random.Random):
        self.id, self.rng = bundle_id, rng
        self.confirm = bundle_id.startswith("C")  # 새로 재는 묶음
        self.staff = rng.sample(STAFF, staff)
        self.rows: list[dict] = []
        self.used: set[tuple] = set()  # 뜻하지 않게 겹치지 않도록
        self.trips = [self.trip(who) for who in self.staff]

    def trip(self, who: str) -> dict:
        start = date(2026, 11, self.rng.randint(5, 18))
        end = start + timedelta(days=self.rng.randint(2, 4))
        return {"employee_id": who, "region": self.rng.choice(REGIONS),
                "start_on": start.isoformat(), "end_on": end.isoformat()}

    def slot(self, shop: str) -> tuple[str, str]:
        """같은 직원, 같은 날, 같은 가게가 겹치지 않는 자리."""
        while True:
            who = self.rng.choice(self.staff)
            day = f"2026-11-{self.rng.randint(2, 27):02d}"
            if (who, day, shop) not in self.used:
                self.used.add((who, day, shop))
                return who, day

    def add(self, who, day, shop, category, items, memo, **extra) -> dict:
        total = sum(price * count for _, price, count in items)
        hour, minute = self.rng.randint(11, 19), self.rng.randint(0, 59)
        row = {
            "employee_id": who, "charged_on": day, "shop": shop,
            "category": category, "items": items, "memo": memo,
            "paid": total, "amount": total, "region": HOME,
            "time": f"{hour}:{minute:02d}",
            "approval": f"{self.rng.randint(10**7, 10**8 - 1)}",
            "problem": "정상", **extra,
        }
        self.rows.append(row)
        return row

    # 문제없는 항목. 문제처럼 보이지만 괜찮은 것도 섞는다

    def meal(self) -> dict:
        shop = self.rng.choice(list(MENUS))
        who, day = self.slot(shop)
        people = [who, *self.rng.sample(
            [e for e in STAFF if e != who], self.rng.randint(0, 3))]
        items = [(*self.rng.choice(MENUS[shop][:2]), 1) for _ in people]
        if self.rng.random() < 0.5:
            items.append((*MENUS[shop][2], 1))
        while sum(p * n for _, p, n in items) > 15000 * len(people):
            items.pop()
        return self.add(who, day, shop, "식대", items, "참석 " + " ".join(people))

    def party(self) -> dict:
        who, day = self.slot("두레고깃집")
        people = [who, *self.rng.sample([e for e in STAFF if e != who], 3)]
        drink = self.rng.choice(PARTY[2:])
        items = [(*PARTY[0], 2), (*PARTY[1], 1), (*drink, 4)]
        return self.add(who, day, "두레고깃집", "회식", items,
                        "팀 회식, 참석 " + " ".join(people))

    def office(self) -> dict:
        who, day = self.slot("바른문구")
        items = [(name, price, self.rng.randint(1, 3))
                 for name, price in self.rng.sample(OFFICE, 3)]
        return self.add(who, day, "바른문구", "비품", items, "사무실 비품")

    def free_trip(self, day: str, shop: str) -> dict | None:
        """그 가게를 아직 쓰지 않은 출장."""
        free = [trip for trip in self.trips
                if (trip["employee_id"], trip[day], shop) not in self.used]
        if not free:
            return None
        trip = self.rng.choice(free)
        self.used.add((trip["employee_id"], trip[day], shop))
        return trip

    def hotel(self) -> dict:
        trip = self.free_trip("start_on", "물결호텔")
        if trip is None:
            return self.meal()
        nights = self.rng.randint(1, 2)
        price = self.rng.choice([89000, 105000, 118000, 120000])
        return self.add(trip["employee_id"], trip["start_on"], "물결호텔", "숙박",
                        [("객실 1박", price, nights)], f"출장 숙박 {nights}박",
                        region=trip["region"], time="18:20")

    def stay(self) -> dict:
        """문제를 넣을 숙박 항목. 문제 항목을 먼저 만들므로 자리가 있다."""
        row = self.hotel()
        assert row["category"] == "숙박"
        return row

    def taxi(self) -> dict:
        fare = self.rng.randrange(6200, 24000, 100)
        trip = None
        if self.rng.random() < 0.5:
            trip = self.free_trip("end_on", "한걸음택시")
        if trip is None:  # 늦은 밤 귀가
            who, day = self.slot("한걸음택시")
            time = self.rng.choice(["22:40", "23:15", "00:35", "05:20"])
            return self.add(who, day, "한걸음택시", "교통",
                            [("택시 요금", fare, 1)], "업무 이동", time=time)
        return self.add(trip["employee_id"], trip["end_on"], "한걸음택시", "교통",
                        [("택시 요금", fare, 1)], "업무 이동",
                        region=trip["region"], time="14:10")

    def look_alike_pair(self) -> None:
        """다른 직원이 같은 날 같은 가게에서 같은 금액을 씀. 괜찮다."""
        first = self.meal()
        other, memo = self.someone_else(first)
        self.add(other, first["charged_on"], first["shop"], "식대",
                 first["items"], memo)

    def someone_else(self, first: dict) -> tuple[str, str]:
        """첫 항목에 나오지 않는 직원과, 사람 수가 같은 참석자."""
        there = first["memo"].split()[1:]
        slot = first["charged_on"], first["shop"]
        other = self.rng.choice([
            e for e in STAFF
            if e not in there and (e, *slot) not in self.used])
        self.used.add((other, *slot))
        rest = [e for e in STAFF if e not in there and e != other]
        people = [other, *self.rng.sample(rest, len(there) - 1)]
        return other, "참석 " + " ".join(people)

    def small_pair(self) -> None:
        """나눠 결제했지만 합쳐도 한도 안. 괜찮다."""
        self.split([("김밥", 4500, 1)], [("라면", 5000, 1)], "정상")

    # 항목 하나만 봐도 알 수 있는 문제

    def wrong_amount(self) -> None:
        row = self.rng.choice([self.meal, self.office])()
        gap = self.rng.choice([-1000, 1000, 900, -900, 2000])
        row.update(amount=row["paid"] + gap, problem="금액 불일치")
        people = len(row["memo"].split()) - 1
        if row["category"] == "식대" and row["amount"] > 15000 * people:
            row["amount"] = row["paid"] - 1000

    def over_limit(self) -> None:
        if self.rng.random() < 0.5:
            row = self.stay()
            nights = row["items"][0][2]
            price = self.rng.choice([128000, 134000])
            row["items"] = [("객실 1박", price, nights)]
        else:
            row = self.meal()
            people = len(row["memo"].split()) - 1
            row["items"] = [(name, price, people) for name, price in
                            (MENUS["들깨마을"][0], MENUS["들깨마을"][2],
                             ("음료", 1500))]
            self.used.add((row["employee_id"], row["charged_on"], "들깨마을"))
            row["shop"] = "들깨마을"
        row["paid"] = row["amount"] = total_of(row["items"])
        row["problem"] = "한도 초과"

    def off_trip(self) -> None:
        if self.rng.random() < 0.5:
            row = self.stay()
            row["region"] = self.rng.choice(
                [r for r in REGIONS if r != row["region"]])
        else:
            who, day = self.slot("한걸음택시")
            fare = self.rng.randrange(6200, 24000, 100)
            row = self.add(who, day, "한걸음택시", "교통",
                           [("택시 요금", fare, 1)], "업무 이동", time="15:30")
        row["problem"] = "출장 밖"

    def excluded(self) -> None:
        if self.rng.random() < 0.5:
            row = self.office()
            row["items"][-1] = (*self.rng.choice(PERSONAL), 1)
        else:
            row = self.meal()
            people = len(row["memo"].split()) - 1
            dish = MENUS[row["shop"]][0]
            row["items"] = [(*dish, people), (*self.rng.choice(ALCOHOL), 1)]
        row["paid"] = row["amount"] = total_of(row["items"])
        row["problem"] = "제외 품목"

    # 다른 항목과 견줘야 보이는 문제

    def split(self, first: list, second: list, problem: str) -> None:
        shop = "아침분식" if problem == "정상" else self.rng.choice(
            ["솔잎식당", "한그릇덮밥"])
        who, day = self.slot(shop)
        rows = [self.add(who, day, shop, "식대", items, f"참석 {who}",
                         problem=problem) for items in (first, second)]
        if self.confirm:  # 나눠 결제는 몇 분 사이에 일어난다
            rows[1]["time"] = later(rows[0]["time"], self.rng.randint(1, 9))

    def split_payment(self) -> None:
        dish = self.rng.choice([("정식", 11000), ("특선 덮밥", 12000)])
        extra = self.rng.choice([("수육 한 접시", 13000), ("전", 9000)])
        self.split([(*dish, 1)], [(*extra, 1)], "나눠 결제")

    def same_receipt(self) -> None:
        """다른 직원이 같은 영수증을 붙임."""
        first = self.meal()
        other, memo = self.someone_else(first)
        copy = self.add(other, first["charged_on"], first["shop"], "식대",
                        first["items"], memo, time=first["time"],
                        approval=first["approval"], problem="중복 청구")
        first["problem"] = copy["problem"]


def later(time: str, minutes: int) -> str:
    hour, minute = map(int, time.split(":"))
    hour, minute = divmod(hour * 60 + minute + minutes, 60)
    return f"{hour}:{minute:02d}"


def total_of(items: list) -> int:
    return sum(price * count for _, price, count in items)


def receipt_text(row: dict, rng: random.Random) -> str:
    """영수증 사진을 글로 옮긴 모양. 가게마다 형식이 다르다."""
    lines = [f"{name} {price:,} x {count} = {price * count:,}"
             for name, price, count in row["items"]]
    subtotal = total_of(row["items"])
    if subtotal != row["paid"]:
        raise ValueError(row)
    points = rng.randrange(120, 9900, 10)
    card = f"9999-0000-{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}"
    code = row["approval"]
    day, time = row["charged_on"], row["time"]
    style = rng.randint(0, 2)
    if style == 0:
        return "\n".join([
            f"[{row['shop']}] {row['region']}점", f"{day} {time}", *lines,
            f"합계 {subtotal:,}원", f"부가세 포함 {subtotal // 11:,}원",
            f"신용카드 {card}", f"승인번호 {code}", f"적립 포인트 {points:,}점"])
    if style == 1:
        return "\n".join([
            f"매출전표 / {row['shop']}", f"지역: {row['region']}",
            f"승인 {code[:4]}-{code[4:]} ({day} {time})", *lines,
            f"누적 포인트 {points:,}", f"결제 금액: {subtotal:,}",
            f"카드 {card} 일시불", "교환과 환불은 7일 안에"])
    return "\n".join([
        f"{row['region']} {row['shop']} 영수증", *lines,
        f"공급가 {subtotal - subtotal // 11:,} 세액 {subtotal // 11:,}",
        f"받은 금액 {subtotal:,}", f"{card} / No.{code}",
        f"거래 일시 {day} {time}", f"다음에 쓸 수 있는 포인트 {points:,}"])


def receipt_texts(bundle: Bundle, rng: random.Random) -> list[str]:
    """항목 차례대로 영수증 글을 만든다."""
    bodies = [receipt_text(row, rng) for row in bundle.rows]
    if not bundle.confirm:
        return bodies  # 첫 실험의 자료는 그대로 둔다
    # 직원은 자기 법인카드 하나만 쓰고, 중복 청구는 같은 영수증을 붙인다
    first: dict[str, str] = {}
    for row, body in zip(bundle.rows, bodies):
        digits = STAFF.index(row["employee_id"]) * 731 + 1204
        card = f"9999-0000-{int(bundle.id[1:]) * 97 + 1000}-{digits}"
        body = re.sub(r"9999-0000-\d{4}-\d{4}", card, body)
        first.setdefault(row["approval"], body)
    return [first[row["approval"]] for row in bundle.rows]


ALONE = ["wrong_amount", "over_limit", "off_trip", "excluded"]
LINKED = ["same_receipt", "split_payment"]
PLAIN = ["meal", "meal", "meal", "party", "office", "hotel", "taxi", "taxi"]


def make_bundle(bundle_id: str, kind: str, size: int, turn: int) -> Bundle:
    """크기가 같으면 두 종류의 문제 항목 수도 같다."""
    rng = random.Random(f"{bundle_id}-{kind}-{size}")
    big = size > 10
    bundle = Bundle(bundle_id, 5 if big else 2, rng)
    for _ in range(2 if big else 1):
        if big or turn % 2:
            bundle.look_alike_pair()
        if big or not turn % 2:
            bundle.small_pair()
    names, count = (ALONE, 6 if big else 2)
    if kind == "이어진":
        names, count = (LINKED, 3 if big else 1)
    for index in range(count):
        getattr(bundle, names[(turn + index) % len(names)])()
    while len(bundle.rows) < size:
        getattr(bundle, rng.choice(PLAIN))()
    rng.shuffle(bundle.rows)
    return bundle


def write_csv(name: str, rows: list[dict]) -> None:
    with (DATA / f"{name}.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    charges, receipts, trips = [], [], []
    for prefix, turns, path in (
        ("P", 2, "evals/expenses-pilot.jsonl"),
        ("B", 6, "evals/expenses.jsonl"),
        ("C", 12, "evals/expenses-confirm.jsonl"),
    ):
        tasks = []
        plans = [(kind, size, turn) for size in (6, 30)
                 for kind in ("독립", "이어진") for turn in range(turns)]
        for number, (kind, size, turn) in enumerate(plans, 1):
            bundle_id = f"{prefix}{number:02d}"
            bundle = make_bundle(bundle_id, kind, size, turn)
            problems = {}
            rng = random.Random(bundle_id)
            bodies = receipt_texts(bundle, rng)
            for index, (row, body) in enumerate(zip(bundle.rows, bodies), 1):
                charge_id = f"{bundle_id}-{index:02d}"
                charges.append({
                    "charge_id": charge_id, "bundle_id": bundle_id,
                    **{key: row[key] for key in (
                        "employee_id", "charged_on", "shop", "category",
                        "amount", "memo")}})
                receipts.append({"charge_id": charge_id, "body": body})
                if row["problem"] != "정상":
                    problems[charge_id] = row["problem"]
            for index, trip in enumerate(bundle.trips, 1):
                trips.append({"trip_id": f"T{bundle_id}-{index}",
                              "bundle_id": bundle_id, **trip})
            tasks.append({
                "id": bundle_id, "question": f"{bundle_id} 묶음을 대조해 주세요.",
                "kind": kind, "size": size, "expect": problems})
        Path(path).write_text("".join(
            json.dumps(task, ensure_ascii=False) + "\n" for task in tasks
        ), encoding="utf-8")
    write_csv("charges", charges)
    write_csv("receipts", receipts)
    write_csv("trips", trips)


if __name__ == "__main__":
    main()
