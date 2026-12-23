from datetime import datetime, timedelta
from app.metrics.report import day_figures, peak_hours

def row(day, h, m, minutes):
    return dict(time=datetime(2026, 7, day, h, m), endTime=None, seconds=minutes * 60,
                details="Code (app) : x", task_id=1, inputs=10)

def figures(rows):
    return day_figures(rows, timedelta(hours=9), timedelta(hours=18), 2)

def today():
    return figures([row(7, 9, 30, 30), row(7, 10, 0, 60), row(7, 11, 0, 60), row(7, 12, 0, 60),
                    row(7, 13, 30, 30), row(7, 14, 0, 30)])

def test_labels_and_marks():
    hrs, s = peak_hours(today(), [])
    assert [h["label"] for h in hrs] == ["9AM (from 9:30)", "10AM", "11AM", "12PM", "1PM (lunch)", "2PM (to 2:30)"]
    assert (s["best_hour"], s["best_ties"], s["lowest_hour"], s["lowest_break"]) == ("10AM", 2, "1PM", "lunch")
    assert s["change"] is None and all(h["change"] is None for h in hrs)

def test_compare_with_earlier_days():
    past = figures([row(6, 13, 0, 60), row(6, 14, 0, 60)])
    hrs, s = peak_hours(today(), [past])
    assert hrs[4]["change"] == -50 and s["lunch_change"] == -50
