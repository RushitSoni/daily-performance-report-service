from datetime import datetime
from app.metrics.report import find_breaks
from datetime import datetime, timedelta
from app.metrics.report import app_name, day_figures
from app.validate.schema import numbers_ok
from app.facts.builder import ai_only, classify, day_line, drop_repeats, idle_pattern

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

def test_drop_repeats():
    said = ["Asha was active for 10m of 6h 0m expected. Work started at 10:02, late."]
    note = "Work started at 10:02. Focus stayed level with usual."
    assert drop_repeats(note, said) == "Focus stayed level with usual."

def test_day_line():
    r = dict(key_metrics=dict(arrival="09:00", leaving="18:00"), idle=dict(lunch_min=45, tea_min=0, after_break_min=15),
             your_day=dict(timeline=[dict(start="13:00", end="14:00")]))
    assert day_line(r) == "Longest work stretch: 09:00 to 13:00 (4h 0m). Lunch 45m, tea 0m, other idle 15m."

def test_find_breaks():
    g = lambda a, b: (datetime(2026, 7, 7, *a), datetime(2026, 7, 7, *b))
    gaps = [g((11, 0), (11, 12)), g((13, 0), (13, 55)), g((16, 30), (16, 40))]
    assert find_breaks(gaps) == {1: ("lunch", 45 * 60), 2: ("tea", 10 * 60)}
    assert find_breaks(gaps[:1]) == {}

def test_idle_pattern():
    b = lambda start, m: dict(start=start, min=m, idle_min=m)
    assert idle_pattern([b("09:00", 6), b("12:00", 6), b("16:00", 6)]) == "Scattered"
    assert idle_pattern([b("12:00", 27)]) == "Clustered"

def test_ai_note_ignores_other_apps():
    note = "Google Chrome was higher than usual. AI use was light."
    assert ai_only(note, ["ChatGPT"], ["Google Chrome"]) == "AI use was light."

def test_classify():
    apps = [dict(app="Postman", category="Unclassified", sec=600)]
    assert classify(apps, {"postman": "Work (AI)"}) == ({"Postman": "Work"}, {"Work": 10})
