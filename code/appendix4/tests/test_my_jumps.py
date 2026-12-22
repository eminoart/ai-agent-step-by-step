"""직접 써 보기의 완성본."""

import importlib.util
from pathlib import Path

PATH = Path("_steps/2-my-jumps/src/mulpure/my_jumps.py")


def test_finds_each_rise_once():
    spec = importlib.util.spec_from_file_location("my_jumps", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    counts = {"09:00": 1, "09:10": 6, "09:20": 9, "09:30": 0, "09:40": 5}
    assert module.my_jumps(counts) == ["09:10", "09:40"]
    assert module.my_jumps({"09:00": 4}) == []
