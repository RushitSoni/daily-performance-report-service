from datetime import datetime, timedelta
from app.llm import worksplit

def piece(minute, mins, title):
    start = datetime(2026, 7, 1, 9, 0) + timedelta(minutes=minute)
    return (start, start + timedelta(minutes=mins), dict(details=title, task_id=1))

PIECES = [piece(0, 10, "YouTube (web) : FastAPI course"), piece(10, 5, "YouTube (web) : movie trailer"),
          piece(15, 3, "New Tab (web) : New Tab")]

def fake(system, data, model, reject=None):
    answer = lambda t: ("non_work", "") if "movie" in t else ("work", "Blank tab." if "New Tab" in t else "")
    return [dict(id=x["id"], label=answer(x["activity"])[0], remark=answer(x["activity"])[1]) for x in data["activities"]]

def test_same_app_can_be_both(monkeypatch):
    worksplit._cache.clear()
    monkeypatch.setattr(worksplit.llm, "ask", fake)
    s = worksplit.get(worksplit.entries(PIECES, {}, "Dev"), True)
    assert (s["total_min"], s["work_min"], s["non_min"], s["unclear_min"]) == (18, 13, 5, 3)
    assert s["apps"]["YouTube"] == (10, 5)

def test_no_model_gives_no_split(monkeypatch):
    worksplit._cache.clear()
    monkeypatch.setattr(worksplit.llm, "ask", lambda *a, **k: None)
    assert worksplit.get(worksplit.entries(PIECES, {}, "Dev"), True) is None

def test_missed_id_is_work_with_remark(monkeypatch):
    worksplit._cache.clear()
    monkeypatch.setattr(worksplit.llm, "ask", lambda *a, **k: [])
    s = worksplit.get(worksplit.entries(PIECES, {}, "Dev"), True)
    assert s["work_min"] == 18 and s["remarks"][0]["remark"] == "The model gave no label."
