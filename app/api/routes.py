import logging
from datetime import date
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from app import config
from app.data import queries as q
from app.facts.builder import (build_facts, metric_rows, metric_verdict, progress_line,
                                rank_summary, summary_lines,
                                activities_line, day_line, drop_repeats,
                                ai_line, ai_only, against_usual, classify, idle_line, idle_pattern)
from app.fallback.templates import sentences
from app.llm import client as llm
from app.metrics.report import build

router = APIRouter()
_engine = None

class Ask(BaseModel):
    employee_id: int
    date: date

def db(fn):
    global _engine
    try:
        _engine = _engine or create_engine(config.DB_URL, pool_pre_ping=True)
        with _engine.connect() as c: return fn(c)
    except SQLAlchemyError:
        logging.exception("database error")
        raise HTTPException(503, "Database error. Check DB_URL, the server and sql/report_service.sql.")

def figures(a: Ask):
    def run(c):
        q.member(c, a.employee_id)
        r = build(c, a.employee_id, a.date, q.categories(c))
        r["tenant"] = config.TENANT
        if r["status"] == "ok":
            r["summary_lines"] = summary_lines(r)
            r["rank_summary"] = rank_summary(r, config.TARGETS["productivity"])
            r["metric_rows"] = metric_rows(r, config.TARGETS)
            r["metric_verdict"] = metric_verdict(r["metric_rows"])
            r["day_line"] = day_line(r)
            r["activities_line"] = activities_line(r)
            r["ai_line"] = ai_line(r)
            r["idle_line"] = idle_line(r)
            r["idle"]["pattern"] = idle_pattern(r["idle"]["blocks"])
        return r
    try: return db(run)
    except IndexError: raise HTTPException(404, "Employee not found.")

@router.get("/")
def page(): return FileResponse(Path(__file__).parents[1] / "templates" / "report.html")

@router.get("/employees")
def employees(): return db(q.employees)

@router.get("/employees/{user}/dates")
def dates(user: int): return db(lambda c: q.dates(c, user))

@router.post("/reports")
def reports(a: Ask): return figures(a)

@router.post("/reports/text")
def text(a: Ask):
    r = figures(a)
    if r["status"] != "ok": return {"source": "none"}
    apps = r["top_activities"]["apps"]
    unknown = [x["app"] for x in apps if x["category"] == "Unclassified"]
    extra = llm.insights(r["your_day"]["window_titles"], unknown)
    chosen, totals = classify(apps, extra["categories"] if extra else {})
    facts = build_facts(r)
    facts["already_stated"] = r["summary_lines"]
    facts["metric_table"] = [{x: m[x] for x in ("name", "today", "avg", "target", "gap", "trend")} for m in r["metric_rows"]]
    facts["metric_verdict"] = r["metric_verdict"]
    facts["progress"] = {"week": r["progress"]["week"], "month_summary": progress_line(r)}
    facts["day_line"] = r["day_line"]
    facts["activities_line"] = r["activities_line"]
    if extra: facts["themes"] = extra["themes"]
    if r["rank"]: facts["rank"] = dict(r["rank"], verdict=r["rank_summary"]["verdict"])
    written = llm.report_text(facts)
    if written:
        said = r["summary_lines"]
        for field, line in (("summary", None), ("day_note", r["day_line"]), ("activities_note", r["activities_line"])):
            written[field] = drop_repeats(written[field], said + [line] if line else said)
    tools, ai = r["ai_usage"]["tools"], r["ai_usage"]
    notes = dict(apps_note=against_usual("AI use", ai["total_min"], ai["avg_min"]) if tools else "",
                 idle_note=against_usual("Idle after break", r["idle"]["after_break_min"], r["averages"]["after_break"]))
    if written:
        others = [x["app"] for x in apps if not any(t.lower() in x["app"].lower() for t in tools)]
        written["apps_note"] = ai_only(written["apps_note"], tools, others) if tools else ""
        for field in notes:
            line = r["ai_line" if field == "apps_note" else "idle_line"]
            written[field] = drop_repeats(written[field], [line]) or notes[field]
    fallback = dict(sentences(facts), progress_note=progress_line(r), **notes)
    return {"source": "model" if written else "template", "text": written or fallback,
            "themes": extra["themes"] if extra else [],
            "categories": chosen, "category_totals": totals}
