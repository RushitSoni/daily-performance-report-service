import json, re
from pydantic import BaseModel
from app.validate.numbers import keep_good, wrong_numbers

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

# Claims that can be checked against the facts. Each returns a reason, or None.
SAME = re.compile(r"\b(match(es|ed|ing)?|same as|equal to|in line with|unchanged)\b", re.I)
QTY = re.compile(r"\d+h(?: \d+m)?|\d+m\b|\d+(?:\.\d+)?%")
THAN = re.compile(r"\b(higher|more|longer|greater|above|lower|less|shorter|fewer|below) than\b", re.I)
UP = {"higher", "more", "longer", "greater", "above"}
ROW = re.compile(r"(\d+)(?:st|nd|rd|th)?(?: \w+){0,2}? (?:days? in a row|consecutive|straight)", re.I)
BLAME = re.compile(r"\b(break|lunch|tea)\b[^.]*\b(explains?|accounts? for|reason)\b|"
                   r"\b(because of|due to|explained by)\b[^.]*\b(break|lunch|tea)\b", re.I)
NEGATED = re.compile(r"\b(not|no|neither|cannot)\b|n't", re.I)

def amount(q):
    if q.endswith("%"): return float(q[:-1])
    return sum(int(n) * (60 if unit == "h" else 1) for n, unit in re.findall(r"(\d+)([hm])", q))

def false_claim(text: str, facts: dict):
    lateness = facts.get("lateness") or {}
    streak = lateness.get("recorded_days_late_in_a_row")
    for s in re.split(r"(?<=[.!?])\s+", text):
        if SAME.search(s) and not NEGATED.search(s) and len({amount(q) for q in QTY.findall(s)}) > 1:
            return "it calls two different figures the same"
        for m in THAN.finditer(s):
            # "4h 1m higher than" states a difference, so there is nothing to compare.
            if re.search(f"(?:{QTY.pattern}) $", s[:m.start()]): continue
            a, b = QTY.findall(s[:m.start()]), QTY.findall(s[m.end():])
            if not a or not b or a[-1].endswith("%") != b[0].endswith("%"): continue
            x, y = amount(a[-1]), amount(b[0])
            if x == y or (x > y) != (m[1].lower() in UP):
                return f"{a[-1]} is not {m[1].lower()} than {b[0]}"
        if streak is not None:
            for n in ROW.findall(s):
                if int(n) != streak: return f"the late days in a row are {streak}, not {n}"
        if facts.get("breaks_explain_low_hours") is False and BLAME.search(s) and not NEGATED.search(s):
            return "breaks do not explain the low hours"
    if facts.get("today_position") == "last" and re.search(r"\b(high|top|strong) (position|rank)", text, re.I):
        return "the position today is last"
    if facts.get("tasks_overdue_undated_or_due_within_7_days") == 0 and re.search(r"\bno (open|pending) tasks\b", text, re.I):
        return "only tasks overdue, undated or due within 7 days were checked"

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

def checker(facts: dict):
    """Returns a function that gives the reason a text fails, or None."""
    # Task titles are the user's own words, so they are not checked.
    names = [t["task"] for t in facts.get("tasks", []) + [facts.get("main_task") or {"task": None}] if t["task"]]
    def reason(text):
        for n in names: text = text.replace(n, "")
        if BANNED.search(text): return "it uses a banned word"
        if wrong := wrong_numbers(text, facts):
            return f"these numbers are not in the facts: {', '.join(wrong)}"
        return false_claim(text, facts)
    return reason

def problems(out: dict, facts: dict, model) -> dict:
    """{field: reason} for each field that has something wrong."""
    required, reason = required_fields(model, facts), checker(facts)
    found = {}
    for k, v in out.items():
        if k in required and not v: found[k] = "it is empty"
        elif why := reason(" ".join(v) if isinstance(v, list) else v): found[k] = why
    return found

def bad_fields(out: dict, facts: dict, model) -> set:
    return set(problems(out, facts, model))

def trimmed(value, facts: dict):
    """The value without its failing sentences, or None if none passes."""
    return keep_good(value, checker(facts))

def numbers_ok(out: dict, facts: dict) -> bool:
    text = " ".join(" ".join(v) if isinstance(v, list) else str(v) for v in out.values())
    return not wrong_numbers(text, facts)
