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
                                rank_summary, summary_lines)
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
    facts = build_facts(r)
    facts["already_stated"] = r["summary_lines"]
    facts["metric_table"] = [{x: m[x] for x in ("name", "today", "avg", "target", "gap", "trend")} for m in r["metric_rows"]]
    facts["metric_verdict"] = r["metric_verdict"]
    facts["progress"] = {"week": r["progress"]["week"], "month_summary": progress_line(r)}
    unknown = [x["app"] for x in r["top_activities"]["apps"] if x["category"] == "Unclassified"]
    extra = llm.insights(r["your_day"]["window_titles"], unknown)
    if extra: facts["themes"] = extra["themes"]
    written = llm.report_text(facts)
    if r["rank"]: facts["rank"] = dict(r["rank"], verdict=r["rank_summary"]["verdict"])
    fallback = dict(sentences(facts), progress_note=progress_line(r))
    return {"source": "model" if written else "template", "text": written or fallback,
            "themes": extra["themes"] if extra else [],
            "categories": {k: v for k, v in (extra or {}).get("categories", {}).items() if k in unknown}}
