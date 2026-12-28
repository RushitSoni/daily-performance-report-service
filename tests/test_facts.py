from app.facts.builder import breaks_taken, history
from app.metrics.report import hours
from app.validate.schema import false_claim
from datetime import datetime

def test_history_is_named_by_the_days_it_covers():
    assert history("2h 43m", 0, "x") is None
    assert "previous_recorded_day" in history("2h 43m", 1, "19m higher")
    assert "average_of_previous_5_days" in history("2h 43m", 5, "19m higher")

def test_only_real_breaks_are_listed():
    block = dict(kind=None, start="12:54", end="13:05", break_min=0)
    assert breaks_taken(dict(idle=dict(blocks=[block]))) == "none"
    lunch = dict(block, kind="lunch", break_min=11)
    assert breaks_taken(dict(idle=dict(blocks=[lunch])))[0]["type"] == "lunch"

def test_break_wording_is_rejected_without_a_break():
    text = "Idle time was 14m higher than usual after breaks."
    assert false_claim(text, dict(breaks_taken="none"))
    assert false_claim(text, dict(day_result=dict(breaks_taken="none")))
    assert not false_claim(text, dict(breaks_taken=[dict(type="lunch")]))
    assert not false_claim("No idle time came after a break.", dict(breaks_taken="none"))

def test_a_very_short_part_hour_is_not_low():
    at = lambda h, m: datetime(2026, 7, 1, h, m)
    f = dict(first=at(12, 0), last=at(13, 6), pieces=[(at(12, 0), at(13, 0), {})])
    assert [h["level"] for h in hours(f)] == ["peak", "part_hour"]

def test_nothing_to_report_needs_no_extra_text():
    from app.validate.schema import Day, required_fields
    need = required_fields(Day, dict(ai_use=dict(total="0m"), idle=dict(total="0m")))
    assert not need & {"apps_note", "idle_note", "idle_headline"}
    assert {"apps_headline", "idle_summary"} <= need

def test_late_arrival_is_stated_as_the_persons_arrival():
    from app.facts.builder import attendance_times
    r = dict(day_values=dict(shift_start=600, shift_end=1140, leave_min=1167),
             key_metrics=dict(arrival="16:10", leaving="19:27", late=dict(today=371)),
             trend=dict(days_in_average=0))
    f = attendance_times(r)
    assert (f["planned_start"], f["arrived"], f["arrived_late_by"]) == ("10:00", "16:10", "6h 11m")
    assert f["left_before_planned_end_by"] is None

def test_a_dropped_field_does_not_break_the_check():
    from app.validate.schema import Day, problems
    facts = dict(ai_use=dict(total="0m"), idle=dict(total="0m"))
    out = dict.fromkeys(Day.model_fields, "Fine.")
    out["apps_note"] = None
    assert problems(out, facts, Day) == {}

def test_missed_goals_and_wrong_causes_are_removed():
    from app.validate.schema import trimmed
    facts = dict(day_result=dict(measures=[dict(name="Efficiency", result="goal missed: 21.2% short")]))
    assert trimmed(["Focus was high.", "Efficiency is at a low level."], facts, "strengths") == ["Focus was high."]
    assert trimmed("The shift was missed. Work began late.", facts, "improve") == "Work began late."
    assert trimmed("The rank is middling. Lateness lowered the score.", facts, "rank_note") == "The rank is middling."

def test_each_section_sees_only_its_own_facts(monkeypatch):
    from app.llm import client
    from app.validate.schema import Day
    seen = {}
    def fake(system, data, model, reject=None):
        seen[tuple(model.model_fields)[0]] = set(data)
        return dict.fromkeys(model.model_fields, "Fine.")
    monkeypatch.setattr(client, "ask", fake)
    client.write(Day, dict(ai_use=dict(total="0m"), idle=dict(total="0m"), apps=[1], apps_used=1))
    assert seen["apps_headline"] == {"ai_use"} and "ai_use" not in seen["activities_headline"]
