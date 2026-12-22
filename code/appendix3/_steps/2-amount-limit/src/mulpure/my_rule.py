"""직접 써 보기: 사번마다 승인할 수 있는 금액."""

from agentkit.approval import Ticket

LIMITS = {"E103": 100_000, "E101": 1_000_000}


def my_rule(employee: dict, ticket: Ticket) -> bool:
    """적어 둔 금액까지만 승인할 수 있다. 없는 사번은 0원."""
    limit = LIMITS.get(employee["employee_id"], 0)
    return int(ticket.args["amount"]) <= limit
