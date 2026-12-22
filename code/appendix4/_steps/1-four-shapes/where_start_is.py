"""사고의 시작이 앞의 50행 안에 드는지 센다. 모델은 안 쓴다."""

from mulpure.event_log import INCIDENTS, moment, open_log

QUERY = """
    SELECT at FROM events
    WHERE at LIKE ? || '%' AND kind = ? AND status = '오류'
    ORDER BY at, event_id
"""


def main() -> None:
    log = open_log()
    for store, start, _, kind, _, _ in INCIDENTS[2:]:  # 본 과제의 여섯 건
        first = f"{moment(start):%Y-%m-%d %H:%M:%S}"
        rows = [at for (at,) in log.execute(QUERY, [first[:10], kind])]
        before = sum(at < first for at in rows)
        newest = rows[-50:][0]
        print(f"{start} {store} {kind} 오류: 그날 시작 전 {before}행, "
              f"최신 50행은 {newest[11:16]}부터")


if __name__ == "__main__":
    main()
