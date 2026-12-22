"""일부러 틀리게 감싼 것. 중복 막기를 정책 검사와 승인 바깥에 둔다."""

from functools import partial

from together import KEYS, SCOPES, may_approve

from agentkit.approval import approval_by
from agentkit.effects import run_once
from agentkit.identity import with_approver, with_identity
from agentkit.loop import make_dispatch
from agentkit.policy import with_policy
from agentkit.redact import with_redaction
from mulpure.tasks.purchase import purchase_policy


def swapped(db, desk, log, supplier, tools):
    inner = with_redaction(make_dispatch(tools))
    inner = with_identity(inner, supplier.identity, SCOPES)
    approval = with_approver(
        desk, approval_by(desk, inner), partial(may_approve, db)
    )
    gate = with_policy(inner, tools, purchase_policy(db), approval)
    return run_once(gate, log, KEYS, supplier.find)
