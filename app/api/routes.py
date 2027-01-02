import logging
from datetime import date, datetime, timezone
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from app import config
from app.data import queries as q
from app.metrics import breaks as br
from app.facts.builder import (alerts_input, closing_input, hours_input, day_facts, idle_pattern, metric_rows, overview_facts,
                                rank_summary)
from app.llm import client as llm, usage, worksplit
from app.metrics import scores
from app.metrics.report import build
from app.validate.schema import BreakTips, Day, Hours, Overview, Sections

router = APIRouter()
_engine = None

class Seen(BaseModel):
    level: str
    title: str
    message: str

class Ask(BaseModel):
    employee_id: int
    date: date
    alerts: list[Seen] = []  # the extra alerts from the "alerts" request

def db(fn):
    global _engine
    try:
        _engine = _engine or create_engine(config.DB_URL, pool_pre_ping=True)
        with _engine.connect() as c: return fn(c)
    except SQLAlchemyError:
        logging.exception("database error")
        raise HTTPException(503, "Database error. Check DB_URL and the database server.")

def figures(a: Ask, ask_model=False):
    def run(c):
        q.member(c, a.employee_id)
        r = build(c, a.employee_id, a.date)
        r["tenant"] = config.TENANT
        if r["status"] == "ok":
            r["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            r["idle"]["pattern"] = idle_pattern(r["idle"]["blocks"])
        return r
    try: r = db(run)
    except IndexError: raise HTTPException(404, "Employee not found.")
    if r["status"] == "ok":  # outside db(): the model call must not hold a connection
        # Labels come first. Scores are calculated from them on every request, so a changed setting applies at once.
        split = worksplit.get(r.pop("activity_entries"), ask_model)
        scores.apply(r, scores.compute(r.pop("score_input"), split, ask_model))
        if split: split.pop("by_key")  # used for the scores only, and not sent to the page
        worksplit.apply(r, split)
        r["rank_summary"] = rank_summary(r, config.WORK_TARGET)
        r["metric_rows"] = metric_rows(r, config.TARGETS)
    return r

@router.get("/")
def page(): return FileResponse(Path(__file__).parents[1] / "templates" / "report.html")

@router.get("/employees")
def employees(): return db(q.employees)

@router.get("/employees/{user}/dates")
def dates(user: int): return db(lambda c: q.dates(c, user))

@router.post("/reports")
def reports(a: Ask):
    with usage.track("figures", (a.employee_id, a.date)): return figures(a)  # no model call, so it shows at once

@router.post("/reports/scores")
def report_scores(a: Ask):
    """The same figures after the model has labelled any new activity, with the scores."""
    with usage.track("scores", (a.employee_id, a.date)): return figures(a, ask_model=True)

@router.post("/reports/text/{group}")
def text(group: str, a: Ask):
    """AI text for one part of the page. All sentences come from the model."""
    if group not in ("overview", "apps", "day", "break", "alerts", "closing"): raise HTTPException(404, "Unknown text group.")
    with usage.track(group, (a.employee_id, a.date)): return ai_text(group, a)

def ai_text(group: str, a: Ask):
    r = figures(a)
    if r["status"] != "ok": return {"text": {}}
    if group == "apps":
        extra = llm.insights(r["your_day"]["window_titles"])
        return {"themes": extra["themes"] if extra else []}
    if group == "break":
        tips = r["break_tips"]
        if not tips or not tips["slots"]: return {"text": {}}
        ai = llm.write(BreakTips, br.facts(r["employee"], tips))
        out = dict.fromkeys(ai)
        for s in tips["slots"]:
            tip, why = ai[f"{s['kind']}_tip"], ai[f"{s['kind']}_why"]
            # Use the model's words only when they keep the time that the code chose.
            if tip and why and s["time"] in tip:
                out.update({f"{s['kind']}_tip": tip, f"{s['kind']}_why": why})
        return {"text": out}
    if group == "alerts":
        messages, extra = llm.alerts(alerts_input(r))
        return {"text": messages, "alerts": extra}
    if group == "overview": return {"text": llm.write(Overview, overview_facts(r, config.TARGETS))}
    if group == "day": return {"text": llm.write(Day, day_facts(r))}
    return {"text": {**llm.write(Hours, hours_input(r)), **llm.write(Sections, closing_input(r, a.alerts))}}
