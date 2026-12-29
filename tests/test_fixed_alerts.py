from app.validate.schema import Sections, checker, required_fields

def test_history_claim_names_the_period():
    ok = checker({"earlier_history": "no recorded day in the last 28 days"})
    assert ok("This is the only recorded day.")
    assert ok("This is the first recorded day in the last 28 days.") is None

def test_strengths_need_a_standout_result():
    facts = {"alerts": {"short_hours": {}}, "open_tasks": {"count": 0}, "day_result": {"standout_results": []}}
    need = required_fields(Sections, facts)
    assert not need & {"strengths", "improve", "action"} and "trend" in need

def test_closing_lists_are_always_asked_for_and_empty_ones_get_a_message(monkeypatch):
    from app.llm import client
    asked = []
    def fake(system, data, model, reject=None):
        asked.append(model.__name__)
        return {f: [] if f in ("strengths", "improve", "action") else "" for f in model.model_fields}
    monkeypatch.setattr(client, "ask", fake)
    out = client.write(Sections, {"alerts": {}, "open_tasks": {"count": 0}, "day_result": {}})
    assert "Sections_strengths" in asked and out["improve"] == ["Nothing notable for this day."]
