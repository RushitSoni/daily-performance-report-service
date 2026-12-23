from app.facts.builder import compared
from app.validate.schema import Day, Overview, Sections, bad_fields, required_fields

FACTS = dict(alerts=dict(late_start=dict(value="29m")), tasks=[], active="2h 38m")

def out(**change):
    base = dict(hours_headline="a", hours_note="a", tasks_headline="a", tasks_note="", late_start="Late by 29m.",
                idle_after_break="", low_hours="", strengths=["a"], improve=["a"], action=["a"], trend="a")
    return dict(base, **change)

def test_good_answer_passes():
    assert bad_fields(out(), FACTS, Sections) == set()

def test_bad_fields_are_found():
    answer = out(late_start="", trend="Active for 9h.", strengths=["An exceptional day."])
    assert bad_fields(answer, FACTS, Sections) == {"late_start", "trend", "strengths"}

def test_compared_uses_time_for_a_tiny_base():
    assert compared(158, 4) == "2h 34m higher"
    assert compared(487, 497) == "2% lower"

def test_optional_fields():
    assert "rank_note" not in required_fields(Overview, dict(rank=None))
    assert "break_tip" not in required_fields(Day, dict(break_tip_hour=None))
