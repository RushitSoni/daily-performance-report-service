from datetime import datetime, timedelta as td
from app.llm import scores
from app.metrics.report import day_figures
from app.validate.schema import false_claim, field_claim

H = lambda h, m=0: td(hours=h, minutes=m)

def test_late_minutes_match_the_arrival_shown():
    at = datetime(2026, 2, 3, 16, 10, 59)
    rows = [dict(time=at, endTime=at + td(hours=3), details="Code (app)", task_id=1, inputs=1)]
    assert day_figures(rows, H(10), H(19), 2)["late"] == 370

def test_arrival_and_leaving_are_not_the_shift():
    f = dict(planned_start="10:00", planned_end="19:00", arrived="16:10", left="19:27")
    assert false_claim("The shift began at 16:10 and ended at 19:27.", f)
    assert not false_claim("The shift started at 10:00 and they arrived at 16:10.", f)
    assert not false_claim("They worked from 16:10 to 19:27.", f)

def test_ai_wording():
    assert false_claim("No AI tool was used.", {})
    assert not false_claim("No AI tool was detected.", {})

def test_idle_summary_is_not_only_a_figure():
    facts = dict(idle=dict(total="0m"))
    assert field_claim("idle_summary", "0m", facts)
    assert not field_claim("idle_summary", "There was no idle time.", facts)

def test_overstated_share():
    assert scores.OVERSTATED.search("Nearly all time is spent on development tools.")
    assert not scores.OVERSTATED.search("Most time went to Android Studio.")
