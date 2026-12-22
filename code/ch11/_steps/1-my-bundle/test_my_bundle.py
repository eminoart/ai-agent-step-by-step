"""확인: uv run pytest _steps/1-my-bundle -q"""

from my_bundle import same_reports


def report(number: int, at: str, body: str) -> dict:
    return {
        "report_id": f"X-{number}", "received_at": f"2026-12-14T{at}:00",
        "body": body,
    }


def test_same_words_with_other_phone_are_joined():
    assert same_reports([
        report(1, "01:00", "결제가 안 돼요. 000-0000-1101로 연락 주세요."),
        report(2, "01:10", "결제가 안돼요. 000-0000-1102로 연락 주세요."),
    ]) == {"X-2": "X-1"}


def test_other_words_are_left_alone():
    assert same_reports([
        report(1, "01:00", "결제가 안 돼요."),
        report(2, "01:01", "결제가 두 번 됐어요."),
    ]) == {}


def test_time_is_counted_from_the_first_report():
    # 셋째는 둘째와 20분 차이지만 첫째와는 40분 차이. 새 묶음이 된다
    assert same_reports([
        report(1, "01:00", "로그인이 안 돼요."),
        report(2, "01:20", "로그인이 안 돼요."),
        report(3, "01:40", "로그인이 안 돼요."),
        report(4, "01:50", "로그인이 안 돼요."),
    ]) == {"X-2": "X-1", "X-4": "X-3"}
