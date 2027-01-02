import json, re
from typing import Literal
from pydantic import BaseModel
from app.validate.numbers import keep_good, wrong_numbers

class Insights(BaseModel):
    themes: list[str]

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

class Alert(BaseModel):
    type: str
    level: Literal["High", "Medium", "Low"]
    title: str
    message: str

class Alerts(BaseModel):
    alerts: list[Alert]

class BreakTips(BaseModel):
    lunch_tip: str
    lunch_why: str
    tea_tip: str
    tea_why: str

class Hours(BaseModel):
    hours_headline: str
    hours_note: str

ALERT_TYPES = ("late_start", "idle_outside_breaks", "low_hours", "short_hours", "early_leave",
               "low_productivity", "low_efficiency", "overdue_tasks", "undated_tasks")

class Sections(BaseModel):
    tasks_headline: str
    tasks_note: str
    strengths: list[str]
    improve: list[str]
    action: list[str]
    trend: str

CLOSING_LISTS = ("strengths", "improve", "action")

# Claims that can be checked against the facts. Each returns a reason, or None.
SAME = re.compile(r"\b(match(es|ed|ing)?|same as|equal to|in line with|unchanged)\b", re.I)
QTY = re.compile(r"\d+h(?: \d+m)?|\d+m\b|\d+(?:\.\d+)?%")
THAN = re.compile(r"\b(higher|more|longer|greater|above|lower|less|shorter|fewer|below) than\b", re.I)
UP = {"higher", "more", "longer", "greater", "above"}
ROW = re.compile(r"(\d+)(?:st|nd|rd|th)?(?: \w+){0,2}? (?:days? in a row|consecutive|straight)", re.I)
BLAME = re.compile(r"\b(break|lunch|tea)\b[^.]*\b(explains?|accounts? for|reason)\b|"
                   r"\b(because of|due to|explained by)\b[^.]*\b(break|lunch|tea)\b", re.I)
AROUND_BREAK = re.compile(r"\b(after|during|before|since)\s+(the\s+|a\s+|their\s+|his\s+|her\s+)?(breaks?|lunch|tea)\b", re.I)
NEGATED = re.compile(r"\b(not|no|neither|cannot)\b|n't", re.I)

# "The shift began at X and ended at Y": both must be the planned times, not arrival and leaving.
SHIFT_START = re.compile(r"\bshift (?:began|started|ran from|was from)(?: at)? (\d{1,2}:\d{2})"
                         r"(?:(?: and (?:ended|finished)(?: at)?| to| until) (\d{1,2}:\d{2}))?", re.I)
SHIFT_END = re.compile(r"\bshift (?:ended|finished)(?: at)? (\d{1,2}:\d{2})", re.I)
AI_UNUSED = re.compile(r"\bno AI tools? (?:was|were) used\b|\bdid not use (?:any )?AI\b", re.I)

def wrong_shift(s: str, facts: dict) -> bool:
    day = facts.get("day_result") or facts
    if "planned_start" not in day and "arrived" not in day: return False
    start, end = day.get("planned_start"), day.get("planned_end")
    return any(m[1] != start or (m[2] and m[2] != end) for m in SHIFT_START.finditer(s)) \
        or any(m[1] != end for m in SHIFT_END.finditer(s))

# How each judged measure is named in a sentence.
SAID = {"Active Time": r"active (time|hours)", "Attendance": r"attendance", "Arrival": r"arrival",
        "Late": r"late (arrival|start)", "Leaving": r"leaving", "Idle Outside Breaks": r"idle outside breaks",
        "Idle Time": r"idle time", "Productivity": r"productivity", "Focus": r"focus(?! on)",
        "Activity Score": r"activity score"}
ALL_MET = re.compile(r"\ball (the )?other (metrics|measures|goals|targets)\b[^.,]*\b(met|on target)\b", re.I)
IDLE_DURING = re.compile(r"\bidle\b[^.]*\bduring (a |the |their )?(tea|lunch)\b", re.I)
BREAK_SPAN = re.compile(r"\b(lunch|tea)(?: break)? from (\d{1,2}:\d{2}) to (\d{1,2}:\d{2})", re.I)
DIFF = re.compile(r"(\d+h(?: \d+m)?|\d+m) (higher|lower|more|less) than", re.I)

def measures_of(facts: dict) -> list:
    return facts.get("measures") or facts.get("day_result", {}).get("measures") or []

def named(text: str, names) -> list:
    text = re.sub(r"idle (time )?outside (of )?(scheduled )?breaks", "idle outside breaks", text, flags=re.I)
    return [n for n in names if n in SAID and re.search(rf"\b{SAID[n]}\b", text, re.I)]

def met_named(text: str, facts: dict) -> list:
    """Measures the text names that met their goal."""
    return named(text, [m["name"] for m in measures_of(facts) if m.get("result") == "goal met"])

def wrong_break(s: str, facts: dict):
    if IDLE_DURING.search(s): return "that idle time was beyond the break allowance, not during the break"
    taken = facts.get("breaks_taken") or facts.get("day_result", {}).get("breaks_taken")
    if not isinstance(taken, list): return None
    spans = {(b["type"], b["break_from"], b["break_to"]) for b in taken if "break_from" in b}
    if spans and any((m[1].lower(), m[2], m[3]) not in spans for m in BREAK_SPAN.finditer(s)):
        return "a break runs only from break_from to break_to"

def wrong_idle_change(s: str, facts: dict):
    past = (facts.get("idle") or {}).get("total_history")
    m = DIFF.search(s)
    if not past or not m or "idle" not in s.lower() or "outside" in s.lower(): return None
    if amount(m[1]) != amount(past["today_is"]):
        return f"total idle time is {past['today_is']} than before"

def amount(q):
    if q.endswith("%"): return float(q[:-1])
    return sum(int(n) * (60 if unit == "h" else 1) for n, unit in re.findall(r"(\d+)([hm])", q))

def no_breaks(facts: dict) -> bool:
    return "none" in (facts.get("breaks_taken"), facts.get("day_result", {}).get("breaks_taken"))

# "3m over the 30m limit of 33m": a second figure hung on a limit that already has one.
DOUBLE_LIMIT = re.compile(r"\d+(?:\.\d+)?(?:m|h|%) (?:limit|target|goal) of \d", re.I)

def false_claim(text: str, facts: dict):
    lateness = facts.get("lateness") or {}
    streak = lateness.get("recorded_days_late_in_a_row")
    for s in re.split(r"(?<=[.!?])\s+", text):
        if DOUBLE_LIMIT.search(s):
            return "give the limit once: value first, then how far it is over or under"
        if wrong_shift(s, facts):
            return "the shift times are planned_start and planned_end; arrived and left are when the person worked"
        if problem := wrong_break(s, facts) or wrong_idle_change(s, facts):
            return problem
        missed = [m["name"] for m in measures_of(facts) if str(m.get("result", "")).startswith("goal missed")]
        if missed and ALL_MET.search(s) and (named(s, missed) or "low hour" in s.lower()):
            return "a missed goal cannot be listed among the goals met"
        if AI_UNUSED.search(s):
            return "only app names are recorded, so say no AI tool was detected"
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
        if no_breaks(facts) and AROUND_BREAK.search(s) and not NEGATED.search(s):
            return "no break was taken on this day"
        if facts.get("hourly_activity", {}).get("breaks_explain_low_hours") is False and BLAME.search(s) and not NEGATED.search(s):
            return "breaks do not explain the low hours"
    if facts.get("today_position") == "last" and re.search(r"\b(high|top|strong) (position|rank)", text, re.I):
        return "the position today is last"
    if facts.get("open_tasks", {}).get("count") == 0 and re.search(r"\bno (open|pending) tasks\b", text, re.I):
        return "only tasks overdue, undated or due within 7 days were checked"

def unused_fields(model, facts: dict) -> set:
    """Text that has nothing to add on this day. It is not asked for again and not shown."""
    if model is not Day: return set()
    unused = set()
    if (facts.get("ai_use") or {}).get("total") == "0m": unused.add("apps_note")
    if (facts.get("idle") or {}).get("total") == "0m": unused |= {"idle_headline", "idle_note"}
    return unused

def required_fields(model, facts: dict) -> set:
    """Fields that must not be empty for these facts."""
    need = set(model.model_fields) - unused_fields(model, facts)
    if model is Overview and not facts["rank"]: need -= {"rank_headline", "rank_note"}
    if model is BreakTips:
        need = {f"{k}_{x}" for k in ("lunch", "tea") if facts[k] for x in ("tip", "why")}
    if model is Sections:
        need -= set(CLOSING_LISTS)  # an empty list is allowed; the page then says so
        if not facts["open_tasks"]["count"]: need -= {"tasks_note"}
    return need

NOT_IN_SCORE = re.compile(r"\bproductiv\w*|\befficien\w*|\bfocus\w*|\bkeyboard\b|\bmouse\b", re.I)
MISSED_DAY = re.compile(r"\b(shift|work ?day|day) was (\w+ )?missed\b|\bmissed (the|a|his|her|their) (\w+ )?(shift|work ?day)\b|"
                        r"\babsen(t|ce)\b", re.I)
NOT_A_STRENGTH = re.compile(r"\b(falling short|fell short|short of|below|missed|missing|too low|is low|currently low)\b", re.I)

CONCERN = re.compile(r"\b(concern\w*|problem\w*|needs attention|worrying)\b", re.I)

# History only reaches back about a month, so these claims must say so.
NO_HISTORY = re.compile(r"\b(only|first|single) recorded day\b|\bfirst day of\b|\bno (earlier|previous|past|prior) "
                        r"(day|data|history|record)|\bno historical\b", re.I)

def field_claim(field, text: str, facts: dict):
    """Wrong meanings that depend on where the text is shown."""
    if any(NO_HISTORY.search(s) and "28 days" not in s for s in re.split(r"(?<=[.!?])\s+", text)):
        return "say this is only within the last 28 days"
    if field == "idle_summary" and not re.search(r"[A-Za-z]{3}", text): return "write a full sentence, not only a figure"
    if MISSED_DAY.search(text): return "the person worked that day, arriving late is not missing the shift"
    if field in ("rank_headline", "rank_note") and NOT_IN_SCORE.search(text):
        return "the rank score uses only attendance, punctuality and idle time outside breaks"
    if field == "trend" and any(met_named(s, facts) and CONCERN.search(s) and not NEGATED.search(s)
                                for s in re.split(r"(?<=[.!?])\s+", text)):
        return "a goal that was met is not a concern"
    if field == "improve" and met_named(text, facts):
        return "a goal that was met is not something to improve, even when it is below the earlier average"
    if field and field.startswith(("lunch_", "tea_")) and re.search(r"\busual", text, re.I):
        if not (facts.get(field.split("_")[0]) or {}).get("usual_break_start"):
            return "this break was seen on too few days to call it usual"
    tasks = facts.get("open_tasks", {}).get("list", [])
    if field in ("tasks_headline", "tasks_note") and tasks and all(t["state"] == "no due date" for t in tasks) \
            and re.search(r"\bprioriti", text, re.I):
        return "say only that the task needs a due date"
    if field == "strengths":
        missed = [m["name"] for m in facts.get("day_result", {}).get("measures", [])
                  if str(m.get("result", "")).startswith("goal missed")]
        if NOT_A_STRENGTH.search(text) or any(re.search(rf"\b{re.escape(n)}\b", text, re.I) for n in missed):
            return "a missed goal is not a strength"

def checker(facts: dict, field=None):
    """Returns a function that gives the reason a text fails, or None."""
    # Task titles are the user's own words, so they are not checked.
    tasks = facts.get("tasks", []) + facts.get("open_tasks", {}).get("list", []) + [facts.get("main_task") or {}]
    names = [t["title"] for t in tasks if t.get("title")]
    def reason(text):
        for n in names: text = text.replace(n, "")
        if wrong := wrong_numbers(text, facts):
            return f"these numbers are not in the facts: {', '.join(wrong)}"
        return field_claim(field, text, facts) or false_claim(text, facts)
    return reason

def problems(out: dict, facts: dict, model) -> dict:
    """{field: reason} for each field that has something wrong."""
    required = required_fields(model, facts)
    found = {}
    for k, v in out.items():
        if k in required and not v: found[k] = "it is empty"
        elif v and (why := checker(facts, k)(" ".join(v) if isinstance(v, list) else v)): found[k] = why
    return found

def bad_fields(out: dict, facts: dict, model) -> set:
    return set(problems(out, facts, model))

def trimmed(value, facts: dict, field=None):
    """The value without its failing sentences, or None if none passes."""
    return keep_good(value, checker(facts, field))

def numbers_ok(out: dict, facts: dict) -> bool:
    text = " ".join(" ".join(v) if isinstance(v, list) else str(v) for v in out.values())
    return not wrong_numbers(text, facts)
