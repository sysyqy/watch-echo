from datetime import datetime

from bili_echo.analytics.demo_data import CN_TZ, generate_demo_history


def test_today_records_stay_on_current_calendar_day_before_demo_window() -> None:
    early_morning = datetime(2026, 12, 16, 0, 15, 21, tzinfo=CN_TZ)

    items, _, _ = generate_demo_history(now=early_morning)

    today = early_morning.date().isoformat()
    today_records = [item for item in items if item["view_date"] == today]

    assert len(today_records) >= 7
    assert all(item["view_at"] <= int(early_morning.timestamp()) for item in today_records)
