"""기대 출력 만들기. Linux의 pwsh로 두 번 돌린 결과를 견준다.

  python save_expected.py 첫째/state.json 둘째/state.json

두 번이 서로 다른 줄은 '*'로 적어 견주지 않는다. 실패한 것이 있으면 멈춘다.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

from check import ANY, plain  # noqa: E402
from steps import GROUPS  # noqa: E402


def lines(seen: dict, step: dict) -> list[str]:
    out = seen["out"].split("\n")
    return [plain(line) for line in (out[-1:] if step.get("tests") else out)]


def main(first: str, second: str) -> None:
    runs = [json.loads(Path(p).read_text("utf-8"))["groups"]
            for p in (first, second)]
    found = {}
    for folder, name, steps in GROUPS:
        a, b = (run[f"{folder}/{name}"] for run in runs)
        for no, (step, one, two) in enumerate(zip(steps, a, b), 1):
            if step["kind"] != "ps" or step.get("info") \
                    or step.get("quiet") or step.get("varies"):
                continue
            label = f"{folder}/{name}/{no}"
            if one["status"] == "실패" or one["codes"] != two["codes"]:
                sys.exit(f"실패한 것이 있음: {label}")
            left, right = lines(one, step), lines(two, step)
            if len(left) != len(right):
                sys.exit(f"줄 수가 다름: {label}")
            found[label] = {"code": one["codes"][-1], "out": [
                x if x == y else ANY for x, y in zip(left, right)
            ]}
    text = json.dumps(found, ensure_ascii=False, indent=0)
    (HERE / "expected.json").write_text(text + "\n", encoding="utf-8")
    print(f"{len(found)}개를 적음")


if __name__ == "__main__":
    main(*sys.argv[1:])
