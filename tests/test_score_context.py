from datetime import datetime, timedelta
import pytest
from app.llm import scores

def test_any_whole_number_is_allowed_and_out_of_range_is_not():
    base = dict(productivity_reason="", focus=0, focus_reason="", efficiency="Not scored", efficiency_reason="", categories={})
    assert scores.Scores(productivity=87, **base).productivity == 87
    with pytest.raises(ValueError): scores.Scores(productivity=101, **base)

def test_new_context_is_counted():
    start = datetime(2026, 6, 5, 10)
    row = dict(details="Code (app) : x", seconds=120, kb=100, clicks=10, scrolls=4, mic=1, cam=0,
               mic_app="Google Meet", activity_note="Client meeting", suspicious=1, flags="bot_streak")
    out = scores.context([(start, start + timedelta(seconds=60), row)])
    assert out["input_counts"] == dict(keyboard=50, mouse_clicks=5, scrolls=2)
    assert out["mic_time"] == out["flagged_time"] == "1m" and out["camera_time"] == "0m"
