"""Small, pre-formatted facts for the model, so it copies and never calculates."""
import re
from collections import defaultdict
def hm(m):
    if m is None: return None
    h, m = divmod(abs(int(m)), 60)
    return f"{h}h {m}m" if h else f"{m}m"

def build_facts(r):
    k = r["key_metrics"]
    fmt = {"active": hm, "idle": hm, "late": lambda v: None if v is None else f"{v} min"}
    metrics = {n: {"today": fmt.get(n, lambda v: f"{v}%")(k[n]["today"]),
                   "usual": None if k[n]["avg_7"] is None else fmt.get(n, lambda v: f"{v}%")(k[n]["avg_7"])}
               for n in ("active", "attendance", "idle", "productivity", "focus", "late")}
    return {
        "name": r["employee"], "date": str(r["date"]), "arrival": k["arrival"], "leaving": k["leaving"],
        "expected": hm(k["expected_min"]), "metrics": metrics,
        "tasks": [{"task": t["task"], "priority": t["priority"], "time": hm(t["min"])} for t in r["your_day"]["tasks"][:5]],
        "apps": [{"app": a["app"], "time": hm(a["min"]), "usual": hm(a["avg_min"])} for a in r["top_activities"]["apps"][:6]],
        "ai": {"total": hm(r["ai_usage"]["total_min"]), "usual": hm(r["ai_usage"]["avg_min"]),
               "share_of_active": f'{r["ai_usage"]["share"]}%', "tools": {a: hm(m) for a, m in r["ai_usage"]["tools"].items()}},
        "idle_pattern": idle_pattern(r["idle"]["blocks"]),
        "ai_time": hm(r["ai_usage"]["total_min"]),
        "idle_blocks": [{"from": b["start"], "to": b["end"], "time": hm(b["min"]),
                         "type": b["kind"] or "idle", "idle_part": hm(b["idle_min"])} for b in r["idle"]["top_3"]],
        "breaks": {"lunch": hm(r["idle"]["lunch_min"]), "tea": hm(r["idle"]["tea_min"]),
                   "idle_after_break": hm(r["idle"]["after_break_min"])},
        "hours": [{"hour": f'{h["hour"]}:00', "active": f'{h["pct"]}%', "level": h["level"]} for h in r["hours"]],
        "due": [{"task": t["task"], "priority": t["priority"], "due": str(t["due"] or "no date")} for t in r["tasks_due"][:5]],
        "alerts": r["alerts"],
        "break_tip_hour": None if r["break_tip_hour"] is None else f'{r["break_tip_hour"]}:00',
    }

def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"

def join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]

def summary_lines(r):
    """Executive summary facts, written by code so the numbers are always right."""
    k, s = r["key_metrics"], r["summary_facts"]
    pct = k["attendance"]["today"]
    work = f'{r["employee"]} was active for {hm(k["active"]["today"])} of {hm(k["expected_min"])} expected'
    work += f" ({pct}%)." if pct is not None else "."
    t = r["your_day"]["tasks"][0]
    detail = hm(t["min"]) + (f', {t["priority"]} priority' if t["priority"] else "")
    apps = f', mainly in {join(s["main_apps"])}' if s["main_apps"] else ""
    work += f' Most time went to {t["task"]} ({detail}){apps}.'
    late = k["late"]["today"]
    start = f'Work started at {k["arrival"]}, ' + (f"{late} minutes late." if late else "on time.")
    if late:
        start += (f' This was the {ordinal(s["late_streak"])} late day in a row.' if s["late_streak"] > 1
                  else " The previous recorded day was on time." if s["recent_days"] > 1 else "")
    if s["late_days"]:
        start += (f' Late on {s["late_days"]} of the last {s["recent_days"]} recorded days,'
                  f' with an average delay of {s["avg_delay"]} minutes on those days.')
    return [work, start]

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
        rows.append(dict(name=name, today=show or fmt(today), avg=fmt(avg) if avg is not None else "—",
                         target=goal or (("≥ " if higher else "≤ ") + fmt(target) if target is not None else "—"),
                         change=change or "—", trend=trend, met=met, gap="" if met is None else "On target" if met else gap))

    mins_ = lambda x: hm(x)
    add("Active Time", k["active"]["today"], k["active"]["avg_7"], k["expected_min"], mins_, True, mins_)
    add("Attendance", k["attendance"]["today"], k["attendance"]["avg_7"], 100, pct, True, pct)
    late_by = v["arrive_min"] - v["shift_start"]
    add("Arrival", v["arrive_min"], a["arrive_min"], v["shift_start"], clock, False, mins_,
        met=late_by <= lim["grace"], gap=f"{hm(late_by)} after shift start", goal=clock(v["shift_start"]))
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

def metric_verdict(rows):
    judged = [x for x in rows if x["met"] is not None]
    missed = [x for x in judged if not x["met"]]
    lines = [f"{len(judged) - len(missed)} of {len(judged)} measures are on target."]
    better = [x["name"] for x in missed if x["trend"] == "good"]
    worse = [x["name"] for x in missed if x["trend"] == "bad"]
    if better: lines.append(f"Better than average but still off target: {join(better)}.")
    if worse: lines.append(f"Off target and worse than average: {join(worse)}.")
    return " ".join(lines)

def progress_line(r):
    p = r["progress"]["month"]
    pct = f' ({round(100 * p["worked_min"] / p["expected_min"])}%)' if p["expected_min"] else ""
    return (f'This month: {hm(p["worked_min"])} of {hm(p["expected_min"])}{pct}, with {p["late_days"]} late and '
            f'{p["short_days"]} short of {len(r["month_days"])} recorded days.')

def rank_summary(r, target):
    """Badge and verdict. A high position only counts as good when the score is good too."""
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
    gap = round(target - t["score"], 1)
    verdict = f'{ordinal(t["rank"])} of {t["of"]} today with a score of {t["score"]}%, '
    verdict += f'{gap} points below the {target:g}% target.' if gap > 0 else f'which meets the {target:g}% target.'
    if t["average"] < low:
        verdict += f' The whole group was low (average {t["average"]}%), so the position alone does not show strong work.'
    else:
        side = "above" if t["score"] > t["average"] else "below" if t["score"] < t["average"] else "level with"
        verdict += f' This is {side} the group average of {t["average"]}%.'
    return dict(badge=badge, tone=tone, verdict=verdict, target=target)


def day_line(r):
    """Longest work stretch, then the breaks and other idle time."""
    k, gaps = r["key_metrics"], r["your_day"]["timeline"]
    to_min = lambda t: int(t[:2]) * 60 + int(t[3:])
    edges = [k["arrival"]] + [t for g in gaps for t in (g["start"], g["end"])] + [k["leaving"]]
    a, z = max(zip(edges[::2], edges[1::2]), key=lambda x: to_min(x[1]) - to_min(x[0]))
    i = r["idle"]
    return (f'Longest work stretch: {a} to {z} ({hm(to_min(z) - to_min(a))}). '
            f'Lunch {hm(i["lunch_min"])}, tea {hm(i["tea_min"])}, other idle {hm(i["after_break_min"])}.')

def activities_line(r):
    """The app that moved most against its 7-day average."""
    apps = [a for a in r["top_activities"]["apps"] if a["avg_min"] is not None]
    if not apps: return "No earlier days to compare with yet."
    a = max(apps, key=lambda x: abs(x["min"] - x["avg_min"]))
    diff = a["min"] - a["avg_min"]
    if not diff: return "Time in the top apps matched the 7-day average."
    return f'Biggest change: {a["app"]} was {hm(diff)} {"above" if diff > 0 else "below"} its 7-day average.'

STOP = set("a an and the to of in on at is was were are be this that it with for which by as".split())

def drop_repeats(note, said):
    """Removes model sentences that restate a number or most of the words already on the page."""
    nums = lambda t: set(re.findall(r"\d+(?::\d+)?(?:\.\d+)?", t.replace("7-day", "")))
    words = lambda t: set(re.findall(r"[a-z]+", t.lower())) - STOP
    used_nums, used_words = nums(" ".join(said)), words(" ".join(said))
    keep = []
    for x in re.split(r"(?<=[.!?])\s+", note.strip()):
        w = words(x)
        if x and not nums(x) & used_nums and not (w and len(w & used_words) / len(w) >= 0.6):
            keep.append(x); used_words |= w
    return " ".join(keep)

def idle_pattern(blocks):
    """Clustered when every block starts within 2 hours, otherwise Scattered."""
    blocks = [x for x in blocks if x["idle_min"]]
    if not blocks: return "—"
    starts = [int(x["start"][:2]) * 60 + int(x["start"][3:]) for x in blocks]
    return "Clustered" if max(starts) - min(starts) <= 120 else "Scattered"

def idle_line(r):
    """The part of the day that held the most idle time."""
    part = defaultdict(int)
    for x in [x for x in r["idle"]["blocks"] if x["idle_min"]]:
        h = int(x["start"][:2])
        part["before 12:00" if h < 12 else "between 12:00 and 16:00" if h < 16 else "after 16:00"] += x["idle_min"]
    if not part: return "No idle time outside breaks."
    return f"Most idle time fell {max(part, key=part.get)}."

def ai_line(r):
    a = r["ai_usage"]
    if not a["tools"]: return "No AI tool use recorded today."
    usual = "" if a["avg_min"] is None else f' (7-day average: {hm(a["avg_min"])})'
    share = f'{a["share"]}%' if a["share"] else "under 1%"
    return f'AI tools: {hm(a["total_min"])}, {share} of active time{usual}.'

def against_usual(label, today, usual):
    if usual is None: return f"No earlier days to compare {label} with."
    diff = round(today - usual)
    if not diff: return f"{label} matched the 7-day average."
    return f'{label} was {hm(diff)} {"above" if diff > 0 else "below"} the 7-day average.'

def ai_only(note, tools, other_apps):
    """Keeps model sentences that are about AI tools and name no other app."""
    about = re.compile("|".join([r"\bAI\b"] + [re.escape(t) for t in tools]), re.I)
    return " ".join(x for x in re.split(r"(?<=[.!?])\s+", note.strip())
                    if about.search(x) and not any(a.lower() in x.lower() for a in other_apps))

def classify(apps, suggested):
    """Applies the model's choice to unclassified apps and returns (chosen, category minutes)."""
    pick = {str(k).lower(): v for k, v in suggested.items()}
    chosen, total = {}, defaultdict(float)
    for a in apps:
        v = str(pick.get(a["app"].lower(), "")).replace(" (AI)", "")
        if a["category"] == "Unclassified" and v in ("Work", "Non-work"): a["category"] = chosen[a["app"]] = v
        total[a["category"]] += a["sec"]
    return chosen, {k: round(v / 60) for k, v in total.items()}
