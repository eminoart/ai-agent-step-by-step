"""여러 에이전트: 한 예산을 나눠 쓰고, 맡긴 일의 결과를 모은다."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from agentkit.llm import LLM, Reply, Request, Usage
from agentkit.loop import Dispatch, Limits, StopRun, run_agent
from agentkit.state import RunState
from agentkit.tools import Tool, ToolError

# 이름을 주면 그 에이전트가 쓸 모델을 돌려준다
Hire = Callable[[str], LLM]
MAX_TOGETHER = 10  # 한꺼번에 맡길 수 있는 수


@dataclass(frozen=True)
class Job:
    """에이전트 하나에 맡길 일. 도구가 곧 넘기는 권한이다."""

    name: str
    state: RunState
    tools: Sequence[Tool]
    dispatch: Dispatch | None = None


class Team:
    """누가 부르든 토큰은 한 예산에서 뺀다."""

    def __init__(
        self, hire: Hire, max_tokens: int, limits: Limits = Limits(20, 4)
    ):
        self.hire = hire
        self.max_tokens = max_tokens
        self.limits = limits
        self.usage = Usage()
        self.model_calls = 0
        self.seconds = 0.0  # 동시에 한 일은 가장 오래 걸린 것만
        self.names: list[str] = []

    @property
    def tokens(self) -> int:
        return self.usage.input + self.usage.output

    async def run(self, job: Job) -> RunState:
        state, seconds = await self._run(self._name(job), job)
        self.seconds += seconds
        return state

    async def run_together(self, jobs: Sequence[Job]) -> list[RunState]:
        """서로 기다리지 않아도 되는 일을 한꺼번에 시작한다."""
        if len(jobs) > MAX_TOGETHER:
            raise ToolError(f"한 번에 {MAX_TOGETHER}명까지. 나눠서 맡길 것")
        named = [(self._name(job), job) for job in jobs]
        try:
            async with asyncio.TaskGroup() as group:
                tasks = [
                    group.create_task(self._run(*one)) for one in named
                ]
        except ExceptionGroup as errors:  # 하나가 실패하면 모두 멈춤
            raise errors.exceptions[0]
        done = [task.result() for task in tasks]
        self.seconds += max((seconds for _, seconds in done), default=0)
        return [state for state, _ in done]

    def _name(self, job: Job) -> str:
        """같은 이름으로 다시 불러도 기록이 섞이지 않게 번호를 붙인다."""
        self.names.append(f"{job.name}-{len(self.names) + 1}")
        return self.names[-1]

    async def _run(self, name: str, job: Job) -> tuple[RunState, float]:
        llm = MeteredLLM(self.hire(name), self)
        state = job.state
        try:
            await run_agent(
                state, llm, job.tools, job.dispatch, self.limits
            )
        except StopRun as stop:  # 예산이 떨어짐
            state.status, state.note = stop.reason, stop.note
        return state, llm.seconds


class MeteredLLM:
    """부를 때마다 팀 예산을 확인하고 쓴 만큼 적는다."""

    def __init__(self, llm: LLM, team: Team):
        self.llm, self.team = llm, team
        self.model = llm.model
        self.seconds = 0.0

    async def ask(self, request: Request) -> Reply:
        team = self.team
        if team.tokens >= team.max_tokens:
            raise StopRun("team_budget", f"토큰 {team.tokens:,}개 씀")
        reply = await self.llm.ask(request)
        team.usage += reply.usage
        team.model_calls += 1
        self.seconds += reply.seconds
        return reply
