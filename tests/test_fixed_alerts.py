from app.validate.schema import Sections, checker, required_fields

def test_history_claim_names_the_period():
    ok = checker({"earlier_history": "no recorded day in the last 28 days"})
    assert ok("This is the only recorded day.")
    assert ok("This is the first recorded day in the last 28 days.") is None

def test_strengths_need_a_standout_result():
    facts = {"alerts": {"short_hours": {}}, "open_tasks": {"count": 0}, "day_result": {"standout_results": []}}
    need = required_fields(Sections, facts)
    assert "strengths" not in need and "short_hours" in need and "low_efficiency" not in need
