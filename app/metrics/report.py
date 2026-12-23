"""Builds the facts JSON. Code calculates every number; the LLM only reads this."""
import json, logging, re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from app.data import queries as q

# Defaults only; build() replaces them with the database settings.
BREAK_MIN, GRACE_MIN, LOW, PEAK, IDLE_LIMIT_MIN = 60, 1, 30, 60, 30
AI = re.compile(r"chat ?gpt|claude|gemini|copilot|perplexity", re.I)

def is_idle(r): return (r["details"] or "").startswith("Idle (app)")
def app_name(d):
    d = (d or "Unknown").replace("*", "")
    if "(web)" in d:
        b = re.search(r"(Google Chrome|Mozilla Firefox|Microsoft Edge|Brave|Safari)\s*$", d)
        if b: return b.group(1)
    return re.split(r"\s*\((?:app|web)\)", d)[0].strip() or "Unknown"
def mins(s): return round(s / 60)
def clock(t): return t.strftime("%H:%M")

def pieces(rows):
    """Work rows as (start, end, row), each second counted once."""
    out, covered = [], None
    for r in rows:
        if is_idle(r): continue
        start = r["time"]
        end = r["endTime"] or start + timedelta(seconds=r["seconds"] or 0)
        if covered: start = max(start, covered)
        if end > start:
            out.append((start, end, r)); covered = end
    return out

def secs(p): return sum((e - s).total_seconds() for s, e, _ in p)

def group(p, key):
    g = defaultdict(float)
    for s, e, r in p: g[key(r)] += (e - s).total_seconds()
    return sorted(g.items(), key=lambda x: -x[1])

def productivity(rows):
    """The procedures' formula. None when the day has no work rows."""
    p = pieces(rows)
    if not p: return None
    span_min = max(1, int((p[-1][1] - p[0][0]).total_seconds() // 60))
    return min(100, round(sum(r["inputs"] for r in rows) / span_min / 50 * 100))

def rankings(c, user, day, week, month):
    """Position among everyone active on the report date, so the total is the same in each period."""
    rows = defaultdict(list)
    for r in q.activity_of_active(c, day, min(week, month)): rows[(r["user_id"], r["date"])].append(r)
    out = {}
    for period, start in (("today", day), ("week", week), ("month", month)):
        daily = defaultdict(list)
        for (uid, d), items in rows.items():
            if d >= start and (v := productivity(items)) is not None: daily[uid].append(v)
        score = {u: round(sum(v) / len(v), 1) for u, v in daily.items()}
        if user not in score: return None
        out[period] = dict(rank=1 + sum(v > score[user] for v in score.values()), of=len(score), score=score[user],
                           average=round(sum(score.values()) / len(score), 1), highest=max(score.values()))
    return out

def day_figures(rows, start_at, end_at, idle_min):
    p = pieces(rows)
    if not p: return None
    first, last, active = p[0][0], p[-1][1], secs(p)
    gaps = [(a[1], b[0]) for a, b in zip(p, p[1:]) if (b[0] - a[1]).total_seconds() >= idle_min * 60]
    idle = sum((e - s).total_seconds() for s, e in gaps)
    day = first.date()
    expected = (datetime.combine(day, time()) + end_at - (datetime.combine(day, time()) + start_at)).total_seconds() - BREAK_MIN * 60
    late = (first - (datetime.combine(day, time()) + start_at)).total_seconds() / 60
    by_task = group(p, lambda r: r["task_id"])
    return dict(pieces=p, gaps=gaps, first=first, last=last, active=active, idle=idle, expected=expected,
        late=round(late) if late > GRACE_MIN else 0,
        attendance=round(100 * active / expected, 1) if expected > 0 else None,
        productivity=productivity(rows),
        focus=round(100 * by_task[0][1] / active, 1),
        efficiency=round(min(100, sum(r.get("typed", 0) for r in rows) / (active / 60) / 50 * 100), 1),
        arrive_min=first.hour * 60 + first.minute, leave_min=last.hour * 60 + last.minute,
        after_break=max(0, mins(idle) - BREAK_MIN),
        shift_start=int(start_at.total_seconds() // 60), shift_end=int(end_at.total_seconds() // 60))

def hours(f):
    out, h = [], f["first"].replace(minute=0, second=0, microsecond=0)
    while h < f["last"]:
        a, b = max(h, f["first"]), min(h + timedelta(hours=1), f["last"])
        avail = (b - a).total_seconds()
        used = sum(max(0, (min(e, b) - max(s, a)).total_seconds()) for s, e, _ in f["pieces"])
        pct = round(100 * used / avail) if avail else 0
        out.append(dict(hour=h.hour, active_min=mins(used), available_min=mins(avail), pct=pct,
                        level="peak" if pct >= PEAK else "low" if pct < LOW else "normal"))
        h += timedelta(hours=1)
    return out

def avg(days, k):
    v = [d[k] for d in days if d[k] is not None]
    return round(sum(v) / len(v), 1) if v else None

def safe(fn):
    """One failing section must not stop the report."""
    try: return fn()
    except Exception: logging.exception("section unavailable"); return None

def build(c, user, day, categories=None):
    cats = categories or {}
    st, me = q.settings(c), q.member(c, user)
    global BREAK_MIN, GRACE_MIN, LOW, PEAK, IDLE_LIMIT_MIN
    idle_min = st["idle_time"] or 2
    BREAK_MIN = sum(b["minutes"] for b in json.loads(st["breaks"] or "[]")) or 60
    GRACE_MIN = st["grace_time"] if st["grace_time"] is not None else 1
    LOW, PEAK = st["activity_threshold_low"] or 30, st["activity_threshold_high"] or 60
    IDLE_LIMIT_MIN = q.idle_limit(c)
    month = day.replace(day=1)
    week = day - timedelta(days=day.weekday())
    since = min(month, day - timedelta(days=28))
    off = q.off_days(c, user, since, day)

    def figures(uid, rows_by_day, d):
        sh = q.shift(c, uid, d) or st
        return day_figures(rows_by_day[d], sh["start_time"], sh["end_time"], idle_min)

    def by_day(uid, start):
        g = defaultdict(list)
        for r in q.activity(c, uid, start, day): g[r["date"]].append(r)
        return g

    name = f'{me["first_name"]} {me["last_name"]}'
    if day in off: return dict(employee=name, date=day, status=off[day])
    rows = by_day(user, since)
    hist = {d: f for d in sorted(rows) if (f := figures(user, rows, d))}
    if day not in hist: return dict(employee=name, date=day, status="Not enough data")
    f, past = hist[day], [hist[d] for d in sorted(hist) if d < day][-7:]
    tasks = q.tasks(c)

    metrics = {}
    for k in ("active", "attendance", "idle", "productivity", "focus", "late"):
        today, usual = f[k], avg(past, k)
        if k in ("active", "idle"):
            today, usual = mins(today), None if usual is None else mins(usual)
        metrics[k] = dict(today=today, avg_7=usual,
                          change=None if usual is None or today is None else round(today - usual, 1))

    apps = group(f["pieces"], lambda r: app_name(r["details"]))
    cat_total = defaultdict(float)
    for a, s in apps: cat_total[cats.get(a.lower(), "Unclassified")] += s
    ai = group([x for x in f["pieces"] if AI.search(x[2]["details"] or "")], lambda r: AI.search(r["details"]).group(0))

    def period(start):
        ds = [hist[d] for d in hist if start <= d <= day]
        worked, exp = sum(x["active"] for x in ds), sum(x["expected"] for x in ds)
        return dict(worked_min=mins(worked), expected_min=mins(exp),
                    late_days=sum(1 for x in ds if x["late"]),
                    short_days=sum(1 for x in ds if x["active"] < x["expected"]))

    hrs = hours(f)
    lunch = [g for g in f["gaps"] if 12 <= g[0].hour < 15 and (g[1] - g[0]).total_seconds() >= 1200]
    lunch = max(lunch, key=lambda g: g[1] - g[0]) if lunch else None
    low_by_hour = defaultdict(list)
    for x in list(hist.values())[:-1]:
        for h in hours(x):
            if 12 <= h["hour"] < 15: low_by_hour[h["hour"]].append(h["pct"])

    upcoming = []
    for t in safe(lambda: q.open_tasks(c, user)) or []:
        left = (t["target_date"] - day).days if t["target_date"] else None
        if left is None or left <= 7:
            upcoming.append(dict(task=t["task_title"], priority=t["priority"], due=t["target_date"], days_left=left))

    after_break = max(0, mins(f["idle"]) - BREAK_MIN)
    alerts = []
    if f["late"]: alerts.append(dict(type="late_start", value_min=f["late"], limit_min=GRACE_MIN, this_week=period(week)["late_days"]))
    if after_break > IDLE_LIMIT_MIN: alerts.append(dict(type="idle_after_break", value_min=after_break, limit_min=IDLE_LIMIT_MIN))
    if any(h["level"] == "low" for h in hrs): alerts.append(dict(type="low_hours", hours=[h["hour"] for h in hrs if h["level"] == "low"]))

    prev = past[-1] if past else None
    recent = [hist[d] for d in sorted(hist) if d <= day][-7:]
    delays = [x["late"] for x in recent if x["late"]]
    streak = 0
    for d in sorted(hist, reverse=True):
        if d > day: continue
        if not hist[d]["late"]: break
        streak += 1
    main_task = group(f["pieces"], lambda r: r["task_id"])[0][0]
    main_apps = group([x for x in f["pieces"] if x[2]["task_id"] == main_task], lambda r: app_name(r["details"]))[:3]
    return dict(
        employee=name, date=day, status="ok",
        limits=dict(low=LOW, peak=PEAK, idle=IDLE_LIMIT_MIN, brk=BREAK_MIN, grace=GRACE_MIN),
        day_values={x: f[x] for x in ("efficiency", "arrive_min", "leave_min", "shift_start", "shift_end")},
        averages={x: avg(past, x) for x in ("efficiency", "arrive_min", "leave_min", "after_break")},
        month_days=[dict(date=str(d), worked_min=mins(x["active"]), expected_min=mins(x["expected"]), late_min=x["late"])
                    for d, x in sorted(hist.items()) if month <= d <= day],
        summary_facts=dict(main_apps=[a for a, _ in main_apps], late_streak=streak, recent_days=len(recent),
                           late_days=len(delays), avg_delay=round(sum(delays) / len(delays)) if delays else 0),
        key_metrics=dict(metrics, arrival=clock(f["first"]), leaving=clock(f["last"]),
                         expected_min=mins(f["expected"]), idle_after_break_min=after_break),
        progress=dict(week=period(week), month=period(month)),
        rank=safe(lambda: rankings(c, user, day, week, month)),
        your_day=dict(
            timeline=[dict(type="break" if g == lunch else "idle", start=clock(g[0]), end=clock(g[1]), min=mins((g[1]-g[0]).total_seconds())) for g in f["gaps"]],
            tasks=[dict(task=tasks.get(i, {}).get("task_title", "No task selected"), project=tasks.get(i, {}).get("project_name"),
                        priority=tasks.get(i, {}).get("priority"), status=tasks.get(i, {}).get("status"),
                        due=tasks.get(i, {}).get("target_date"), min=mins(s)) for i, s in group(f["pieces"], lambda r: r["task_id"])],
            window_titles=[t for t, _ in group(f["pieces"], lambda r: r["details"])[:15]]),
        top_activities=dict(apps=[dict(app=a, category=cats.get(a.lower(), "Unclassified"), min=mins(s), share=round(100*s/f["active"])) for a, s in apps[:8]],
                            categories={k: mins(v) for k, v in cat_total.items()}),
        ai_usage=dict(total_min=mins(sum(s for _, s in ai)), tools={a: mins(s) for a, s in ai}),
        idle=dict(total_min=mins(f["idle"]), after_break_min=after_break, intervals=len(f["gaps"]),
                  top_3=[dict(start=clock(a), end=clock(b), min=mins((b-a).total_seconds())) for a, b in sorted(f["gaps"], key=lambda g: g[0]-g[1])[:3]]),
        hours=hrs,
        break_tip_hour=min(low_by_hour, key=lambda h: sum(low_by_hour[h])/len(low_by_hour[h])) if low_by_hour else None,
        tasks_due=upcoming, alerts=alerts,
        trend=dict(active_min=mins(f["active"]), previous_day_min=mins(prev["active"]) if prev else None,
                   average_min=metrics["active"]["avg_7"], days_in_average=len(past)))

