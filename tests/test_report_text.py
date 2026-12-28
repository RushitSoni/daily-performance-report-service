from app.facts.builder import measures, metric_rows
from app.llm.client import clean

def test_empty_values_are_not_sent_to_the_model():
    assert clean(dict(a=None, b=dict(c=None), d=[None], e=0, f=False)) == dict(e=0, f=False)

def test_dip_that_meets_the_target_is_neutral():
    m = lambda today, usual: dict(today=today, avg_7=usual)
    r = dict(key_metrics=dict(active=m(570, 574), expected_min=480, attendance=m(118.8, 119.7), late=m(0, 0),
                              idle=m(0, 0), idle_after_break_min=0, productivity=m(1, 1), focus=m(100, 100)),
             day_values=dict(arrive_min=570, shift_start=600, leave_min=1140, shift_end=1140, efficiency=0.4),
             averages=dict(arrive_min=570, leave_min=1144, after_break=0, efficiency=0.4),
             limits=dict(grace=1, idle=30, peak=60, low=30), hours=[dict(hour=10, pct=100, available_min=60)])
    rows = {x["name"]: x for x in metric_rows(r, dict(productivity=60, focus=60, efficiency=60))}
    assert rows["Active Time"]["trend"] == "" and rows["Attendance"]["trend"] == ""
    r.update(metric_rows=list(rows.values()), trend=dict(days_in_average=7), idle=dict(blocks=[]))
    sent = {x["name"]: x for x in measures(r)}
    assert "Idle Outside Breaks" not in sent  # no break, so only Idle Time is sent
    assert sent["Leaving"]["history"]["today_is"] == "4m earlier"
