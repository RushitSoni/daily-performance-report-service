"""Builds the facts JSON. Code calculates every number; the LLM only reads this."""
import json, logging, re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from app import config
from app.data import queries as q
from app.metrics import breaks as br
from app.metrics import windows as win

# Defaults only; build() replaces them with the database settings.
BREAK_MIN, GRACE_MIN, LOW, PEAK, IDLE_LIMIT_MIN = 60, 1, 30, 60, 30
LUNCH_MIN, TEA_MIN = 45, 15
AI = re.compile(r"chat ?gpt|claude|gemini|copilot|perplexity", re.I)

# Fixed alert limits. Change them here.
SHORT_PCT = 90        # active time under this share of expected time (High under 50)
EARLY_MIN = 30        # left this many minutes before shift end (High from 120)

def hm(m):
    h, m = divmod(int(m), 60)
    return f"{h}h {m}m" if h else f"{m}m"

def is_idle(r): return (r["details"] or "").startswith("Idle (app)")
def app_name(d):
    d = (d or "Unknown").replace("*", "")
    if "(web)" in d:
        b = re.search(r"(Google Chrome|Mozilla Firefox|Microsoft Edge|Brave|Safari)\s*$", d)
        if b: return b.group(1)
    return re.split(r"\s*\((?:app|web)\)", d)[0].strip() or "Unknown"
def mins(s): return round(s / 60)
def clock(t): return t.strftime("%H:%M")

def countable(rows, meeting_max, idle_min):
    """Rows that count as active time. A call (mic or camera) without keyboard or mouse counts for
    up to meeting_max minutes at a stretch, including rows the tracker marked idle.
    meeting_max is None when the setting is empty: no limit, and idle rows stay idle."""
    used, last = 0, None
    for r in rows:
        call = bool(r.get("mic") or r.get("cam"))
        if last and (r["time"] - last).total_seconds() >= idle_min * 60: used = 0
        last = r.get("endTime") or r["time"] + timedelta(seconds=r.get("seconds") or 0)
        if call and not r.get("inputs"):
            if meeting_max is not None and used >= meeting_max * 60: continue
            used += r.get("seconds") or 0
        else: used = 0
        if is_idle(r) and not (call and meeting_max is not None): continue
        yield r

def pieces(rows, meeting_max=None, idle_min=2):
    """Work rows as (start, end, row), each second counted once."""
    out, covered = [], None
    for r in countable(rows, meeting_max, idle_min):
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

def work_score(f):
    """0 to 100 for one day, from WORK_WEIGHTS. None when the day owes no time.
    A part with no value shares its weight among the others."""
    if not f["scheduled"] or f["attendance"] is None: return None
    spare = (config.IDLE_ZERO_MIN - f["after_break"]) / (config.IDLE_ZERO_MIN - config.IDLE_FULL_MIN)
    parts = dict(attendance=min(100, f["attendance"]),
                 punctuality=max(0, 100 * (1 - f["late"] / config.LATE_ZERO_MIN)),
                 idle_control=100 * min(1, max(0, spare)))
    used = {k: w for k, w in config.WORK_WEIGHTS.items() if parts.get(k) is not None}
    return round(sum(parts[k] * w for k, w in used.items()) / sum(used.values()), 1)

def rankings(c, user, day, week, month, figures):
    """Position among everyone active in the period: that day, that week so far, or that month so far."""
    rows = defaultdict(lambda: defaultdict(list))
    for r in q.activity_all(c, min(week, month), day): rows[r["user_id"]][r["date"]].append(r)
    scored = {(u, d): v for u, days in rows.items() for d in days
              if (f := figures(u, days, d)) and (v := work_score(f)) is not None}
    out = {}
    for period, start in (("today", day), ("week", week), ("month", month)):
        daily = defaultdict(list)
        for (uid, d), v in scored.items():
            if d >= start: daily[uid].append(v)
        score = {u: round(sum(v) / len(v), 1) for u, v in daily.items()}
        if user not in score: return None
        out[period] = dict(rank=1 + sum(v > score[user] for v in score.values()), of=len(score), score=score[user],
                           average=round(sum(score.values()) / len(score), 1), highest=max(score.values()))
    return out

def find_breaks(gaps, windows=None):
    """{gap index: (kind, break seconds)}. In each window, the longest gap that starts inside it
    (lunch needs 20+ minutes). Time over the allowance stays idle."""
    windows = win.GENERAL if windows is None else windows
    length = lambda i: (gaps[i][1] - gaps[i][0]).total_seconds()
    out = {}
    for kind, shortest, allowed in (("lunch", 20 * 60, LUNCH_MIN), ("tea", 0, TEA_MIN)):
        if kind not in windows: continue
        lo, hi = windows[kind]
        found = [i for i, g in enumerate(gaps) if i not in out
                 and lo <= g[0].hour * 60 + g[0].minute < hi and length(i) >= shortest]
        if found:
            i = max(found, key=length)
            out[i] = (kind, min(length(i), allowed * 60))
    return out

def overlap(a, b, spans):
    """Seconds of a to b that fall inside the spans."""
    return sum(max(0, (min(b, y) - max(a, x)).total_seconds()) for x, y in spans)

def without(a, b, spans):
    """The pieces of a to b that are outside the spans."""
    out = [(a, b)]
    for x, y in spans:
        out = [(s, e) for c, d in out for s, e in ((c, min(d, x)), (max(c, y), d)) if e > s]
    return out

def breaks_of(parts):
    """The breaks these hours have. A split shift's own gap already covers the break in its window."""
    spans = [(int(x.total_seconds() // 60), int(y.total_seconds() // 60)) for x, y in parts]
    gaps = [(a[1], b[0]) for a, b in zip(spans, spans[1:])]
    taken = {k for k, (lo, hi) in win.GENERAL.items() for a, b in gaps if min(b, hi) - max(a, lo) >= win.ROOM}
    return {k: v for x, y in spans for k, v in win.fit(x, y).items() if k not in taken}

def full_day(parts):
    """Required seconds of a whole day with these hours."""
    worked = sum((y - x).total_seconds() for x, y in parts)
    return max(0, worked - sum(dict(lunch=LUNCH_MIN, tea=TEA_MIN)[k] for k in breaks_of(parts)) * 60)

def min_active(plan, default_hours):
    """Least active seconds for a day to get a productivity score."""
    owed = full_day(plan["normal"]) * plan["share"] if plan["parts"] else 0
    return (owed or full_day([default_hours])) * config.MIN_SCORE_SHARE

def day_figures(rows, start_at, end_at, idle_min, plan=None, meeting_max=None):
    """start_at, end_at: the usual hours. plan: what this day owes (schedule.Calendar.plan)."""
    default_hours = (start_at, end_at)
    plan = plan or dict(share=1.0, label=None, parts=[default_hours], normal=[default_hours], away=[])
    p = pieces(rows, meeting_max, idle_min)
    if not p: return None
    first, last, active = p[0][0], p[-1][1], secs(p)
    day = first.date()
    midnight = datetime.combine(day, time())
    away = [(midnight + x, midnight + y) for x, y in plan["away"]]
    # Time on leave or between split shifts is not a gap.
    gaps = [g for x, y in zip(p, p[1:]) for g in without(x[1], y[0], away)
            if (g[1] - g[0]).total_seconds() >= idle_min * 60]
    idle = sum((e - s).total_seconds() for s, e in gaps)
    # Unscheduled time without activity, between first and last activity.
    free = [g for x, y in away for g in without(max(x, first), min(y, last), [(s, e) for s, e, _ in p])
            if (g[1] - g[0]).total_seconds() >= 60]
    scheduled = bool(plan["parts"])
    if scheduled: start_at, end_at = plan["parts"][0][0], plan["parts"][-1][1]
    windows = breaks_of(plan["parts"] or [default_hours])
    breaks = find_breaks(gaps, windows)
    expected = full_day(plan["normal"]) * plan["share"] if scheduled else 0
    # Whole minutes, as the arrival time is shown: 16:10:59 is 16:10, so 6h 10m late.
    late = (first.replace(second=0, microsecond=0) - (midnight + start_at)).total_seconds() / 60 if scheduled else 0
    by_task = group(p, lambda r: r["task_id"])
    # A very short day says nothing about productivity.
    least = min_active(plan, default_hours)
    return dict(pieces=p, gaps=gaps, first=first, last=last, active=active, idle=idle, expected=expected,
        late=round(late) if late > GRACE_MIN else 0,
        attendance=min(100, round(100 * active / expected, 1)) if expected > 0 else None,
        overtime=max(0, active - expected) if expected > 0 else 0,
        productivity=None, scorable=active >= least,
        min_active=least, scheduled=scheduled, label=plan["label"], free=free,
        share=plan["share"], idle_min=idle_min,
        focus=None, efficiency=None,
        # Counted from the day's own midnight, so a night shift can end past 24:00.
        arrive_min=first.hour * 60 + first.minute, leave_min=int((last - midnight).total_seconds() // 60),
        breaks=breaks, windows=windows, after_break=mins(idle - sum(s for _, s in breaks.values())),
        shift_start=int(start_at.total_seconds() // 60) if scheduled else first.hour * 60 + first.minute,
        shift_end=int(end_at.total_seconds() // 60) if scheduled else last.hour * 60 + last.minute)

# A partial hour shorter than this is too small to judge or compare.
COMPARE_MIN = 15

NIGHT_EXTRA = timedelta(hours=2)  # work this long after a night shift still belongs to it

def by_shift_day(rows, plan_of, until):
    """{day: rows}. After a shift that runs past midnight, the early rows of the next date belong to it."""
    out, ends = defaultdict(list), {}
    for r in rows:
        d = r["date"]
        before = d - timedelta(days=1)
        if before not in ends:
            parts = plan_of(before)["parts"]
            end = parts[-1][1] if parts else None
            ends[before] = datetime.combine(before, time()) + end + NIGHT_EXTRA if end and end > timedelta(days=1) else None
        if ends[before] and r["time"] < ends[before]: d = before
        if d <= until: out[d].append(r)
    return out

def hours(f):
    out, h = [], f["first"].replace(minute=0, second=0, microsecond=0)
    while h < f["last"]:
        a, b = max(h, f["first"]), min(h + timedelta(hours=1), f["last"])
        avail = (b - a).total_seconds() - overlap(a, b, f.get("free", []))
        used = sum(max(0, (min(e, b) - max(s, a)).total_seconds()) for s, e, _ in f["pieces"])
        pct = min(100, round(100 * used / avail)) if avail > 0 else 0
        out.append(dict(hour=h.hour, active_min=mins(used), available_min=mins(avail), pct=pct,
                        level="part_hour" if avail < COMPARE_MIN * 60 else
                        "peak" if pct >= PEAK else "low" if pct < LOW else "normal"))
        h += timedelta(hours=1)
    return out

def day_pct(f):
    """Active share of the time from first to last activity."""
    span = (f["last"] - f["first"]).total_seconds() - overlap(f["first"], f["last"], f.get("free", []))
    return round(100 * f["active"] / span) if span else None

def hour_name(h): return f"{h % 12 or 12}{'AM' if h < 12 else 'PM'}"

def peak_hours(f, past):
    """Today's hours with labels, break marks and the change from earlier days, plus a summary."""
    hrs = hours(f)
    usual = defaultdict(list)
    for x in past:
        for h in hours(x):
            if h["available_min"] >= COMPARE_MIN: usual[h["hour"]].append(h["pct"])

    # Mark each break on the one hour that holds most of it.
    marks = {}
    for i, (kind, _) in f["breaks"].items():
        a, b = f["gaps"][i]
        def overlap(n):
            start = a.replace(hour=hrs[n]["hour"], minute=0, second=0, microsecond=0)
            return (min(b, start + timedelta(hours=1)) - max(a, start)).total_seconds()
        marks[max(range(len(hrs)), key=overlap)] = kind

    full = [h for h in hrs if h["available_min"] >= 60] or hrs
    top = max(h["pct"] for h in full)
    for n, h in enumerate(hrs):
        label = hour_name(h["hour"])
        notes = [marks[n]] if n in marks else []
        if n == 0 and f["first"].minute: notes.append(f"from {f['first'].hour % 12 or 12}:{f['first'].minute:02d}")
        if n == len(hrs) - 1 and h["available_min"] < 60: notes.append(f"to {f['last'].hour % 12 or 12}:{f['last'].minute:02d}")
        u = usual.get(h["hour"])
        u = round(sum(u) / len(u)) if u and h["available_min"] >= COMPARE_MIN else None
        h.update(label=label + (f" ({', '.join(notes)})" if notes else ""), name=label,
                 brk=marks.get(n), best=h in full and h["pct"] == top,
                 usual=u, change=None if u is None else h["pct"] - u)

    best = [h for h in full if h["best"]]
    before = [v for x in past if (v := day_pct(x)) is not None]
    before = round(sum(before) / len(before)) if before else None
    today = day_pct(f)
    worst = min(full, key=lambda h: h["pct"])
    return hrs, dict(
        best_hour=best[0]["name"], best_pct=top, best_ties=len(best) - 1,
        peak_count=sum(h["level"] == "peak" for h in hrs),
        low=[h["name"] for h in hrs if h["level"] == "low"],
        lowest_hour=worst["name"], lowest_pct=worst["pct"], lowest_break=worst["brk"],
        day_pct=today, usual_pct=before,
        change=None if before is None or today is None else today - before,
        lunch_change=next((h["change"] for h in hrs if h["brk"] == "lunch"), None),
        days_compared=len(past))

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
    global BREAK_MIN, GRACE_MIN, LOW, PEAK, IDLE_LIMIT_MIN, LUNCH_MIN, TEA_MIN
    idle_min = st["idle_time"] or 2  # 2 only when the setting is empty
    meeting_max = st.get("meeting_idle_max_minutes")
    allowed = {("tea" if "tea" in b["name"].lower() else "lunch"): b["minutes"] for b in json.loads(st["breaks"] or "[]")}
    LUNCH_MIN, TEA_MIN = allowed.get("lunch", 45), allowed.get("tea", 15)
    BREAK_MIN = LUNCH_MIN + TEA_MIN
    GRACE_MIN = st["grace_time"] if st["grace_time"] is not None else 1
    LOW, PEAK = st["activity_threshold_low"] or 30, st["activity_threshold_high"] or 60
    IDLE_LIMIT_MIN = config.IDLE_ALERT_MIN
    month = day.replace(day=1)
    week = day - timedelta(days=day.weekday())
    since = min(month, day - timedelta(days=28))
    cal = q.calendar(c, st, since, day)
    default_hours = (st["start_time"], st["end_time"])

    def figures(uid, rows_by_day, d):
        return day_figures(rows_by_day[d], *default_hours, idle_min, cal.plan(uid, d), meeting_max)

    def by_day(uid, start):
        rows = q.activity(c, uid, start, day + timedelta(days=1))
        return by_shift_day(rows, lambda d: cal.plan(uid, d), day)

    name = f'{me["first_name"]} {me["last_name"]}'
    rows = by_day(user, since)
    hist = {d: f for d in sorted(rows) if (f := figures(user, rows, d))}
    # Work done on a leave, holiday or week off is still reported.
    if day not in hist:
        return dict(employee=name, date=day, status=cal.plan(user, day)["label"] or "Not enough data")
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
    past_apps = [dict(group(x["pieces"], lambda r: app_name(r["details"]))) for x in past]
    usual_min = lambda a: mins(sum(d.get(a, 0) for d in past_apps) / len(past_apps)) if past_apps else None
    category = lambda a: cats.get(a.lower(), "Unclassified").replace(" (AI)", "")
    ai_secs = lambda x: secs([p for p in x["pieces"] if AI.search(p[2]["details"] or "")])
    cat_total = defaultdict(float)
    for a, s in apps: cat_total[category(a)] += s
    ai = group([x for x in f["pieces"] if AI.search(x[2]["details"] or "")], lambda r: AI.search(r["details"]).group(0))

    def period(start):
        ds = [hist[d] for d in hist if start <= d <= day]
        worked, exp = sum(x["active"] for x in ds), sum(x["expected"] for x in ds)
        return dict(worked_min=mins(worked), expected_min=mins(exp),
                    late_days=sum(1 for x in ds if x["late"]),
                    short_days=sum(1 for x in ds if x["active"] < x["expected"]))

    hrs, hour_summary = peak_hours(f, past)
    blocks = []
    for i, (a, b) in enumerate(f["gaps"]):
        kind, used = f["breaks"].get(i, (None, 0))
        length = (b - a).total_seconds()
        blocks.append(dict(start=clock(a), end=clock(b), min=mins(length), kind=kind,
                           break_min=mins(used), idle_min=mins(length - used)))
    recent_days = day - timedelta(days=br.DAYS)
    # UNPLUGGED (Break Tip). To restore, uncomment the lines below and delete "tips = None".
    # tips = safe(lambda: br.suggest(
    #     [hist[d] for d in sorted(hist) if recent_days <= d < day], hours, dict(lunch=LUNCH_MIN, tea=TEA_MIN),
    #     q.logged_breaks(c, user, recent_days, day - timedelta(days=1)), f["windows"]))
    tips = None

    upcoming = []
    for t in safe(lambda: q.open_tasks(c, user)) or []:
        left = (t["target_date"] - day).days if t["target_date"] else None
        if left is None or left <= 7:
            upcoming.append(dict(task=t["task_title"], priority=t["priority"], due=t["target_date"], days_left=left))

    after_break = f["after_break"]
    # Usual and this-week values for each alert.
    this_week = [x for d, x in hist.items() if week <= d <= day]
    low_count = lambda x: sum(h["level"] == "low" for h in hours(x))
    usual_int = lambda v: None if v is None else round(v)
    alerts = []
    def alert(kind, high, level="Medium", **data):
        days = data.get("this_week", 0)
        alerts.append(dict(type=kind, level="High" if high or days >= 3 else level, **data))
    if f["late"]:
        alert("late_start", f["late"] >= 60, value_min=f["late"], limit_min=GRACE_MIN,
              usual_min=usual_int(avg(past, "late")), this_week=period(week)["late_days"])
    if after_break > IDLE_LIMIT_MIN:
        alert("idle_outside_breaks", after_break >= 2 * IDLE_LIMIT_MIN, value_min=after_break, limit_min=IDLE_LIMIT_MIN,
              usual_min=usual_int(avg(past, "after_break")),
              this_week=sum(x["after_break"] > IDLE_LIMIT_MIN for x in this_week))
    low_hours = [h["hour"] for h in hrs if h["level"] == "low"]
    if low_hours:
        alert("low_hours", len(low_hours) >= 3, hours=low_hours, limit_pct=LOW,
              usual_count=round(sum(map(low_count, past)) / len(past), 1) if past else None,
              this_week=sum(low_count(x) > 0 for x in this_week))

    short = lambda x: x["expected"] > 0 and 100 * x["active"] < SHORT_PCT * x["expected"]
    if short(f):
        alert("short_hours", 2 * f["active"] < f["expected"], value=hm(mins(f["active"])),
              limit=hm(mins(f["expected"])), this_week=sum(map(short, this_week)))
    early = lambda x: x["shift_end"] - x["leave_min"]
    if early(f) >= EARLY_MIN:
        alert("early_leave", early(f) >= 120, value=hm(early(f)), limit=hm(EARLY_MIN),
              this_week=sum(early(x) >= EARLY_MIN for x in this_week))
    overdue = sum((t["days_left"] or 0) < 0 for t in upcoming)
    undated = sum(t["days_left"] is None for t in upcoming)
    if overdue: alert("overdue_tasks", True, value=str(overdue), limit="0")
    if undated: alert("undated_tasks", False, level="Low", value=str(undated), limit="0")
    alerts.sort(key=lambda a: ("High", "Medium", "Low").index(a["level"]))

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
    from app.llm import worksplit  # imported here: it uses the helpers above
    dept = safe(lambda: q.department(c, me["department_id"]))
    return dict(
        # UNPLUGGED (Your Rank). To restore, uncomment the next line and delete "rank=None".
        # rank=safe(lambda: rankings(c, user, day, week, month, figures)),
        rank=None,
        activity_entries=worksplit.entries(f["pieces"], tasks, worksplit.person(dept, me.get("role")),
                                           safe(lambda: q.project_names(c)) or ()),
        score_input=dict(figures=f, tasks=tasks, scorable=f["scorable"], scheduled=f["scheduled"], label=f["label"],
                         short_note=f"Not scored: less than {hm(mins(f['min_active']))} of active time.",
                         flags=safe(lambda: q.flagged_blocks(c, user, day)) or []),
        scorable=f["scorable"],
        employee=name, date=day, status="ok",
        recent_days=[dict(date=str(x["first"].date()), active_min=mins(x["active"]), idle_min=x["after_break"], late_min=x["late"])
                     for x in past + [f]],
        day_type=f["label"], scheduled=f["scheduled"], min_score_min=mins(f["min_active"]),
        off_blocks=[dict(start=clock(a), end=clock(b)) for a, b in f["free"]],
        limits=dict(low=LOW, peak=PEAK, idle=IDLE_LIMIT_MIN, brk=BREAK_MIN, lunch=LUNCH_MIN, tea=TEA_MIN, grace=GRACE_MIN),
        break_kinds=list(f["windows"]),
        day_values={x: f[x] for x in ("efficiency", "arrive_min", "leave_min", "shift_start", "shift_end")},
        averages={x: avg(past, x) for x in ("efficiency", "arrive_min", "leave_min", "after_break")},
        month_days=[dict(date=str(d), worked_min=mins(x["active"]), expected_min=mins(x["expected"]), late_min=x["late"])
                    for d, x in sorted(hist.items()) if month <= d <= day],
        summary_facts=dict(main_apps=[a for a, _ in main_apps], late_streak=streak, recent_days=len(recent),
                           late_days=len(delays), avg_delay=round(sum(delays) / len(delays)) if delays else 0),
        key_metrics=dict(metrics, arrival=clock(f["first"]), leaving=clock(f["last"]),
                         expected_min=mins(f["expected"]), idle_after_break_min=after_break,
                         overtime_min=mins(f["overtime"])),
        progress=dict(week=period(week), month=period(month)),
        your_day=dict(
            timeline=blocks,
            tasks=[dict(task=tasks.get(i, {}).get("task_title", "No task selected"), project=tasks.get(i, {}).get("project_name"),
                        priority=tasks.get(i, {}).get("priority"), status=tasks.get(i, {}).get("status"),
                        due=tasks.get(i, {}).get("target_date"), min=mins(s)) for i, s in group(f["pieces"], lambda r: r["task_id"])],
            window_titles=[t for t, _ in group(f["pieces"], lambda r: r["details"])[:15]]),
        top_activities=dict(apps=[dict(app=a, category=category(a), sec=s, min=mins(s), share=round(100*s/f["active"]), avg_min=usual_min(a)) for a, s in apps],
                            categories={k: mins(v) for k, v in cat_total.items()}),
        ai_usage=dict(total_min=mins(sum(s for _, s in ai)), tools={a: mins(s) for a, s in ai},
                      share=round(100 * sum(s for _, s in ai) / f["active"]),
                      avg_min=mins(sum(ai_secs(x) for x in past) / len(past)) if past else None),
        idle=dict(total_min=mins(f["idle"]), after_break_min=after_break, intervals=len(f["gaps"]),
                  blocks=blocks, top_3=sorted(blocks, key=lambda x: -x["min"])[:3],
                  lunch_min=sum(x["break_min"] for x in blocks if x["kind"] == "lunch"),
                  tea_min=sum(x["break_min"] for x in blocks if x["kind"] == "tea")),
        hours=hrs,
        hour_summary=hour_summary,
        break_tips=tips,
        tasks_due=upcoming, alerts=alerts,
        trend=dict(active_min=mins(f["active"]), previous_day_min=mins(prev["active"]) if prev else None,
                   previous_date=str(prev["first"].date()) if prev else None,
                   average_min=metrics["active"]["avg_7"], days_in_average=len(past)))

