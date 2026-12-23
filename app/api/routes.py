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
from app.facts.builder import build_facts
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
        return build(c, a.employee_id, a.date, q.categories(c))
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
    unknown = [x["app"] for x in r["top_activities"]["apps"] if x["category"] == "Unclassified"]
    extra = llm.insights(r["your_day"]["window_titles"], unknown)
    if extra: facts["themes"] = extra["themes"]
    written = llm.report_text(facts)
    return {"source": "model" if written else "template", "text": written or sentences(facts),
            "themes": extra["themes"] if extra else [],
            "categories": {k: v for k, v in (extra or {}).get("categories", {}).items() if k in unknown}}
