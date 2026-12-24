import json, re
from pydantic import BaseModel

class Insights(BaseModel):
    themes: list[str]
    categories: dict[str, str]

class Overview(BaseModel):
    executive_summary: list[str]
    metrics_headline: str
    metrics_note: str
    progress_note: str
    rank_headline: str
    rank_note: str

class Day(BaseModel):
    day_headline: str
    day_note: str
    activities_headline: str
    activities_note: str
    apps_headline: str
    apps_note: str
    idle_summary: str
    idle_headline: str
    idle_note: str

class BreakTips(BaseModel):
    lunch_tip: str
    lunch_why: str
    tea_tip: str
    tea_why: str

class Sections(BaseModel):
    hours_headline: str
    hours_note: str
    tasks_headline: str
    tasks_note: str
    late_start: str
    idle_after_break: str
    low_hours: str
    strengths: list[str]
    improve: list[str]
    action: list[str]
    trend: str

BANNED = re.compile(r"\b(continuous(ly)?|uninterrupted|exceptional(ly)?|critical(ly)?|risks?)\b", re.I)

def required_fields(model, facts: dict) -> set:
    """Fields that must not be empty for these facts."""
    need = set(model.model_fields)
    if model is Overview and not facts["rank"]: need -= {"rank_headline", "rank_note"}
    if model is BreakTips:
        need = {f"{k}_{x}" for k in ("lunch", "tea") if facts[k] for x in ("tip", "why")}
    if model is Sections:
        need -= {"late_start", "idle_after_break", "low_hours"} - set(facts["alerts"])
        if not facts["tasks"]: need -= {"tasks_note"}
    return need

def bad_fields(out: dict, facts: dict, model) -> set:
    """Fields that are empty when needed, use a banned word or hold a number not in the facts."""
    required = required_fields(model, facts)
    # Task titles are the user's own words, so they are not checked.
    names = [t["task"] for t in facts.get("tasks", []) + [facts.get("main_task") or {"task": None}] if t["task"]]
    def clean(v):
        text = " ".join(v) if isinstance(v, list) else v
        for n in names: text = text.replace(n, "")
        return text
    return {k for k, v in out.items()
            if (k in required and not v) or BANNED.search(clean(v))
            or not numbers_ok({k: clean(v)}, facts)}

def numbers_ok(out: dict, facts: dict) -> bool:
    nums = lambda x: set(re.findall(r"\d+(?:\.\d+)?", json.dumps(x, default=str)))
    return nums(list(out.values())) <= nums(facts)
