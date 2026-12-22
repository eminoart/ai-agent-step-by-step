"""vectors.json의 값을 세 언어가 똑같이 내는지 견준다."""

import hashlib
import json
import subprocess

import rfc8785

from langs import ROOT, VECTORS

CASES = json.loads((ROOT / "vectors.json").read_text("utf-8"))


def expected() -> dict[str, str | None]:
    """파이썬이 낸 값. 키는 '키: 이름'으로 적는다."""
    return {c["name"]: c["sha256"] for c in CASES["fingerprint"]} | {
        f"키: {c['name']}": c["key"] for c in CASES["order_key"]}


def portable() -> set[str]:
    risky = {c["name"] for c in CASES["fingerprint"] if not c["portable"]}
    return set(expected()) - risky


def computed(lang: str) -> dict[str, dict]:
    command, _ = VECTORS[lang]
    done = subprocess.run(
        [*command, str(ROOT / "vectors.json")],
        capture_output=True, check=True, encoding="utf-8")
    rows = [json.loads(line) for line in done.stdout.splitlines()]
    return {row["name"]: row for row in rows}


def rfc_text(case: dict) -> str | None:
    """RFC 8785로 적은 글. 규격이 받지 않는 숫자면 None."""
    try:
        return rfc8785.dumps([
            case["tool"], json.loads(case["args_json"]),
            case["policy_version"], case["reason"],
        ]).decode()
    except rfc8785.CanonicalizationError:
        return None


def our_text(case: dict) -> str:
    """6장 fingerprint가 해시하기 전의 글."""
    return json.dumps([
        case["tool"], json.loads(case["args_json"]),
        case["policy_version"], case["reason"],
    ], ensure_ascii=False, sort_keys=True)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def mark(ok: bool) -> str:
    return "같음" if ok else "다름"


def main() -> None:
    want = expected()
    built = [lang for lang, (_, path) in VECTORS.items() if path.exists()]
    got = {lang: computed(lang) for lang in built}
    print(f"옮긴 함수의 값이 파이썬과 같은가 ({', '.join(built)})")
    for name, value in want.items():
        marks = " ".join(mark(got[lang][name]["value"] == value)
                         for lang in built)
        print(f"  {marks}  {name}{'' if name in portable() else ' (*)'}")
    print("(*) 옮기면 달라질 수 있어 인자에 쓰지 않기로 한 것")

    print("\n그 언어의 JSON 함수를 그대로 썼을 때 같은 것")
    prints = [c["name"] for c in CASES["fingerprint"]]
    for lang in built:
        same = sum(got[lang][n]["plain"] == want[n] for n in prints)
        print(f"  {lang}: {len(prints)}개 가운데 {same}개")

    print("\n6장의 지문과 RFC 8785 (파이썬 rfc8785 꾸러미)")
    texts = {c["name"]: rfc_text(c) for c in CASES["fingerprint"]}
    same = sum(t is not None and sha256(t) == want[n]
               for n, t in texts.items())
    refused = [n for n, t in texts.items() if t is None]
    print(f"  같은 값: {len(texts)}개 가운데 {same}개")
    print(f"  RFC 8785가 받지 않음: {', '.join(refused)}")
    first = CASES["fingerprint"][0]
    print(f"  6장:      {our_text(first)}")
    print(f"  RFC 8785: {texts[first['name']]}")
    if "typescript" in built:
        ts = got["typescript"]
        same = sum(t is not None and sha256(t) == ts[n]["rfc"]
                   for n, t in texts.items())
        no = [n for n in texts if ts[n]["rfc"] is None]
        print(f"  타입스크립트로 옮긴 RFC 8785와 같은 값: "
              f"{len(texts) - len(refused)}개 가운데 {same}개")
        print(f"  타입스크립트가 받지 않음: {', '.join(no)}")


if __name__ == "__main__":
    main()
