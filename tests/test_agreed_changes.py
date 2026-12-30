from datetime import date, datetime, timedelta as td
from app.facts.builder import alert_sentence, metric_rows, standouts, verdict
from app.llm import client
from app.metrics.report import day_figures
from app.metrics.schedule import Calendar
from app.validate.schema import Overview, Sections, field_claim

H = lambda h, m=0: td(hours=h, minutes=m)
SETTINGS = dict(start_time=H(10), end_time=H(19), work_schedule="{}")

def shift(i, start, updated, since=date(2026, 6, 1)):
    return dict(id=i, appuser_id=1, shift_id=i, start_date=since, end_date=None, start_time=H(start), end_time=H(start + 9),
                working_days=None, special_day_rules=None, created_at=datetime(2026, 1, 1), updated_at=updated)

def test_the_last_database_update_wins():
    cal = Calendar(SETTINGS, [shift(1, 8, datetime(2026, 6, 8)), shift(2, 11, datetime(2026, 6, 3), date(2026, 6, 2))])
    assert cal.plan(1, date(2026, 6, 5))["parts"] == [(H(8), H(17))]

def test_no_usable_shift_means_company_hours():
    assert Calendar(SETTINGS).plan(1, date(2026, 6, 5))["parts"] == [(H(10), H(19))]

def test_attendance_stops_at_100_and_overtime_is_kept_apart():
    at = datetime(2026, 7, 6, 10)
    rows = [dict(time=at, endTime=at + td(hours=10), details="x", task_id=1, inputs=1)]
    f = day_figures(rows, H(10), H(19), 2)
    assert f["attendance"] == 100 and f["overtime"] == 2 * 3600  # 10h against 8h
    r = dict(key_metrics=dict(productivity=dict(today=None), focus=dict(today=None), attendance=dict(today=100), overtime_min=120, expected_min=480),
             day_values=dict(efficiency=None))
    assert standouts(r) == ["2h 0m of overtime"]

def test_one_rule_for_target_and_average():
    assert verdict(True, "better") == "Good"
    assert verdict(True, "worse") == "On target, no concern"
    assert verdict(False, "better") == "Improving, still short"
    assert verdict(False, "worse") == "Needs attention"
    assert verdict(None, "worse") == ""

def test_key_metrics_keep_the_productivity_score_and_show_the_low_hour():
    m = lambda today, usual=None: dict(today=today, avg_7=usual)
    r = dict(key_metrics=dict(active=m(476), expected_min=480, attendance=m(99.2), late=m(0), idle=m(33),
                              idle_after_break_min=33, productivity=m(75), focus=m(75)),
             day_values=dict(arrive_min=575, shift_start=600, leave_min=1109, shift_end=1140, efficiency=75),
             averages=dict(arrive_min=None, leave_min=None, after_break=None, efficiency=None),
             limits=dict(grace=1, idle=30, peak=60, low=30), hours=[dict(hour=10, pct=80, available_min=60)])
    rows = {x["name"]: x for x in metric_rows(r, dict(productivity=60, focus=60, efficiency=60))}
    assert (rows["Productivity"]["today"], rows["Productivity"]["target"]) == ("75%", "≥ 60%")
    assert rows["Idle Outside Breaks"]["gap"] == "3m over the 30m limit"
    assert (rows["Low Hour"]["today"], rows["Low Hour"]["target"]) == ("10AM-11AM (80%)", "≥ 30%")

def test_the_summary_is_sent_every_fact_it_is_asked_to_state(monkeypatch):
    seen = {}
    def fake(system, data, model, reject=None):
        seen[next(iter(model.model_fields))] = set(data)
        return None
    monkeypatch.setattr(client, "ask", fake)
    wanted = {"active", "expected_active", "productive_time", "non_work_time", "main_task",
              "overtime"}
    client.write(Overview, dict(dict.fromkeys(wanted, "x"), rank=None))
    assert wanted <= seen["executive_summary"]

def test_a_high_alert_is_never_left_out(monkeypatch):
    facts = dict(alerts=dict(late_start=dict(value="1h 5m", level="High")), open_tasks=dict(count=0), day_result={})
    line = alert_sentence("late_start", facts["alerts"]["late_start"])
    monkeypatch.setattr(client, "ask", lambda s, d, model, reject=None:
                        {f: [] if f in ("strengths", "improve", "action") else "Fine." for f in model.model_fields})
    assert client.write(Sections, facts)["improve"] == [line]
    monkeypatch.setattr(client, "ask", lambda *a, **k: None)
    assert client.write(Sections, facts)["improve"] == [line]

def test_trend_does_not_call_a_met_goal_a_concern():
    facts = dict(day_result=dict(measures=[dict(name="Attendance", result="goal met")]))
    assert field_claim("trend", "Attendance is a concern.", facts)
    assert not field_claim("trend", "Attendance dipped but is no concern.", facts)

def test_code_writes_the_summary_risk_line(monkeypatch):
    monkeypatch.setattr(client, "ask", lambda *a, **k: {"executive_summary": ["A.", "B.", "C."]}
                        if next(iter(a[2].model_fields)) == "executive_summary" else None)
    out = client.write(Overview, dict(stretch_line="Longest was 2h.", rank=None,
                                      main_risk="Left at 18:29, 31m before the 19:00 end time."))
    assert out["executive_summary"] == ["A.", "B.", "Longest was 2h.", "Left at 18:29, 31m before the 19:00 end time."]
    assert out["executive_summary"][-1] == "Left at 18:29, 31m before the 19:00 end time."
