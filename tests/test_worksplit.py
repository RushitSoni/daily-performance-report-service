from datetime import datetime, timedelta
from app.llm import worksplit

def piece(minute, mins, title):
    start = datetime(2026, 7, 1, 9, 0) + timedelta(minutes=minute)
    return (start, start + timedelta(minutes=mins), dict(details=title, task_id=1))

PIECES = [piece(0, 10, "YouTube (web) : FastAPI course"), piece(10, 5, "YouTube (web) : movie trailer"),
          piece(15, 3, "New Tab (web) : New Tab")]

def fake(system, data, model, reject=None):
    answer = lambda t: "non_work" if "movie" in t else "work"
    return [dict(id=x["id"], label=answer(x["activity"])) for x in data["activities"]]

def test_same_app_can_be_both(monkeypatch):
    worksplit._cache.clear()
    monkeypatch.setattr(worksplit.llm, "ask", fake)
    s = worksplit.get(worksplit.entries(PIECES, {}, "Dev"), True)
    assert (s["total_min"], s["work_min"], s["non_min"]) == (18, 13, 5)
    assert s["non_work"] == [dict(title="YouTube (web) : movie trailer", time="5m")]
    assert s["apps"]["YouTube"] == (10, 5)

def test_no_model_gives_no_split(monkeypatch):
    worksplit._cache.clear()
    monkeypatch.setattr(worksplit.llm, "ask", lambda *a, **k: None)
    assert worksplit.get(worksplit.entries(PIECES, {}, "Dev"), True) is None

def test_missed_id_is_work(monkeypatch):
    worksplit._cache.clear()
    monkeypatch.setattr(worksplit.llm, "ask", lambda *a, **k: [])
    s = worksplit.get(worksplit.entries(PIECES, {}, "Dev"), True)
    assert s["work_min"] == 18 and s["non_work"] == []

def test_an_empty_tab_is_work_without_asking(monkeypatch):
    worksplit._cache.clear()
    monkeypatch.setattr(worksplit.llm, "ask", lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked")))
    s = worksplit.get(worksplit.entries([piece(0, 2, "New Tab (web) : New Tab - Google Chrome")], {}, "Dev"), True)
    assert (s["work_min"], s["non_min"]) == (2, 0)
