"""직접 써 보기: 글이 같은 신고를 앞의 신고에 묶는다."""

import re
from datetime import datetime, timedelta

from agentkit.redact import redact


def same_reports(
    reports, within: timedelta = timedelta(minutes=30)
) -> dict[str, str]:
    """{뒤 신고 번호: 앞 신고 번호}. reports는 들어온 시각 순서다.

    신고 하나는 report["report_id"], ["received_at"], ["body"]로 읽는다.
    """
    joined: dict[str, str] = {}
    # 여기에 쓴다
    return joined
