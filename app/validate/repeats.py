"""Closing notes. Code writes every missed goal, so each problem appears once and reads the same every day."""
import re

# Words that show what a point is about. Measures that describe one event share a topic.
TOPICS = dict(
    hours=r"\bactive (time|hours)\b|\battendance\b",
    leaving=r"\bleft\b|\bleav(e|ing)\b|\b(planned|shift) end\b|\bend time\b|\bfull shift\b",
    arrival=r"\barriv|\blate\b",
    idle=r"\bidle\b",
    low_hours=r"\blow(est)? (activity(?! score)|hour)|\bactivity\b(?! score)[^.]*\b(under|below)\b",
    productivity=r"\bproductivity\b", focus=r"\bfocus\b(?! on)", efficiency=r"\bactivity score\b",
    overdue=r"\boverdue\b", undated=r"\bdue date\b")

# Topics that are not measures: the model's wording is kept for these.
TASK_TOPICS = ("low_hours", "overdue", "undated")
ALERT_TOPIC = dict(low_hours="low_hours", overdue_tasks="overdue", undated_tasks="undated")

ACTIONS = dict(
    leaving="Work until the planned end time.",
    hours="Plan the day so that active time reaches the expected hours.",
    arrival="Arrive by the shift start time.",
    idle="Watch for gaps in activity to keep idle time within the limit.",
    productivity="Keep non-work activity low during work hours.",
    focus="Set aside uninterrupted time for the main task.",
    efficiency="Note what long stretches without input were for.",
    low_hours="Check what caused the low activity hours.",
    overdue="Agree a new date for each overdue task.",
    undated="Give open tasks a due date.")

def topics(text):
    return {name for name, words in TOPICS.items() if re.search(words, text, re.I)}

def unique(points):
    """Drops a point that touches a topic an earlier point already covered."""
    out, seen, texts = [], set(), set()
    for p in points or []:
        about, same = topics(p), p.strip().lower()
        if same in texts or about & seen: continue
        out.append(p); seen |= about; texts.add(same)
    return out

def missed(measures):
    """{measure name: (value, gap, note)} for each goal that was missed."""
    out = {}
    for m in measures:
        result = str(m.get("result", ""))
        if result.startswith("goal missed: "):
            note = ", though better than the recent average" if m.get("verdict") == "Improving, still short" else ""
            out[m["name"]] = (m["value"], result[len("goal missed: "):], note)
    return out

def problem_points(measures):
    """[(topic, sentence)] for the missed goals, one for each event."""
    m, out = missed(measures), []
    short = next((n for n in ("Active Time", "Attendance") if n in m), None)
    if "Arrival" in m or "Late" in m:
        value, gap, note = m.get("Arrival") or m["Late"]
        out.append(("arrival", f"Arrived at {value}, {gap}{note}." if "Arrival" in m else f"Arrived {value} late{note}."))
    if "Leaving" in m:
        value, gap, _ = m["Leaving"]
        # Leaving early already explains short hours, so both are one point.
        extra = f"; {short.lower()} was {m[short][1]}" if short else ""
        out.append(("leaving", f"Left at {value}, {gap}{extra}."))
    elif short:
        value, gap, note = m[short]
        out.append(("hours", f"{short} was {value}, {gap}{note}."))
    # Idle outside breaks is what the limit is about; total idle time is named only without breaks.
    idle = next((n for n in ("Idle Outside Breaks", "Idle Time") if n in m), None)
    if idle:
        value, gap, note = m[idle]
        label = "Idle time outside breaks" if idle == "Idle Outside Breaks" else "Idle time"
        out.append(("idle", f"{label} was {value}, {gap}{note}."))
    for name, topic in (("Productivity", "productivity"), ("Focus", "focus"), ("Activity Score", "efficiency")):
        if name in m:
            value, gap, note = m[name]
            out.append((topic, f"{name} was {value}, {gap}{note}."))
    return out

def closing(measures, alerts, improve, action):
    """(improve, action). The model's own points are kept only for tasks and low activity hours."""
    points = problem_points(measures)
    def own(texts, topic):
        return next((t for t in texts or [] if topics(t) == {topic}), None)
    for topic in TASK_TOPICS:
        raised = any(ALERT_TOPIC.get(k) == topic and a.get("level") == "High" for k, a in (alerts or {}).items())
        text = own(improve, topic)
        if text or raised:
            fallback = dict(low_hours="There were hours with low activity.", overdue="There are overdue tasks.",
                            undated="Some open tasks have no due date.")[topic]
            points.append((topic, text or fallback))
    steps = [(own(action, t) if t in TASK_TOPICS else None) or ACTIONS[t] for t, _ in points]
    # A due date can need setting even when nothing else is wrong with the tasks.
    if not any(t == "undated" for t, _ in points) and (extra := own(action, "undated")): steps.append(extra)
    return [p for _, p in points], steps

def strengths(points, measures, planned_start):
    """Adds an on-time or early arrival when the model left it out."""
    points = unique(points)
    arrival = next((m for m in measures if m["name"] == "Arrival" and m.get("result") == "goal met"), None)
    if arrival and planned_start and not any("arrival" in topics(p) for p in points):
        how = "before" if arrival["value"] < planned_start else "for"
        points.append(f"Arrived at {arrival['value']}, {how} the {planned_start} shift start.")
    return points[:3]
