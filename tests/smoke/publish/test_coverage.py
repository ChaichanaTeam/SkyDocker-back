from datetime import date, datetime, timezone

from backend_src.sync.geozone import activity_coverage


def _utc(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


def test_morning_plan_is_capped_by_the_max_age():
    covered = activity_coverage(_utc(7, 10), [date(2026, 12, 7)])
    assert covered == _utc(7, 22), "Today's AUP lasts until tomorrow 06:00, but data older than 12 h is not trusted"


def test_sync_before_the_day_start_covers_until_it():
    assert activity_coverage(_utc(7, 2), [date(2026, 12, 6)]) == _utc(7, 6), (
        "Before 06:00 UTC the AUP day of yesterday is current, it ends at 06:00"
    )


def test_evening_plan_of_tomorrow_reaches_the_max_age():
    covered = activity_coverage(_utc(7, 20), [date(2026, 12, 7), date(2026, 12, 8)])
    assert covered == _utc(8, 8), "Tomorrow's AUP lasts until the day after, capped 12 h after the sync"


def test_late_sync_without_tomorrow_plan_ends_with_the_current_day():
    assert activity_coverage(_utc(7, 23, 30), [date(2026, 12, 7)]) == _utc(8, 6), (
        "Without tomorrow's AUP the coverage ends with the current AUP day"
    )


def test_no_activations_cover_the_current_day():
    assert activity_coverage(_utc(7, 23, 30), []) == _utc(8, 6), (
        "An AUP without reservations still says nothing is reserved until the day ends"
    )
