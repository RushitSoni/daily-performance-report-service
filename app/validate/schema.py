import json, re
from pydantic import BaseModel

class Insights(BaseModel):
    themes: list[str]
    categories: dict[str, str]

class Report(BaseModel):
    summary: str
    metrics_note: str
    progress_note: str
    rank_note: str
    day_note: str
    apps_note: str
    activities_note: str
    idle_note: str
    hours_note: str
    alerts_note: str
    tasks_note: str
    break_tip: str
    strengths: str
    improve: str
    action: str

def numbers_ok(out: dict, facts: dict) -> bool:
    nums = lambda x: set(re.findall(r"\d+(?:\.\d+)?", json.dumps(x, default=str)))
    return nums(list(out.values())) <= nums(facts)
