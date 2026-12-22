"""내가 쓴 과제를 채점기가 읽는지 본다. 모델은 안 부른다."""

from agentkit.evals import load_tasks
from mulpure.tasks.rules import read_conclusion, rule_texts

for task in load_tasks("evals/mine.jsonl"):
    value = read_conclusion(task.sample)
    mark = "맞음" if value == task.expect else "틀림"
    print(f"{task.id}: 정답 {task.expect!r}, 읽은 값 {value!r}, {mark}")
    print("  없는 규정:", set(task.needs) - set(rule_texts()) or "없음")
