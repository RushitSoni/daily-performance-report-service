from app.llm import client

FACTS = dict(day_result=dict(active="3h 2m", breaks_taken="none"), already_raised=dict(late_start=dict(value="48m")))
def alert(level, title="Open tasks", message="Active 3h 2m."): return dict(level=level, title=title, message=message)

def run(monkeypatch, answer):
    monkeypatch.setattr(client, "ask", lambda *a, **k: answer)
    return client.alerts(FACTS)

def test_all_extra_alerts_are_kept_and_sorted(monkeypatch):
    out = run(monkeypatch, dict(alerts=[alert("Low")] * 5 + [alert("High")]))
    assert len(out) == 6 and out[0]["level"] == "High"

def test_invented_figures_and_repeats_are_dropped(monkeypatch):
    out = run(monkeypatch, dict(alerts=[alert("High", message="Active 9h 9m."), alert("High", title="Late arrival"),
                                        alert("Low")]))
    assert [a["level"] for a in out] == ["Low"]

def test_no_answer_adds_nothing(monkeypatch):
    assert run(monkeypatch, None) == []

def test_a_shortfall_explained_by_lateness_is_not_raised_again(monkeypatch):
    extra = dict(alerts=[alert("High", title="Attendance goal missed"), alert("Low")])
    extra["alerts"][1]["title"] = "Tasks without dates"
    assert [a["title"] for a in run(monkeypatch, extra)] == ["Tasks without dates"]
