"""모든 업무의 도구가 위임 기준표와 맞는지 한 번에 본다.

  uv run python -m mulpure.check_table
"""

from agentkit.delegation import Job, load_jobs
from agentkit.tools import Effect
from mulpure.db import fresh_db
from mulpure.tasks import (
    access, expenses, inquiries, mails, night, orders, purchase, refunds,
    rooms,
    rules, stock, vendors
)

Tools = dict[str, Effect]


def all_tools() -> dict[str, Tools]:
    """업무마다 코드에 실제로 있는 도구와 성격."""
    db = fresh_db()
    made = {
        "stock": stock.stock_tools(db),
        "rules": rules.rule_tools(db),
        "inquiries": inquiries.inquiry_tools(db, "Q-101", ""),
        "mails": mails.mail_tools(db, "V-101"),
        "refunds": refunds.refund_tools(db),
        "purchase": purchase.purchase_tools(db, purchase.Supplier("")),
        "expenses": expenses.expense_tools(db, "P01"),
        "vendors": vendors.vendor_tools(db, "V-01"),
        "night": night.night_tools(db, "N-01", "check"),
        "rooms": rooms.room_tools(db, "RQ-01"),
    }
    found: dict[str, Tools] = {
        name: {one.name: one.effect for one in tools}
        for name, tools in made.items()
    }
    # 서버에 있는 도구와, 실행할 때 만드는 도구
    found["orders"] = orders.ORDER_EFFECTS | orders.SHIPPING_EFFECTS
    found["access"] = access.EFFECTS
    found["expenses"]["assign"] = "write"
    return found


def compare(jobs: dict[str, Job], found: dict[str, Tools]) -> list[str]:
    """표와 코드가 어긋난 곳."""
    wrong = [f"{name}: 표에 없는 업무" for name in found.keys() - jobs]
    for name in found.keys() & jobs.keys():
        listed, real = jobs[name].tools, found[name]
        wrong += [f"{name}: {one}이(가) 표에 없음"
                  for one in real.keys() - listed.keys()]
        wrong += [f"{name}: {one}은(는) 코드에 없는 도구"
                  for one in listed.keys() - real.keys()]
        wrong += [f"{name}: {one}은(는) {real[one]}인데 표는 {level}"
                  for one, level in listed.items() if one in real
                  and (level == "조회") != (real[one] == "read")]
    return sorted(wrong)


def main() -> None:
    jobs, found = load_jobs(), all_tools()
    for name, job in jobs.items():
        levels = list(job.tools.values())
        counts = [
            f"{level} {levels.count(level)}"
            for level in ("조회", "초안", "승인", "자동") if level in levels
        ]
        print(f"{name:<10} {', '.join(counts)}")
    wrong = compare(jobs, found)
    print("\n" + ("\n".join(wrong) or "표와 코드가 모두 맞음"))
    if wrong:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
