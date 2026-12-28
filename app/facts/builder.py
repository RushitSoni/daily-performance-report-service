"""Small, pre-formatted facts for the model, so it copies and never calculates.
All written text on the report comes from the model."""
from collections import defaultdict
from app.metrics.report import hour_name

def hm(m):
    if m is None: return None
    h, m = divmod(abs(int(m)), 60)
    return f"{h}h {m}m" if h else f"{m}m"

def clock(m):
    if m is None: return None
    m = round(m)
    return f"{m // 60:02d}:{m % 60:02d}"

def hour_range(h):
    f = lambda x: f"{x % 12 or 12}{'AM' if x % 24 < 12 else 'PM'}"
    return f"{f(h)}-{f(h + 1)}"

def metric_rows(r, targets):
    """Each row is judged twice: against the 7-day average and against the target."""
    k, v, a, lim = r["key_metrics"], r["day_values"], r["averages"], r["limits"]
    pct = lambda x: None if x is None else f"{round(x, 1)}%"
    rows = []

    def add(name, today, avg, target, fmt, higher, unit, met=None, gap=None, goal=None, show=None):
        change = trend = ""
        if avg is not None and today is not None:
            diff = round(today - avg, 1)
            if round(diff): 
                change = ("▲ " if diff > 0 else "▼ ") + unit(abs(diff))
                trend = "good" if (diff > 0) == higher else "bad"
            else: change = "No change"
        if met is None and target is not None:
            met = today >= target if higher else today <= target
        if met is False and gap is None:
            gap = f'{unit(round(abs(target - today), 1))} {"short" if higher else "over"}'
        if met and trend == "bad": trend = ""  # still on target: a small dip is not shown as bad
        rows.append(dict(name=name, today=show or fmt(today), avg=fmt(avg) if avg is not None else "—",
                         target=goal or (("≥ " if higher else "≤ ") + fmt(target) if target is not None else "—"),
                         change=change or "—", trend=trend, met=met, gap="" if met is None else "On target" if met else gap))

    mins_ = lambda x: hm(x)
    add("Active Time", k["active"]["today"], k["active"]["avg_7"], k["expected_min"], mins_, True, mins_)
    add("Attendance", k["attendance"]["today"], k["attendance"]["avg_7"], 100, pct, True, pct)
    late_by = v["arrive_min"] - v["shift_start"]
    add("Arrival", v["arrive_min"], a["arrive_min"], v["shift_start"], clock, False, mins_,
        met=late_by <= lim["grace"], gap=f"{hm(k['late']['today'] or late_by)} after shift start", goal=clock(v["shift_start"]))
    add("Late", k["late"]["today"], k["late"]["avg_7"], 0, mins_, False, mins_, goal="0m")
    early = v["shift_end"] - v["leave_min"]
    add("Leaving", v["leave_min"], a["leave_min"], v["shift_end"], clock, True, mins_,
        met=early <= 0, gap=f"{hm(early)} early", goal=clock(v["shift_end"]))
    add("Idle After Break", k["idle_after_break_min"], a["after_break"], lim["idle"], mins_, False, mins_)
    for name, key in (("Productivity", "productivity"), ("Focus", "focus")):
        add(name, k[key]["today"], k[key]["avg_7"], targets[key], pct, True, pct)
    add("Efficiency", v["efficiency"], a["efficiency"], targets["efficiency"], pct, True, pct)
    add("Idle Time", k["idle"]["today"], k["idle"]["avg_7"], k["idle"]["today"] - k["idle_after_break_min"] + lim["idle"], mins_, False, mins_)
    full = [h for h in r["hours"] if h["available_min"] >= 60] or r["hours"]
    best = max(full, key=lambda h: h["pct"])
    add("Peak Hour", best["pct"], None, lim["peak"], pct, True, pct, goal=f'≥ {lim["peak"]}%',
        show=f'{hour_range(best["hour"])} ({best["pct"]}%)')
    worst = min(full, key=lambda h: h["pct"])
    low = worst["pct"] < lim["low"]
    add("Low Hour", worst["pct"], None, lim["low"], pct, True, pct, met=not low, goal="None",
        gap=f'Below {lim["low"]}%', show=f'{hour_range(worst["hour"])} ({worst["pct"]}%)' if low else "None")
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

def compared(now, base):
    """Difference in words, so the model never calculates it."""
    if now is None or base is None: return None
    diff = round(now - base)
    if not diff: return "the same"
    # A percentage of a very small base is misleading, so give the time instead.
    size = f"{round(100 * abs(diff) / base, 1):g}%" if base >= 60 else hm(diff)
    return f'{size} {"higher" if diff > 0 else "lower"}'

def signed_points(n):
    if n is None: return None
    return "the same" if not n else f'{abs(n)} points {"higher" if n > 0 else "lower"}'

def month_percent(p):
    return f'{round(100 * p["worked_min"] / p["expected_min"])}%' if p["expected_min"] else None

def period_facts(p):
    return dict(worked=hm(p["worked_min"]), expected=hm(p["expected_min"]), worked_percent=month_percent(p),
                late_days=p["late_days"], short_days=p["short_days"])

def day_span(k):
    """Time from arrival to leaving, so the model never calculates it."""
    to_min = lambda t: int(t[:2]) * 60 + int(t[3:])
    return hm(to_min(k["leaving"]) - to_min(k["arrival"]))

def measures(rows):
    """The metric rows, with the direction in neutral words."""
    word = lambda c: "higher" if c.startswith("\u25b2") else "lower" if c.startswith("\u25bc") else "no change"
    return [dict(name=m["name"], today=m["today"], usual=m["avg"], target=m["target"], on_target=m["met"],
                 gap=m["gap"], compared_with_usual=word(m["change"])) for m in rows]

def real_tasks(r):
    return [t for t in r["your_day"]["tasks"] if t["task"] != "No task selected"]

def lateness(today, s):
    if not s["late_days"]: return dict(today="on time")
    return dict(minutes_late_today=today or None, recorded_days_late_in_a_row=s["late_streak"] or None,
                recorded_days=s["recent_days"], late_days=s["late_days"], average_delay_minutes=s["avg_delay"])

def overview_facts(r, targets):
    """Facts for the executive summary, key metrics, progress and rank."""
    k, s, rows = r["key_metrics"], r["summary_facts"], r["metric_rows"]
    task = next(iter(real_tasks(r)), None)
    judged = [m for m in rows if m["met"] is not None]
    missed = [m for m in judged if not m["met"]]
    return {
        "usual_period": "7-day average", "name": r["employee"], "date": str(r["date"]),
        "shift_started_at": clock(r["day_values"]["shift_start"]),
        "arrival": k["arrival"], "leaving": k["leaving"],
        "arrival_to_leaving": day_span(k), "active": hm(k["active"]["today"]),
        "expected": hm(k["expected_min"]), "attendance": f'{k["attendance"]["today"]}%',
        "main_task": task and dict(task=task["task"], priority=task["priority"], time=hm(task["min"])),
        "main_apps": s["main_apps"], "window_titles": [t[:80] for t in r["your_day"]["window_titles"][:6]],
        "lateness": lateness(k["late"]["today"], s),
        "measures": measures(rows),
        "measure_counts": dict(on_target=len(judged) - len(missed), judged=len(judged),
                               off_target_but_better=[m["name"] for m in missed if m["trend"] == "good"],
                               off_target_and_worse=[m["name"] for m in missed if m["trend"] == "bad"]),
        "week": period_facts(r["progress"]["week"]), "month": period_facts(r["progress"]["month"]),
        "recorded_days_this_month": len(r["month_days"]),
        "today_position": None if not r["rank"] else
            "last" if r["rank"]["today"]["rank"] == r["rank"]["today"]["of"] > 1 else "not last",
        "rank": None if not r["rank"] else dict(r["rank"], target_score=targets["productivity"],
                                                low_score_limit=r["limits"]["low"]),
    }

def longest_stretch(r):
    k, gaps = r["key_metrics"], r["your_day"]["timeline"]
    to_min = lambda t: int(t[:2]) * 60 + int(t[3:])
    edges = [k["arrival"]] + [t for g in gaps for t in (g["start"], g["end"])] + [k["leaving"]]
    a, z = max(zip(edges[::2], edges[1::2]), key=lambda x: to_min(x[1]) - to_min(x[0]))
    return {"from": a, "to": z, "length": hm(to_min(z) - to_min(a))}

def day_facts(r):
    """Facts for your day, activities, AI use and idle time."""
    k, i, ai = r["key_metrics"], r["idle"], r["ai_usage"]
    part = defaultdict(int)
    for b in i["blocks"]:
        if b["idle_min"]:
            h = int(b["start"][:2])
            part["before 12:00" if h < 12 else "12:00 to 16:00" if h < 16 else "after 16:00"] += b["idle_min"]
    block = lambda b: {"from": b["start"], "to": b["end"], "length": hm(b["min"]),
                       "type": b["kind"] or "idle", "idle_part": hm(b["idle_min"])}
    return {
        "usual_period": "7-day average", "name": r["employee"], "arrival": k["arrival"], "leaving": k["leaving"],
        "arrival_to_leaving": day_span(k),
        "longest_work_stretch": longest_stretch(r),
        "lunch": hm(i["lunch_min"]) if i["lunch_min"] else None, "tea": hm(i["tea_min"]) if i["tea_min"] else None,
        "tasks": [dict(task=t["task"], project=t["project"], status=t["status"], time=hm(t["min"]))
                  for t in real_tasks(r)[:5]],
        "apps_used": len(r["top_activities"]["apps"]),
        "apps": [dict(app=a["app"], category=a["category"], time=hm(a["min"]), share=f'{a["share"]}%',
                      usual=hm(a["avg_min"]), compared_with_usual=compared(a["min"], a["avg_min"]))
                 for a in r["top_activities"]["apps"][:8]],
        "category_totals": {c: hm(m) for c, m in r["top_activities"]["categories"].items()},
        "ai_use": dict(total=hm(ai["total_min"]), share=f'{ai["share"]}%', usual=hm(ai["avg_min"]),
                       compared_with_usual=compared(ai["total_min"], ai["avg_min"]),
                       tools={a: hm(m) for a, m in ai["tools"].items()}),
        "idle": dict(total=hm(i["total_min"]), after_breaks=hm(i["after_break_min"]), intervals=i["intervals"],
                     longest_blocks=[block(b) for b in i["top_3"]], pattern=i["pattern"],
                     most_idle_fell=max(part, key=part.get) if part else None,
                     after_breaks_compared_with_usual=compared(
                         i["after_break_min"], None if r["averages"]["after_break"] is None
                         else round(r["averages"]["after_break"]))),
    }

def breaks_explain_low(r):
    """True only when recognised breaks cover at least half of the inactive time in the low hours."""
    low = [h for h in r["hours"] if h["level"] == "low"]
    inactive = sum(h["available_min"] - h["active_min"] for h in low)
    hours = {h["hour"] for h in low}
    taken = sum(b["break_min"] for b in r["idle"]["blocks"] if int(b["start"][:2]) in hours)
    return bool(inactive) and 2 * taken >= inactive

def section_facts(r):
    """Facts for the AI-written sections. All figures are ready to copy."""
    k, t, h, lim = r["key_metrics"], r["trend"], r["hour_summary"], r["limits"]
    alerts = {}
    for a in r["alerts"]:
        if a["type"] == "low_hours":
            data = dict(low_hours=[hour_name(x) for x in a["hours"]], limit=f'under {a["limit_pct"]}% active',
                        usual_low_hours_a_day=a["usual_count"],
                        low_hours_today=len(a["hours"]))
        else:
            data = dict(value=hm(a["value_min"]), limit=hm(a["limit_min"]), usual=hm(a["usual_min"]),
                        value_compared_with_usual=compared(a["value_min"], a["usual_min"]))
        if a["type"] == "late_start": data["allowed_grace_period"] = data.pop("limit")
        alerts[a["type"]] = dict(data, level=a["level"], days_this_week=a["this_week"])
    previous = t["previous_day_min"]
    usual = None if t["days_in_average"] < 2 or t["average_min"] is None else round(t["average_min"])
    return {
        "usual_period": "7-day average",
        "arrival": k["arrival"], "leaving": k["leaving"], "shift_start": clock(r["day_values"]["shift_start"]),
        "active": hm(k["active"]["today"]), "expected": hm(k["expected_min"]),
        "suggested_reminder_minutes_before_shift": 15,
        "idle_after_break": hm(k["idle_after_break_min"]), "idle_limit": hm(lim["idle"]),
        "measures": measures(r["metric_rows"]),
        "alerts": alerts,
        "breaks_explain_low_hours": breaks_explain_low(r),
        "hours": [dict(hour=x["label"], active=f'{x["pct"]}%', level=x["level"],
                       compared_with_7_day=signed_points(x["change"])) for x in r["hours"]],
        "hour_summary": dict(best_full_hour=h["best_hour"], best_full_hour_active=f'{h["best_pct"]}%',
                             other_hours_tied_with_best=h["best_ties"], low_hours=h["low"],
                             day_average=f'{h["day_pct"]}%',
                             day_average_compared_with_7_day=signed_points(h["change"]),
                             lunch_hour_compared_with_7_day=signed_points(h["lunch_change"])),
        "tasks": [dict(task=x["task"], priority=x["priority"], due=str(x["due"] or "no date"),
                       overdue=None if x["days_left"] is None else x["days_left"] < 0,
                       days_from_report_date=None if x["days_left"] is None else abs(x["days_left"]))
                  for x in r["tasks_due"][:10]],
        "tasks_overdue_undated_or_due_within_7_days": len(r["tasks_due"]),
        "trend": dict(earlier_days_recorded=t["days_in_average"], active_today=hm(t["active_min"]), previous_recorded_day=hm(previous),
                      today_compared_with_previous=compared(t["active_min"], previous),
                      days_in_average=t["days_in_average"] if usual is not None else None, average=hm(usual),
                      today_compared_with_average=compared(t["active_min"], usual)),
    }

def classify(apps, suggested):
    """Applies the model's choice to unclassified apps and returns (chosen, category minutes)."""
    pick = {str(k).lower(): v for k, v in suggested.items()}
    chosen, total = {}, defaultdict(float)
    for a in apps:
        v = str(pick.get(a["app"].lower(), "")).replace(" (AI)", "")
        if a["category"] == "Unclassified" and v in ("Work", "Non-work"): a["category"] = chosen[a["app"]] = v
        total[a["category"]] += a["sec"]
    return chosen, {k: round(v / 60) for k, v in total.items()}
