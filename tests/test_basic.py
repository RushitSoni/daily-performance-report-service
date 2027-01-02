from datetime import datetime
from app.metrics.report import find_breaks
from datetime import datetime, timedelta
from app.metrics.report import app_name, day_figures
from app.validate.schema import numbers_ok
from app.facts.builder import classify, idle_pattern, longest_stretch

def row(h, m, secs, details="Code (app) : x", task=1):
    return dict(time=datetime(2026, 7, 1, h, m), endTime=None, seconds=secs, details=details, task_id=task, inputs=10)

def test_day_figures():
    rows = [row(9, 0, 600), row(9, 5, 600), row(9, 15, 600, "Idle (app) :"), row(9, 30, 600, task=2)]
    f = day_figures(rows, timedelta(hours=9), timedelta(hours=18), 2)
    assert (f["active"], f["idle"], f["focus"]) == (1500, 900, None)  # scored later from the labels

def test_app_name():
    assert app_name("PHP (web) : PHP - Google Chrome") == "Google Chrome"

def test_numbers():
    assert numbers_ok({"a": "5 min"}, {"x": "5 min"}) and not numbers_ok({"a": "6"}, {"x": "5"})


def test_find_breaks():
    g = lambda a, b: (datetime(2026, 7, 7, *a), datetime(2026, 7, 7, *b))
    gaps = [g((11, 0), (11, 12)), g((13, 0), (13, 55)), g((16, 30), (16, 40))]
    assert find_breaks(gaps) == {1: ("lunch", 45 * 60), 2: ("tea", 10 * 60)}
    assert find_breaks(gaps[:1]) == {}

def test_idle_pattern():
    b = lambda start, m: dict(start=start, min=m, idle_min=m)
    assert idle_pattern([b("09:00", 6), b("12:00", 6), b("16:00", 6)]) == "Scattered"
    assert idle_pattern([b("12:00", 27)]) == "Clustered"


def test_classify():
    apps = [dict(app="Postman", category="Unclassified", sec=600)]
    assert classify(apps, {"postman": "Work (AI)"}) == ({"Postman": "Work"}, {"Work": 10})

def test_longest_stretch():
    r = dict(key_metrics=dict(arrival="09:00", leaving="18:00"), your_day=dict(timeline=[dict(start="13:00", end="14:00")]))
    assert longest_stretch(r) == {"from": "09:00", "to": "13:00", "length": "4h 0m"}
