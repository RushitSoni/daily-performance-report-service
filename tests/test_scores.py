from datetime import date, datetime, time, timedelta
import json
import pytest
from app import config
from app.llm import client, labels, worksplit
from app.metrics import scores
from app.metrics.report import by_shift_day, day_figures, pieces
from app.metrics.schedule import Calendar

DAY = date(2026, 7, 1)
HOURS = (timedelta(hours=10), timedelta(hours=19))
TITLE = "Visual Studio Code (app) : api.py"

def at(minute): return datetime.combine(DAY, time(10)) + timedelta(minutes=minute)

def row(minute, title=TITLE, inputs=50, mic=0, cam=0, task=1, suspicious=0, seconds=60):
    return dict(date=DAY, time=at(minute), endTime=None, seconds=seconds, task_id=task, details=title, mic=mic, cam=cam,
                inputs=inputs, kb=inputs, clicks=0, scrolls=0, has_input=1, suspicious=suspicious)

def run(rows, tasks=None, label=None, meeting_max=20, idle=2, log=()):
    """Day figures and scores. label(title) -> 'work' or 'non_work'."""
    f = day_figures(rows, *HOURS, idle, None, meeting_max)
    names = tasks or {}
    task = lambda r: worksplit.task_label(names.get(r["task_id"], {}).get("project_name"), names.get(r["task_id"], {}).get("task_title"))
    by_key = {(task(r), r["details"]): dict(label=(label or (lambda t: "work"))(r["details"]),
                                                       type="coding", review=False) for _, _, r in f["pieces"]}
    data = dict(figures=f, tasks=tasks or {}, scheduled=True, scorable=True, label=None, short_note="", flags=list(log))
    return f, scores.compute(data, dict(by_key=by_key, review_min=0), False)

def test_a_steady_full_day_scores_high():
    f, s = run([row(m) for m in range(0, 240)])
    assert (s["productivity"], s["focus"], s["efficiency"]) == (100, 100, 100)

def test_idle_time_setting_decides_what_a_gap_is():
    rows = [row(m) for m in range(0, 400) if m % 10 not in (5, 6, 7)]
    assert len(run(rows, idle=2)[0]["gaps"]) > 30 and not run(rows, idle=10)[0]["gaps"]
    assert run(rows, idle=2)[1]["focus"] < run(rows, idle=10)[1]["focus"]

def test_meeting_limit_comes_from_the_setting():
    rows = [row(0)] + [row(m, "Meet (web) : Meet", inputs=0, mic=1) for m in range(1, 61)] + [row(61)]
    active = lambda limit: len(pieces(rows, limit, 2))
    assert (active(20), active(45), active(None)) == (22, 47, 62)

def test_input_during_a_call_restarts_the_limit():
    rows = [row(m, "Meet (web) : Meet", inputs=int(m == 15), mic=1) for m in range(40)]
    assert len(pieces(rows, 20, 2)) == 36  # 15 quiet, 1 with input, then 20 more

def test_idle_row_with_a_call_is_a_meeting():
    idle = "Idle (app) : Idle"
    assert len(pieces([row(0), row(1, idle, 0, mic=1)], 20, 2)) == 2
    assert len(pieces([row(0), row(1, idle, 0)], 20, 2)) == 1
    assert labels.rule(idle) == ("work", "meeting")

def test_non_work_over_five_minutes_ends_a_deep_session():
    title = "YouTube (web) : trailer"
    rows = [row(m, title if 100 <= m < 110 else TITLE) for m in range(200)]
    label = lambda t: "non_work" if t == title else "work"
    assert run(rows, label=label)[1]["reasons"]["focus"].split(". ")[1].startswith("0% of work")
    short = [row(m, title if 100 <= m < 104 else TITLE) for m in range(200)]
    assert "100% of work" in run(short, label=label)[1]["reasons"]["focus"]

def test_flagged_input_lowers_activity_once_and_cleared_does_not():
    rows = [row(m, suspicious=int(m < 60)) for m in range(120)]
    block = lambda status: dict(day=datetime.combine(DAY, time()), block_start=timedelta(hours=10),
                                block_end=timedelta(hours=11), duration_minutes=60, status=status)
    assert run(rows)[1]["efficiency"] == 50
    assert run(rows, log=[block("flagged")])[1]["efficiency"] == 50
    assert run(rows, log=[block("cleared")])[1]["efficiency"] == 100

def test_empty_input_fields_give_no_activity_score():
    rows = [dict(row(m), has_input=0, inputs=0, kb=0) for m in range(120)]
    assert run(rows)[1]["efficiency"] is None

def test_imported_summary_rows_have_no_focus_or_activity():
    s = run([row(0, seconds=8 * 3600)])[1]
    assert s["focus"] is None and s["efficiency"] is None and s["productivity"] == 100

def test_missing_part_shares_its_weight():
    assert scores.weighted(dict(work_share=80, task_match=None), config.PRODUCTIVITY_WEIGHTS) == 80
    assert scores.weighted(dict(work_share=None, task_match=None), config.PRODUCTIVITY_WEIGHTS) is None

def test_placeholder_task_text_is_not_compared():
    assert scores.task_text(dict(task_title="Test TestTestTest", description="Test", project_name="Other")) is None
    assert scores.task_text(dict(task_title="testing task", description="", project_name="Spaculus Web Tracker")) is None
    assert scores.task_text(dict(task_title="Fix invoice export", description="", project_name="Billing"))

def test_task_match_needs_embeddings(monkeypatch):
    tasks = {1: dict(task_title="Fix invoice export", project_name="Billing", description="")}
    rows = [row(m, "Notepad (app) : invoice export notes") for m in range(10)]
    assert "Task match no data" in run(rows, tasks)[1]["reasons"]["productivity"]
    monkeypatch.setattr(labels, "vectors", lambda texts, ask=True: {t: [1.0, 0.0] for t in texts})
    assert "Task match 100" in run(rows, tasks)[1]["reasons"]["productivity"]

def test_day_off_and_unlabelled_day_are_not_scored():
    base = dict(figures={}, tasks={}, scorable=True, label="Leave", short_note="", flags=[])
    assert scores.compute(dict(base, scheduled=False), None, False)["productivity"] is None
    assert scores.compute(dict(base, scheduled=True), None, False)["focus"] is None

SETTINGS = dict(start_time=HOURS[0], end_time=HOURS[1], work_schedule=json.dumps({}))

@pytest.mark.parametrize("duration,share,label", [("half_day", 0.5, "Half Day Leave"),
                                                  ("full_day", 0.0, "Leave"), ("first_half", 0.5, "Half Day Leave")])
def test_leave_share(duration, share, label):
    leave = dict(employee_id=1, leave_from=DAY, leave_to=DAY, duration=duration, start_time=None, end_time=None)
    plan = Calendar(SETTINGS, leaves=[leave]).plan(1, DAY)
    assert (plan["share"], plan["label"]) == (share, label)

def test_night_shift_is_one_day():
    night = lambda d: dict(parts=[(timedelta(hours=22), timedelta(hours=30))] if d == DAY else [HOURS])
    after = DAY + timedelta(days=1)
    rows = [dict(date=DAY, time=datetime.combine(DAY, time(22))),
            dict(date=after, time=datetime.combine(after, time(5))),
            dict(date=after, time=datetime.combine(after, time(11)))]
    out = by_shift_day(rows, night, after)
    assert (len(out[DAY]), len(out[after])) == (2, 1)

# ---- Classification ----------------------------------------------------------
@pytest.mark.parametrize("name", ["test_set", "edge_cases", "flagged_samples"])
def test_rules_match_every_hand_label(name):
    rows = json.load(open(f"scripts/{name}.json", encoding="utf-8"))
    assert [r["activity"] for r in rows if labels.rule(r["activity"]) not in (None, ("work", "other"),
            ("work", "coding"), ("work", "chat_docs"))] == []
    assert [r["activity"] for r in rows if labels.rule(r["activity"]) and r["expected"] != "work"] == []

def item(title, department="PHP"):
    return dict(key=(department, "No task selected", title), before="", after="", note="", product="", sec=60, app="x")

def answer(label="work", sure=True):
    return lambda system, data, model, reject=None: [dict(id=x["id"], label=label, type="reading", sure=sure)
                                                     for x in data["activities"]]

def test_model_label_is_saved_and_reused(monkeypatch):
    x = item("YouTube (web) : Python tutorial - Google Chrome")
    monkeypatch.setattr(client, "ask", answer("work"))
    assert labels.resolve([x], True)[x["key"]]["source"] == "model"
    worksplit._cache.clear()
    assert labels.resolve([item("(3) YouTube (web) : Python  tutorial - Brave")], False)
    assert labels.resolve([item("YouTube (web) : Python tutorial", "HR")], False) is None

def test_correction_wins_over_rule_and_model():
    x = item(TITLE)
    labels.save("PHP", TITLE, "non_work", "coding", "human")
    assert labels.resolve([x], False)[x["key"]] == dict(label="non_work", type="coding", source="correction", review=False)
    labels.forget("PHP", TITLE)
    assert labels.resolve([x], False)[x["key"]]["source"] == "rule"

def test_unsure_is_work_with_a_review_flag(monkeypatch):
    monkeypatch.setattr(client, "ask", answer("non_work", sure=False))
    x = item("Something (web) : unclear")
    assert labels.resolve([x], True)[x["key"]] == dict(label="work", type="reading", source="model", review=True)

def test_near_match_needs_both_similarities(monkeypatch):
    saved = labels.normalise("YouTube (web) : complete python tutorial for beginners part one")
    known = {saved: ("work", "reading", "model", False)}
    same = lambda texts, ask=True: {t: [1.0, 0.0] for t in texts}
    different = lambda texts, ask=True: {t: ([1.0, 0.0] if t == saved else [0.0, 1.0]) for t in texts}
    title = "YouTube (web) : complete python tutorial for beginners part one!"
    monkeypatch.setattr(labels, "vectors", same)
    assert labels.near(title, known) == known[saved]
    assert labels.near("YouTube (web) : python song", known) is None  # keywords differ
    monkeypatch.setattr(labels, "vectors", different)
    assert labels.near(title + " x", {saved: known[saved]}) is None   # meaning differs
