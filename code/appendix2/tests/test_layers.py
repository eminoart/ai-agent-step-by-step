"""agentkit은 업무를 모른다. 설치 확인만 예외."""

from pathlib import Path

import agentkit


def test_agentkit_does_not_import_mulpure():
    folder = Path(agentkit.__file__).parent
    users = [
        path.name for path in folder.glob("*.py")
        if "mulpure" in path.read_text(encoding="utf-8")
    ]
    assert users == ["check.py"]
