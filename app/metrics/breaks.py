"""Break suggestion from the 4 weeks before the report date. Code picks the times; the model only words them."""
from statistics import median

DAYS, MIN_DAYS, MIN_DIP, FULL_HOUR = 28, 5, 5, 45
WINDOWS = (("lunch", 12, 16), ("tea", 16, 19))

def t12(m): return f"{m // 60 % 12 or 12}:{m % 60:02d} {'AM' if m < 720 else 'PM'}"

def usable(f):
    """Rows over 1 hour look like manual entries and would hide every quiet hour."""
    return all((e - s).total_seconds() <= 3600 for s, e, _ in f["pieces"])

def suggest(past, hours, allowance, logged=()):
    past = [f for f in past if usable(f)]
    out = dict(days=len(past), slots=[], logged=None)
    if len(past) < MIN_DAYS: return out
    if logged:
        out["logged"] = dict(days=len(logged), per_day=round(sum(x["break_count"] for x in logged) / len(logged), 1),
                             minutes=round(sum(x["break_minutes"] for x in logged) / len(logged)))
    per_day = [{h["hour"]: h["pct"] for h in hours(f) if h["available_min"] >= FULL_HOUR} for f in past]
    every = [v for d in per_day for v in d.values()]
    overall = round(sum(every) / len(every)) if every else 0

    for kind, lo, hi in WINDOWS:
        seen = {h: [d[h] for d in per_day if h in d] for h in range(lo, hi)}
        avg = {h: round(sum(v) / len(v)) for h, v in seen.items() if len(v) >= max(MIN_DAYS, len(past) / 2)}
        if not avg: continue

        def calls(h):
            return sum(any((r.get("mic") or r.get("cam")) and s.hour == h for s, _, r in f["pieces"]) for f in past)

        free = [h for h in avg if calls(h) < len(past) / 3] or list(avg)
        quiet = min(free, key=avg.get)
        dip = overall - avg[quiet] >= MIN_DIP
        starts = [f["gaps"][i][0].hour * 60 + f["gaps"][i][0].minute
                  for f in past for i, (k, _) in f["breaks"].items() if k == kind]
        usual = round(median(starts) / 5) * 5 if len(starts) >= 3 else None

        if dip and usual is not None and abs(usual - quiet * 60) <= 60: start = usual
        elif dip: start = quiet * 60
        elif usual is not None: start = usual
        else: continue

        lowest = sum(quiet in d and d[quiet] == min(d[h] for h in avg if h in d)
                     and d[quiet] < max(d[h] for h in avg if h in d) for d in per_day)
        out["slots"].append(dict(
            kind=kind, time=f"{t12(start)} to {t12(start + allowance[kind])}", minutes=allowance[kind],
            dip=dip, quiet_hour=quiet, quiet_pct=avg[quiet], day_pct=overall, lowest_days=lowest,
            usual_start=None if usual is None else t12(usual), break_days=len(starts), call_days=calls(quiet),
            hours=[dict(hour=h, pct=p, chosen=h == start // 60) for h, p in avg.items()]))
    return out

def hour_text(h): return f"{t12(h * 60)} to {t12(h * 60 + 60)}"

def template(tips):
    """Plain sentences, shown when the model gives no usable text."""
    text, n = {}, tips["days"]
    for s in tips["slots"]:
        why = []
        if s["dip"]:
            why.append(f"From {hour_text(s['quiet_hour'])} your activity averaged {s['quiet_pct']}%, against "
                       f"{s['day_pct']}% across the day. It was the lowest hour of that period on {s['lowest_days']} of {n} days.")
        if s["usual_start"]:
            why.append(f"You usually started this break around {s['usual_start']} ({s['break_days']} of {n} days).")
        if s["call_days"]:
            why.append(f"Calls were seen in that hour on {s['call_days']} of {n} days, so stay flexible.")
        text[f"{s['kind']}_tip"] = f"Consider your {s['kind']} break from {s['time']}."
        text[f"{s['kind']}_why"] = " ".join(why)
    return text

def facts(name, tips):
    """Ready-to-copy strings for the model."""
    n = tips["days"]
    out = dict(name=name, period="last 4 weeks", days_used=n, lunch=None, tea=None)
    for s in tips["slots"]:
        out[s["kind"]] = dict(
            suggested_time=s["time"], length=f"{s['minutes']} minutes",
            quieter_hour=hour_text(s["quiet_hour"]) if s["dip"] else None,
            activity_in_that_hour=f"{s['quiet_pct']}%" if s["dip"] else None,
            activity_across_the_day=f"{s['day_pct']}%",
            lowest_hour_on=f"{s['lowest_days']} of {n} days" if s["dip"] else None,
            usual_break_start=s["usual_start"],
            breaks_seen_on=f"{s['break_days']} of {n} days" if s["usual_start"] else None,
            calls_in_that_hour_on=f"{s['call_days']} of {n} days" if s["call_days"] else None)
    if tips["logged"]:
        g = tips["logged"]
        out["logged_breaks"] = dict(days=g["days"], breaks_a_day=g["per_day"], minutes_a_day=g["minutes"])
    return out
