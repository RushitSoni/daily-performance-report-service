from app.validate.schema import trimmed, numbers_ok

FACTS = {"arrival": "10:01", "leaving": "22:18", "active": "6h 12m", "share": "12%", "minutes_late_today": 91}

def test_keeps_the_good_sentences():
    text = "Work ran from 10:01 to 22:18. The day spanned 12h 17m. Active time was 6h 12m."
    assert trimmed(text, FACTS) == "Work ran from 10:01 to 22:18. Active time was 6h 12m."
    assert trimmed(["It was 99%.", "Share was 12%."], FACTS) == ["Share was 12%."]
    assert trimmed("It was 99%.", FACTS) is None

def test_type_must_match():
    ok = lambda t: numbers_ok({"a": t}, FACTS)
    assert ok("91 minutes late, active 6 hours and 12 minutes, arrived 10:01 AM")
    assert not ok("12 days") and not ok("12 hours") and not ok("6h 13m")
