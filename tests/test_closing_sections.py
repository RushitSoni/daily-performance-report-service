from datetime import datetime, timedelta
from app.facts.builder import classify, compared
from app.validate.schema import false_claim
from app.metrics import breaks as br
from app.metrics import windows as win
from app.metrics.report import find_breaks, hours, day_figures

def test_compared_uses_time_for_a_tiny_base():
    assert compared(158, 4) == "2h 34m higher"
    assert compared(487, 497) == "2% lower"

def test_false_claims_are_rejected():
    facts = dict(lateness=dict(recorded_days_late_in_a_row=15), hourly_activity=dict(breaks_explain_low_hours=False),
                 today_position="last", open_tasks=dict(count=0))
    for text in ("This is 1h 31m late and matches the usual figure of 2h 42m.",
                 "Active time was 2h 11m, which is higher than 6h 12m.",
                 "This is the 7th day in a row.",
                 "A break explains the low activity from 6PM to 9PM.",
                 "A high position does not mean good performance.",
                 "There are no open tasks."):
        assert false_claim(text, facts), text

def test_true_claims_pass():
    facts = dict(lateness=dict(recorded_days_late_in_a_row=15), hourly_activity=dict(breaks_explain_low_hours=False))
    for text in ("Lateness was 1h 31m, lower than the usual 2h 42m.",
                 "Active time was 6h 12m, which is 4h 1m higher than the average of 2h 11m.",
                 "AI tool time was 0m, the same as the usual 0m.",
                 "This is the 15th day in a row.",
                 "A break does not explain the low activity."):
        assert false_claim(text, facts) is None, text

def test_shift_ending_at_3_has_only_lunch():
    assert win.fit(510, 900) == dict(lunch=(720, 900))
    f = day_figures([dict(time=datetime(2026, 7, 4, 9), endTime=None, seconds=600, details="x",
                          task_id=1, inputs=1)], timedelta(hours=8, minutes=30), timedelta(hours=15), 2)
    assert f["expected"] == (390 - 45) * 60

def test_shift_starting_after_5_has_only_tea():
    assert win.fit(17 * 60, 2 * 60) == dict(tea=(1020, 1140))

def test_no_tea_after_an_early_shift():
    gap = (datetime(2026, 7, 4, 17, 3), datetime(2026, 7, 4, 22, 9))
    assert find_breaks([gap], win.fit(510, 900)) == {}

def test_only_lunch_is_suggested_for_an_early_shift():
    at = lambda d, h: datetime(2026, 6, d, h, 0)
    rows = lambda d: [dict(time=at(d, h), endTime=None, seconds=3600 if h != 13 else 600,
                           details="x", task_id=1, inputs=1) for h in range(9, 16)]
    past = [day_figures(rows(d), timedelta(hours=8, minutes=30), timedelta(hours=15), 2) for d in range(1, 7)]
    tips = br.suggest(past, hours, dict(lunch=45, tea=15), (), win.fit(510, 900))
    assert [s["kind"] for s in tips["slots"]] == ["lunch"]

def test_categories_from_the_model_reach_the_totals():
    apps = [dict(app="aaaa", category="Unclassified", sec=600)]
    assert classify(apps, {"aaaa": "Non-work"})[1] == {"Non-work": 10}
