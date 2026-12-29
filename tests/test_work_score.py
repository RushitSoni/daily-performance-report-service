from app.metrics.report import work_score

day = lambda **k: dict(dict(scheduled=True, attendance=41.0, late=371, after_break=0), **k)

def test_work_score():
    assert work_score(day()) == 40.5
    assert work_score(day(attendance=130, late=0)) == 100
    assert work_score(day(attendance=100, late=30, after_break=75)) == 75
    assert work_score(day(scheduled=False)) is None
