from datetime import date, datetime, timedelta as td
from app.metrics.report import day_figures
from app.metrics.schedule import Calendar

H = lambda h, m=0: td(hours=h, minutes=m)
MON, SAT = date(2026, 7, 6), date(2026, 7, 4)
SETTINGS = dict(start_time=H(10), end_time=H(19), work_schedule='{"Saturday":{"base":"off","o1":"half"}}')

def leave(duration, start=None, end=None):
    return dict(employee_id=1, leave_from=MON, leave_to=MON, duration=duration, start_time=start, end_time=end)

def day(plan, start=(10, 0), minutes=480):
    at = datetime.combine(MON, datetime.min.time()) + H(*start)
    rows = [dict(time=at, endTime=at + td(minutes=minutes), details="Code (app)", task_id=1, inputs=100)]
    return day_figures(rows, H(10), H(19), 2, plan)

def test_full_and_half_day_leave():
    full = Calendar(SETTINGS, leaves=[leave("full_day")]).plan(1, MON)
    assert day(full)["expected"] == 0 and day(full)["late"] == 0
    first = Calendar(SETTINGS, leaves=[leave("first_half")]).plan(1, MON)
    f = day(first, start=(14, 30), minutes=240)
    assert f["late"] == 0 and f["expected"] == 4 * 3600

def test_week_off_half_saturday_and_holiday():
    cal = Calendar(SETTINGS, holidays=[dict(start_date=MON, end_date=None)])
    assert cal.plan(1, MON)["label"] == "Holiday"
    assert cal.plan(1, SAT)["share"] == 0.5                                 # first Saturday
    assert cal.plan(1, SAT + td(days=7))["label"] == "Week Off"

def test_split_shift_break_is_not_idle():
    shift = dict(id=1, appuser_id=1, shift_id=1, start_date=date(2026, 1, 1), end_date=None,
                 start_time=H(9, 30), end_time=H(18, 30), working_days='["Mon"]', special_day_rules=None)
    segments = [dict(id=i, shift_id=1, order_index=i, start_time=a, end_time=b)
                for i, (a, b) in enumerate([(H(9, 30), H(12, 30)), (H(14, 30), H(18, 30))])]
    plan = Calendar(SETTINGS, [shift], segments).plan(1, MON)
    at = lambda h, m=0: datetime.combine(MON, datetime.min.time()) + H(h, m)
    rows = [dict(time=at(a, b), endTime=at(c, d), details="x", task_id=1, inputs=1)
            for a, b, c, d in ((9, 30, 12, 30), (14, 30, 18, 30))]
    f = day_figures(rows, H(10), H(19), 2, plan)
    assert f["gaps"] == [] and f["expected"] == 6.75 * 3600  # 7h less the tea break

def test_tiny_day_has_no_score():
    plan = Calendar(SETTINGS).plan(1, MON)
    assert day(plan, minutes=8)["productivity"] is None
    assert day(plan, minutes=180)["productivity"] is not None
