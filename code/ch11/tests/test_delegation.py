"""위임 기준표는 코드가 읽을 수 있는 자료다."""

import tomllib
from pathlib import Path

NEEDED = {"name", "scope", "if_wrong", "undo", "guards", "evidence"}


def test_every_job_is_filled_in():
    text = Path("delegation.toml").read_text(encoding="utf-8")
    jobs = tomllib.loads(text).get("job", [])
    assert len(jobs) == 11
    for job in jobs:
        assert NEEDED <= set(job), job["name"]
        assert job["scope"].startswith(
            ("조회", "초안", "승인받고 실행", "스스로 실행")
        )
