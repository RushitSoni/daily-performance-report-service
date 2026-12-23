from datetime import datetime, timedelta
from app.metrics.report import app_name, day_figures
from app.validate.schema import numbers_ok

def row(h, m, secs, details="Code (app) : x", task=1):
    return dict(time=datetime(2026, 7, 1, h, m), endTime=None, seconds=secs, details=details, task_id=task, inputs=10)

def test_day_figures():
    rows = [row(9, 0, 600), row(9, 5, 600), row(9, 15, 600, "Idle (app) :"), row(9, 30, 600, task=2)]
    f = day_figures(rows, timedelta(hours=9), timedelta(hours=18), 2)
    assert (f["active"], f["idle"], f["focus"]) == (1500, 900, 60.0)

def test_app_name():
    assert app_name("PHP (web) : PHP - Google Chrome") == "Google Chrome"

def test_numbers():
    assert numbers_ok({"a": "5 min"}, {"x": "5 min"}) and not numbers_ok({"a": "6"}, {"x": "5"})
