"""Small, pre-formatted facts for the model, so it copies and never calculates.
All written text on the report comes from the model."""
from collections import defaultdict
from app import config
from app.metrics.report import hour_name

IDLE_OUTSIDE = "Idle Outside Breaks"

def hm(m):
    if m is None: return None
    h, m = divmod(abs(int(m)), 60)
    return f"{h}h {m}m" if h else f"{m}m"

def clock(m):
    if m is None: return None
    m = round(m) % 1440  # a night shift ends past 24:00
    return f"{m // 60:02d}:{m % 60:02d}"

def hour_range(h):
    f = lambda x: f"{x % 12 or 12}{'AM' if x % 24 < 12 else 'PM'}"
    return f"{f(h)}-{f(h + 1)}"

def verdict(met, direction):
    """One rule for every measure: the target first, then the change against earlier days.
    direction: "better", "worse" or "" (no change or nothing to compare). "" when there is no target."""
    if met is None: return ""
    if met: return {"better": "Good", "worse": "On target, no concern"}.get(direction, "On target")
    return "Improving, still short" if direction == "better" else "Needs attention"

# verdict -> colour of the change. Anything on target that dipped stays neutral.
COLOUR = {"Good": "good", "Improving, still short": "good", "Needs attention": "bad"}

def metric_rows(r, targets):
    """Each row is judged against its target and the 7-day average (see verdict)."""
    k, v, a, lim = r["key_metrics"], r["day_values"], r["averages"], r["limits"]
    pct = lambda x: None if x is None else f"{round(x, 1):g}%"
    rows = []

    def add(name, today, avg, target, fmt, higher, unit, met=None, gap=None, goal=None, show=None):
        change = direction = ""
        if avg is not None and fmt is not pct: avg = round(avg)  # subtract what the reader sees
        if avg is not None and today is not None:
            diff = round(today - avg, 1)
            if round(diff): 
                change = ("▲ " if diff > 0 else "▼ ") + unit(abs(diff))
                direction = "better" if (diff > 0) == higher else "worse"
            else: change = "No change"
        if met is None and target is not None and today is not None:
            met = today >= target if higher else today <= target
        if met is False and gap is None:
            size = unit(round(abs(target - today), 1))  # names the figure, so a sentence never says just "the limit"
            gap = f"{size} short of the {fmt(target)} target" if higher else f"{size} over the {fmt(target)} limit"
        judged = verdict(met, direction)
        trend = COLOUR.get(judged, "") if judged else {"better": "good", "worse": "bad"}.get(direction, "")
        tone = "" if met is None else "good" if met else "bad"
        rows.append(dict(name=name, today=show or fmt(today), avg=fmt(avg) if avg is not None else "—",
                         target=goal if goal and target is not None else (("≥ " if higher else "≤ ") + fmt(target) if target is not None else "—"),
                         change=change or "—", trend=trend, tone=tone, verdict=judged, met=met, gap="" if met is None else "On target" if met else gap))

    mins_ = lambda x: hm(x)
    planned = r.get("scheduled", True)
    owed = lambda x: x if planned else None  # nothing is judged against a day that owes nothing
    add("Active Time", k["active"]["today"], k["active"]["avg_7"], owed(k["expected_min"]), mins_, True, mins_)
    add("Attendance", k["attendance"]["today"], k["attendance"]["avg_7"], owed(100), pct, True, pct)
    late_by = v["arrive_min"] - v["shift_start"]
    add("Arrival", v["arrive_min"], a["arrive_min"], owed(v["shift_start"]), clock, False, mins_,
        met=late_by <= lim["grace"] if planned else None, gap=f"{hm(k['late']['today'] or late_by)} after shift start", goal=clock(v["shift_start"]))
    add("Late", k["late"]["today"], k["late"]["avg_7"], owed(0), mins_, False, mins_, goal="0m")
    early = v["shift_end"] - v["leave_min"]
    add("Leaving", v["leave_min"], a["leave_min"], owed(v["shift_end"]), clock, True, mins_,
        met=early <= 0 if planned else None, gap=f"{hm(early)} before the {clock(v['shift_end'])} end time", goal=clock(v["shift_end"]))
    add(IDLE_OUTSIDE, k["idle_after_break_min"], a["after_break"], lim["idle"], mins_, False, mins_)
    for name, key in (("Productivity", "productivity"), ("Focus", "focus")):
        add(name, k[key]["today"], k[key]["avg_7"], targets[key], pct, True, pct)
    add("Activity Score", v["efficiency"], a["efficiency"], targets["efficiency"], pct, True, pct)
    add("Idle Time", k["idle"]["today"], k["idle"]["avg_7"], k["idle"]["today"] - k["idle_after_break_min"] + lim["idle"], mins_, False, mins_)
    full = [h for h in r["hours"] if h["available_min"] >= 60] or r["hours"]
    best = max(full, key=lambda h: h["pct"])
    add("Peak Hour", best["pct"], None, lim["peak"], pct, True, pct, goal=f'≥ {lim["peak"]}%',
        show=f'{hour_range(best["hour"])} ({best["pct"]}%)')
    worst = min(full, key=lambda h: h["pct"])
    low = worst["pct"] < lim["low"]
    add("Low Hour", worst["pct"], None, lim["low"], pct, True, pct, met=not low, goal=f'≥ {lim["low"]}%',
        gap=f'Below {lim["low"]}%', show=f'{hour_range(worst["hour"])} ({worst["pct"]}%)')
    return rows

def rank_summary(r, target):
    """Rank badge. A high position only counts as good when the score is good too."""
    rank = r["rank"]
    if not rank: return None
    t, low = rank["today"], r["limits"]["low"]
    top = t["rank"] <= 3 and t["of"] > 1
    medal = {1: "\U0001F947", 2: "\U0001F948", 3: "\U0001F949"}.get(t["rank"], "")
    if t["of"] == 1: badge, tone = "Only Active Person", "warn"
    elif t["score"] >= target:
        badge, tone = (f"{medal} Top Performer" if top else "\u2705 On Target"), "good"
    elif t["score"] < low:
        badge, tone = ("\u26A0\uFE0F Ahead On A Low Day" if top else "\u26A0\uFE0F Low Activity"), "bad"
    else: badge, tone = (f"{medal} Ahead, Below Target" if top else "\U0001F4C8 Room To Grow"), "warn"
    return dict(badge=badge, tone=tone, target=target)

def idle_pattern(blocks):
    """Clustered when every block starts within 2 hours, otherwise Scattered."""
    blocks = [x for x in blocks if x["idle_min"]]
    if not blocks: return "—"
    starts = [int(x["start"][:2]) * 60 + int(x["start"][3:]) for x in blocks]
    return "Clustered" if max(starts) - min(starts) <= 120 else "Scattered"

def compared(now, base, words=("higher", "lower")):
    """Difference in words, so the model never calculates it."""
    if now is None or base is None: return None
    diff = round(now - base)
    if not diff: return "the same"
    # A percentage of a very small base is misleading, so give the time instead.
    size = f"{round(100 * abs(diff) / base, 1):g}%" if base >= 60 else hm(diff)
    return f'{size} {words[0] if diff > 0 else words[1]}'

# ---- One shape for every fact ------------------------------------------------
# value / goal / result / history. A part that does not exist is left out, and a
# name is used only when it is true for this day.

def history(value, days, today_is):
    """Earlier figure, named by how many days it really covers. None without earlier days."""
    if not days or value in (None, "\u2014"): return None
    name = "previous_recorded_day" if days == 1 else f"average_of_previous_{days}_days"
    return {name: value, "today_is": today_is}

def signed_points(n):
    if n is None: return None
    return "the same" if not n else f'{abs(n)} points {"higher" if n > 0 else "lower"}'

def month_percent(p):
    return f'{min(100, round(100 * p["worked_min"] / p["expected_min"]))}%' if p["expected_min"] else None

def period_facts(p):
    return dict(worked=hm(p["worked_min"]), expected=hm(p["expected_min"]), worked_percent=month_percent(p),
                late_days=p["late_days"], short_days=p["short_days"])

def breaks_taken(r):
    """The breaks that were really found. Break wording is used only when this lists one."""
    def one(b):
        h, m = map(int, b["start"].split(":"))
        out = {"type": b["kind"], "break_from": b["start"], "break_to": clock((h * 60 + m + b["break_min"]) % 1440),
               "break_time": hm(b["break_min"])}
        if b.get("idle_min"): out.update(idle_beyond_allowance=hm(b["idle_min"]), idle_until=b["end"])
        return out
    found = [one(b) for b in r["idle"]["blocks"] if b["kind"]]
    return found or "none"

def day_span(k):
    """Time from arrival to leaving, so the model never calculates it."""
    to_min = lambda t: int(t[:2]) * 60 + int(t[3:])
    return hm(to_min(k["leaving"]) - to_min(k["arrival"]))

def measures(r):
    """The metric rows as records. Numbers are compared here, never by the model."""
    days, out = r["trend"]["days_in_average"], []
    for m in r["metric_rows"]:
        name = m["name"]
        # Without a break this is the same figure as Idle Time, so it is sent once.
        if name == IDLE_OUTSIDE and breaks_taken(r) == "none": continue
        goal = m["target"].replace("\u2265", "at least").replace("\u2264", "at most")
        word = "no change"
        if m["change"][:1] in ("\u25b2", "\u25bc"):
            up = m["change"][0] == "\u25b2"
            pair = ("later", "earlier") if name in ("Arrival", "Leaving") else ("higher", "lower")
            word = f'{m["change"][2:]} {pair[0] if up else pair[1]}'
        out.append(dict(name=name, value=m["today"], goal=goal if m["met"] is not None else None,
                        result=None if m["met"] is None else "goal met" if m["met"] else f'goal missed: {m["gap"]}',
                        verdict=m.get("verdict") or None, history=history(m["avg"], days, word)))
    return out

def real_tasks(r):
    return [t for t in r["your_day"]["tasks"] if t["task"] != "No task selected"]

def lateness(today, s):
    if not s["late_days"]: return dict(today="on time")
    return dict(today=f"{hm(today)} late" if today else "on time",
                recorded_days_late_in_a_row=s["late_streak"] or None,
                days_late=f'{s["late_days"]} of the last {s["recent_days"]} recorded days',
                average_delay_on_late_days=hm(s["avg_delay"]))

def attendance_times(r):
    """Planned times and what the person did, so a late arrival is never read as a late or missed shift."""
    v, k = r["day_values"], r["key_metrics"]
    late, early = k["late"]["today"], v["shift_end"] - v["leave_min"]
    planned = r.get("scheduled", True)
    return dict(day_type=r.get("day_type"), planned_start=clock(v["shift_start"]) if planned else None,
                planned_end=clock(v["shift_end"]) if planned else None,
                arrived=k["arrival"], left=k["leaving"], arrived_late_by=hm(late) if late else None,
                left_before_planned_end_by=hm(early) if early > 0 else None,
                earlier_history=None if r["trend"]["days_in_average"] else "no recorded day in the last 28 days")

def rank_facts(r):
    if not r["rank"]: return None
    one = lambda x: dict(position=x["rank"], people_ranked=x["of"], score=x["score"],
                         group_average_score=x["average"], top_score_in_group=x["highest"])
    return dict({p: one(x) for p, x in r["rank"].items()},
                target_score=config.WORK_TARGET, low_score_limit=r["limits"]["low"],
                score_measures="Work Score: 50% attendance, 30% punctuality, 20% idle control outside breaks")

def overview_facts(r, targets):
    """Facts for the executive summary, key metrics, progress and rank."""
    k, s, rows = r["key_metrics"], r["summary_facts"], r["metric_rows"]
    task = next(iter(real_tasks(r)), None)
    judged = [m for m in rows if m["met"] is not None]
    missed = [m for m in judged if not m["met"]]
    split, top = r.get("work_split"), next(iter(r.get("alerts") or []), None)
    over = k.get("overtime_min") or 0
    risk = None
    if top and top["level"] != "Low":
        risk = alert_sentence(top["type"], alert_facts(r)[top["type"]])
        if top["type"] == "early_leave":
            risk = f"Left at {k['leaving']}, {top['value']} before the {clock(r['day_values']['shift_end'])} end time."
    return {
        "productive_time": split and hm(split["work_min"]), "non_work_time": split and hm(split["non_min"]),
        "longest_continuous_stretch": longest_stretch(r) if "your_day" in r and "timeline" in r["your_day"] else None,
        "main_risk": risk,
        "stretch_line": stretch_line(r),
        "overtime": hm(over) if over >= OVERTIME_MIN else None,
        "name": r["employee"], "date": str(r["date"]),
        **attendance_times(r),
        "time_from_arrival_to_leaving": day_span(k), "active": hm(k["active"]["today"]),
        "expected_active": hm(k["expected_min"]), "breaks_taken": breaks_taken(r),
        "main_task": task and dict(title=task["task"], status=task["status"], priority=task["priority"],
                               time=hm(task["min"])),
        "main_apps": s["main_apps"], "window_titles": [t[:80] for t in r["your_day"]["window_titles"][:6]],
        "lateness": lateness(k["late"]["today"], s),
        "measures": measures(r),
        "measure_counts": dict(goals_met=len(judged) - len(missed), goals_checked=len(judged),
                               met=[m["name"] for m in judged if m["met"]], missed=[m["name"] for m in missed],
                               improving_but_still_short=[m["name"] for m in missed if m.get("verdict") == "Improving, still short"],
                               needs_attention=[m["name"] for m in missed if m.get("verdict") == "Needs attention"]),
        "week": period_facts(r["progress"]["week"]), "month": period_facts(r["progress"]["month"]),
        "recorded_days_this_month": len(r["month_days"]),
        "today_position": None if not r["rank"] else
            "last" if r["rank"]["today"]["rank"] == r["rank"]["today"]["of"] > 1 else "not last",
        "rank": rank_facts(r),
    }

def longest_stretch(r):
    k, gaps = r["key_metrics"], r["your_day"]["timeline"]
    to_min = lambda t: int(t[:2]) * 60 + int(t[3:])
    breaks = sorted(gaps + r.get("off_blocks", []), key=lambda g: g["start"])
    edges = [k["arrival"]] + [t for g in breaks for t in (g["start"], g["end"])] + [k["leaving"]]
    a, z = max(zip(edges[::2], edges[1::2]), key=lambda x: to_min(x[1]) - to_min(x[0]))
    return {"from": a, "to": z, "length": hm(to_min(z) - to_min(a))}

def split_apps(apps, key):
    """Apps ranked by one part only (work_min or non_min), so a mixed app keeps both parts."""
    found = sorted((a for a in apps if a.get(key)), key=lambda a: -a[key])
    return [dict(app=a["app"], time=hm(a[key])) for a in found[:8]]

def parts_of(a):
    if not (a.get("work_min") and a.get("non_min")): return {}
    return dict(work_time=hm(a["work_min"]), non_work_time=hm(a["non_min"]))

def stretch_line(r):
    """The longest uninterrupted period, written by code."""
    if "your_day" not in r or "timeline" not in r["your_day"]: return None
    s = longest_stretch(r)
    return f"The longest uninterrupted work period was {s['length']}, from {s['from']} to {s['to']}."

def day_facts(r):
    """Facts for your day, activities, AI use and idle time."""
    k, i, ai = r["key_metrics"], r["idle"], r["ai_usage"]
    days, taken = r["trend"]["days_in_average"], breaks_taken(r)
    part = defaultdict(int)
    for b in i["blocks"]:
        if b["idle_min"]:
            h = int(b["start"][:2])
            part["before 12:00" if h < 12 else "12:00 to 16:00" if h < 16 else "after 16:00"] += b["idle_min"]
    block = lambda b: {"from": b["start"], "to": b["end"], "length": hm(b["min"]),
                       "type": b["kind"] or "idle", "idle_beyond_allowance": hm(b["idle_min"])}
    before = r["averages"]["after_break"]
    before = None if before is None else round(before)
    usual_total = r["key_metrics"]["idle"]["avg_7"]
    gap = lambda now, base: None if base is None else "the same" if now == base else \
        f'{hm(now - base)} {"higher" if now > base else "lower"}'
    return {
        "name": r["employee"], **attendance_times(r),
        "time_from_arrival_to_leaving": day_span(k),
        "longest_work_stretch": longest_stretch(r),
        "breaks_taken": taken,
        "tasks": [dict(title=t["task"], project=t["project"], status=t["status"], time=hm(t["min"]))
                  for t in real_tasks(r)[:5]],
        "apps_used": len(r["top_activities"]["apps"]),
        "apps": [dict(app=a["app"], category=a["category"], time=hm(a["min"]), share=f'{a["share"]}%', **parts_of(a),
                      history=history(hm(a["avg_min"]), days, compared(a["min"], a["avg_min"])))
                 for a in r["top_activities"]["apps"][:8]],
        "work_apps": split_apps(r["top_activities"]["apps"], "work_min"),
        "non_work_apps": split_apps(r["top_activities"]["apps"], "non_min"),
        "category_totals": {c: hm(m) for c, m in r["top_activities"]["categories"].items()},
        "ai_use": dict(total=hm(ai["total_min"]), share=f'{ai["share"]}%',
                       history=history(hm(ai["avg_min"]), days, compared(ai["total_min"], ai["avg_min"])),
                       tools={a: hm(m) for a, m in ai["tools"].items()}),
        "idle": dict(total=hm(i["total_min"]),
                     outside_breaks=None if taken == "none" else hm(i["after_break_min"]),
                     intervals=i["intervals"], longest_blocks=[block(b) for b in i["top_3"]],
                     pattern=i["pattern"], most_idle_fell=max(part, key=part.get) if part else None,
                     total_history=history(hm(usual_total), days, gap(i["total_min"], usual_total)),
                     outside_breaks_history=None if taken == "none" else
                         history(hm(before), days, gap(i["after_break_min"], before))),
    }

def breaks_explain_low(r):
    """True only when recognised breaks cover at least half of the inactive time in the low hours."""
    low = [h for h in r["hours"] if h["level"] == "low"]
    inactive = sum(h["available_min"] - h["active_min"] for h in low)
    hours = {h["hour"] for h in low}
    taken = sum(b["break_min"] for b in r["idle"]["blocks"] if int(b["start"][:2]) in hours)
    return bool(inactive) and 2 * taken >= inactive

def alert_facts(r):
    days, out = r["trend"]["days_in_average"], {}
    for a in r["alerts"]:
        if a["type"] == "low_hours":
            data = dict(low_hours=[hour_name(x) for x in a["hours"]], low_hours_today=len(a["hours"]),
                        limit=f'under {a["limit_pct"]}% active')
            if days and a["usual_count"] is not None:
                data["earlier_low_hours_per_day"] = a["usual_count"]
        elif "value" in a:
            data = dict(value=a["value"], limit=a["limit"])
        else:
            data = dict(value=hm(a["value_min"]), limit=hm(a["limit_min"]),
                        history=history(hm(a["usual_min"]), days, compared(a["value_min"], a["usual_min"])))
            if a["type"] == "late_start": data["allowed_grace_period"] = data.pop("limit")
        out[a["type"]] = dict(data, level=a["level"], days_this_week=a.get("this_week"))
    return out

# Plain wording of a raised alert, used for the main risk and if the model leaves a High alert out.
SENTENCES = dict(
    late_start="Arrived {value} late.",
    idle_outside_breaks="Idle time outside breaks was {value} against a {limit} limit.",
    low_hours="Activity was {limit} at {low_hours}.",
    short_hours="Active time was {value} against {limit} expected.",
    early_leave="Left {value} before the planned end.",
    low_productivity="Productivity was {value} against a {limit} target.",
    low_efficiency="Activity score was {value} against a {limit} target.",
    overdue_tasks="Overdue tasks: {value}.",
    undated_tasks="Open tasks without a due date: {value}.")

def alert_sentence(kind, data):
    data = dict(data)
    if "low_hours" in data: data["low_hours"] = ", ".join(data["low_hours"])
    return SENTENCES[kind].format(**data)

def task_facts(r):
    due = r["tasks_due"]
    state = lambda d: "no due date" if d is None else f"overdue by {-d} days" if d < 0 else \
        "due today" if d == 0 else f"due in {d} days"
    return dict(checked="tasks that are overdue, without a due date, or due within 7 days",
                count=len(due), overdue=sum((x["days_left"] or 0) < 0 for x in due),
                without_due_date=sum(x["days_left"] is None for x in due),
                list=[dict(title=x["task"], priority=x["priority"], state=state(x["days_left"]))
                      for x in due[:10]])

def hourly_facts(r):
    """Very short part hours are left out: they say nothing about the day."""
    h, low = r["hour_summary"], r["hour_summary"]["low"]
    return dict(
        hours=[dict(hour=x["label"], active=f'{x["pct"]}%', level=x["level"],
                    compared_with_earlier_days=signed_points(x["change"]))
               for x in r["hours"] if x["level"] != "part_hour"],
        best_full_hour=h["best_hour"], best_full_hour_active=f'{h["best_pct"]}%',
        other_hours_tied_with_best=h["best_ties"], low_hours=low or "none",
        breaks_explain_low_hours=breaks_explain_low(r) if low else None,
        day_average=f'{h["day_pct"]}%',
        day_average_compared_with_earlier_days=signed_points(h["change"]),
        lunch_hour_compared_with_earlier_days=signed_points(h["lunch_change"]))

def trend_facts(r):
    t = r["trend"]
    days, previous = t["days_in_average"], t["previous_day_min"]
    usual = None if days < 2 or t["average_min"] is None else round(t["average_min"])
    out = dict(active_today=hm(t["active_min"]), earlier_days_recorded=days)
    out.update(history(hm(previous), 1 if days else 0, None) or {})
    if days:
        out["compared_with_previous_recorded_day"] = compared(t["active_min"], previous)
    if usual is not None:
        out[f"average_of_previous_{days}_days"] = hm(usual)
        out["compared_with_average"] = compared(t["active_min"], usual)
    out.pop("today_is", None)
    out["measures"] = [{k: m[k] for k in ("name", "value", "verdict", "history") if m.get(k)}
                       for m in measures(r) if m.get("verdict") and m["name"] not in ("Peak Hour", "Low Hour")] \
        if r.get("metric_rows") else []
    if not days:
        out["period_checked"] = "last 28 days"
    recent = r.get("recent_days") or []
    if recent:
        out.update(today=day_row(recent[-1]), recent_days=[day_row(d) for d in recent[:-1]],
                   patterns=patterns(recent, r["limits"]))
    return out

def day_row(d):
    return dict(date=d["date"], active=hm(d["active_min"]), idle_outside_breaks=hm(d["idle_min"]),
                late=hm(d["late_min"]) if d["late_min"] else "on time")

def patterns(recent, limits):
    """Counts over today and the recorded days before it, so the model never counts."""
    def run(key):
        """How many days in a row, ending today, a figure has kept moving one way."""
        v = [d[key] for d in recent if d[key] is not None]
        if recent[-1][key] is None or len(v) < 3: return None
        for word, moved in (("rising", lambda a, b: b > a), ("falling", lambda a, b: b < a)):
            n = 1
            while n < len(v) and moved(v[-n - 1], v[-n]): n += 1
            if n >= 3: return f"{word} for {n} days in a row"
    return dict(days_counted=len(recent), idle_limit=hm(limits["idle"]),
                late_days=sum(bool(d["late_min"]) for d in recent),
                days_over_idle_limit=sum(d["idle_min"] > limits["idle"] for d in recent),
                active_time=run("active_min"), idle_outside_breaks=run("idle_min"))

# A strength needs to be well above the target, not only to meet it.
STANDOUT = dict(productivity=80, focus=80, efficiency=80)
OVERTIME_MIN = 30      # less than this over the expected time is not worth mentioning
OVERTIME_SHARE = 0.1   # over the expected time by this share is a standout result

def standouts(r):
    k = r["key_metrics"]
    values = dict(productivity=k["productivity"]["today"], focus=k["focus"]["today"],
                  efficiency=r["day_values"]["efficiency"])
    shown = dict(efficiency="Activity Score")
    out = [f"{shown.get(n, n.title())} {v}%" for n, v in values.items() if v is not None and v >= STANDOUT[n]]
    # Attendance stops at 100%, so extra time is judged on its own.
    over, expected = k.get("overtime_min") or 0, k.get("expected_min") or 0
    if expected and over >= OVERTIME_SHARE * expected: out.append(f"{hm(over)} of overtime")
    return out

def section_facts(r):
    """One group of facts for each topic, so a section has nothing else to drift into."""
    k = r["key_metrics"]
    return {
        "day_result": dict(attendance_times(r), active=hm(k["active"]["today"]), expected_active=hm(k["expected_min"]),
                           breaks_taken=breaks_taken(r), standout_results=standouts(r),
                           measures=[m for m in measures(r) if m["name"] not in ("Peak Hour", "Low Hour")]),
        "open_tasks": task_facts(r),
        "alerts": alert_facts(r),
        "trend": trend_facts(r),
    }

def hours_input(r):
    """Only the hourly activity, so the hours text has nothing else to talk about."""
    return {"hourly_activity": hourly_facts(r)}

def alerts_input(r):
    """Everything the model needs for the alerts. must_include is what code has raised."""
    f = section_facts(r)
    raised = f.pop("alerts")
    return dict(f, **hours_input(r), lateness=lateness(r["key_metrics"]["late"]["today"], r["summary_facts"]),
                week=period_facts(r["progress"]["week"]), month=period_facts(r["progress"]["month"]),
                must_include=[dict(type=k, **v) for k, v in raised.items()])

def closing_input(r, extra):
    """The section facts, with the model's extra alerts beside the fixed ones."""
    f = section_facts(r)
    if extra: f["alerts"]["other"] = [dict(level=a.level, title=a.title, message=a.message) for a in extra]
    return f

def classify(apps, suggested):
    """Applies the model's choice to unclassified apps and returns (chosen, category minutes)."""
    pick = {str(k).lower(): v for k, v in suggested.items()}
    chosen, total = {}, defaultdict(float)
    for a in apps:
        v = str(pick.get(a["app"].lower(), "")).replace(" (AI)", "")
        if a["category"] == "Unclassified" and v in ("Work", "Non-work"): a["category"] = chosen[a["app"]] = v
        total[a["category"]] += a["sec"]
    return chosen, {k: round(v / 60) for k, v in total.items()}
