from app.facts.builder import day_facts, split_apps
from app.llm import worksplit
from app.validate import repeats
from app.validate.wording import plain
from app.llm.scores import quiet_note
from app.validate.schema import DOUBLE_LIMIT

def measure(name, value, gap, verdict="Needs attention"):
    return dict(name=name, value=value, result=f"goal missed: {gap}", verdict=verdict)

DAY = [measure("Active Time", "7h 56m", "4m short of the 8h 0m target"),
       measure("Attendance", "99.2%", "0.8% short of the 100% target"),
       measure("Leaving", "18:29", "31m before the 19:00 end time"),
       measure("Idle Outside Breaks", "33m", "3m over the 30m limit"),
       measure("Idle Time", "41m", "3m over the 38m limit")]

def test_each_problem_once_whatever_the_model_writes():
    improve, action = repeats.closing(DAY, {}, ["Idle time was 41m.", "Leaving was early."], ["Aim for 8h."])
    assert improve == ["Left at 18:29, 31m before the 19:00 end time; active time was 4m short of the 8h 0m target.",
                       "Idle time outside breaks was 33m, 3m over the 30m limit."]
    assert len(action) == 2

def test_no_limit_on_count():
    names = ["Arrival", "Leaving", "Idle Time", "Productivity", "Focus", "Efficiency"]
    improve, action = repeats.closing([measure(n, "x", "y") for n in names], {}, [], [])
    assert len(improve) == len(action) == 6

def test_early_arrival_is_a_strength():
    arrival = [dict(name="Arrival", value="09:35", result="goal met")]
    assert repeats.strengths(["Productivity was 90%."], arrival, "10:00")[1] == \
        "Arrived at 09:35, before the 10:00 shift start."

def test_never_the_user():
    assert plain("The user was engaged, but 182 app switches show their day.") == \
        "You were engaged, but many app switches show your day."
    assert plain("Fixed the user interface.") == "Fixed the user interface."

def test_quiet_time_note():
    note = quiet_note(dict(work_time="7h 56m", quiet_time_with_no_input_or_call="1h 20m"))
    assert "1h 20m" in note and "separate from idle time" in note

def test_mixed_app_keeps_both_parts():
    apps = [dict(app="YouTube", work_min=118, non_min=7), dict(app="Code", work_min=145, non_min=0)]
    assert split_apps(apps, "work_min")[1] == dict(app="YouTube", time="1h 58m")
    assert split_apps(apps, "non_min") == [dict(app="YouTube", time="7m")]

def test_score_facts_get_the_split():
    facts = dict(window_titles=[dict(title="a", time="1m")])
    worksplit.add_to(facts, dict(apps={"YouTube": (118, 7)}, titles={"a": "non_work"}))
    assert facts["non_work_apps"] == [dict(app="YouTube", time="7m")]
    assert facts["window_titles"][0]["type"] == "non_work"

def test_garbled_limit_is_caught():
    assert DOUBLE_LIMIT.search("3m over the 30m limit of 33m")
    assert not DOUBLE_LIMIT.search("33m, 3m over the 30m limit.")
