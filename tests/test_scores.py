from app.llm import scores, client

def report(scorable=True):
    return dict(scorable=scorable, min_score_min=120, score_facts={"work_time": "3h 17m"}, limits=dict(low=30), alerts=[],
                day_values={"efficiency": None}, top_activities={"apps": [{"app": "Code", "category": "Unclassified", "sec": 60}]}, key_metrics={"productivity": {"today": None}, "focus": {"today": None}})

def test_model_scores_are_used_and_kept(monkeypatch):
    reply = dict(productivity="90", productivity_reason="Work apps for 3h 17m.", focus="Not scored", focus_reason="",
                 efficiency="40", efficiency_reason="It was 999m.", categories={"Code": "Work"})
    monkeypatch.setattr(scores.llm, "ask", lambda *a, **k: dict(reply))
    scores._cache.clear()
    r = report()
    scores.apply(r, scores.get((1, "d"), r, True))
    assert r["key_metrics"]["productivity"]["today"] == 90 and r["key_metrics"]["focus"]["today"] is None
    assert r["day_values"]["efficiency"] == 40 and r["score_reasons"]["efficiency"] == ""  # invented number removed
    assert [a["type"] for a in r["alerts"]] == ["low_efficiency"]
    assert scores.get((1, "d"), r, False)["productivity"] == 90

def test_short_day_is_not_scored():
    scores._cache.clear()
    r = report(scorable=False)
    scores.apply(r, scores.get((2, "d"), r, True))
    assert r["score_reasons"]["focus"].startswith("Not scored") and not r["alerts"]

def test_alert_advice_is_removed():
    assert client.facts_only("Arrived 1h late. Confirm the reason.") == "Arrived 1h late."

def test_short_day_still_gets_app_categories(monkeypatch):
    reply = dict(productivity="90", productivity_reason="x", focus="90", focus_reason="x", efficiency="90",
                 efficiency_reason="x", categories={"Code": "Work"})
    monkeypatch.setattr(scores.llm, "ask", lambda *a, **k: dict(reply))
    scores._cache.clear()
    r = report(scorable=False)
    scores.apply(r, scores.get((3, "d"), r, True))
    assert r["top_activities"]["apps"][0]["category"] == "Work" and r["key_metrics"]["focus"]["today"] is None
