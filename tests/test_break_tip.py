from datetime import datetime, timedelta
from app.metrics import breaks as br
from app.metrics.report import day_figures, hours
from app.validate.schema import BreakTips, bad_fields

def day(d):
    at = lambda h, m: datetime(2026, 6, d, h, m)
    rows = [dict(time=at(h, m), endTime=None, seconds=1800, details="Code (app) : x", task_id=1, inputs=10)
            for h, m in [(9, 0), (9, 30), (10, 0), (10, 30), (11, 0), (11, 30), (12, 0), (12, 30),
                         (14, 0), (14, 30), (15, 0), (15, 30)]]
    return day_figures(rows, timedelta(hours=9), timedelta(hours=18), 2)

def tips(n=6):
    return br.suggest([day(d) for d in range(1, n + 1)], hours, dict(lunch=45, tea=15))

def test_picks_the_quiet_hour():
    s = tips()["slots"][0]
    assert (s["kind"], s["time"], s["lowest_days"]) == ("lunch", "1:00 PM to 1:45 PM", 6)

def test_needs_enough_days():
    assert tips(4)["slots"] == []

def test_model_break_text_is_checked():
    t = tips()
    good = dict(lunch_tip=f"Consider lunch from {t['slots'][0]['time']}.", lunch_why="This hour is quieter.",
                tea_tip="", tea_why="")
    assert bad_fields(good, br.facts("A", t), BreakTips) == set()
    assert bad_fields(dict(good, lunch_why="It is 97% quieter."), br.facts("A", t), BreakTips) == {"lunch_why"}
