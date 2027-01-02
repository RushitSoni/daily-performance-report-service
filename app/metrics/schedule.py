"""How much work each employee owes on each day: shift, week offs, holidays and leave.
All times are timedeltas from midnight."""
import json
from collections import defaultdict
from datetime import datetime, timedelta

ZERO = timedelta()
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

def nth_week(day):
    """Override keys that apply to this date: "last" first, then 1 to 5."""
    keys = [str((day.day - 1) // 7 + 1)]
    if (day + timedelta(days=7)).month != day.month: keys.insert(0, "last")
    return keys

def kind(value):
    """'full', 'half' or 'off' from the words used in the settings. None means no change."""
    v = str(value or "").lower()
    return next((k for k in ("full", "half", "off") if v.startswith(k)), None)

def shift_day(shift, day):
    """(full/half/off, the shift's rule for this weekday)."""
    name = WEEKDAYS[day.weekday()]
    working = [d[:3] for d in json.loads(shift.get("working_days") or "[]")]
    rule = next((r for r in json.loads(shift.get("special_day_rules") or "[]") if r.get("day", "")[:3] == name), {})
    out = kind(rule.get("type")) or ("full" if not working or name in working else "off")
    for key in nth_week(day):
        if changed := kind((rule.get("overrides") or {}).get(key)): return changed, rule
    return out, rule

def company_day(schedule, day):
    """The same, from settings.work_schedule, for people without a shift."""
    name = WEEKDAYS[day.weekday()]
    rule = next((v for k, v in schedule.items() if k[:3] == name), {})
    for key in nth_week(day):
        if changed := kind(rule.get("oL" if key == "last" else f"o{key}")): return changed
    return kind(rule.get("base")) or "full"

def clock(text):
    h, m = map(int, str(text).split(":")[:2])
    return timedelta(hours=h, minutes=m)

def length(parts): return sum((b - a for a, b in parts), ZERO)

def halves(parts):
    """The moment at which half of the scheduled time has passed."""
    left = length(parts) / 2
    for a, b in parts:
        if b - a >= left: return a + left
        left -= b - a
    return parts[-1][1]

def cut(parts, lo, hi):
    """The scheduled parts without the time between lo and hi."""
    out = []
    for a, b in parts:
        if a < min(b, lo): out.append((a, min(b, lo)))
        if max(a, hi) < b: out.append((max(a, hi), b))
    return out

class Calendar:
    def __init__(self, settings, assignments=(), segments=(), holidays=(), leaves=(), stats=()):
        self.settings = settings
        self.schedule = json.loads(settings.get("work_schedule") or "{}")
        self.assignments, self.segments, self.leaves = defaultdict(list), defaultdict(list), defaultdict(list)
        # When several assignments cover a day, the one updated last in the database is used.
        latest = lambda a: (a.get("updated_at") or a.get("created_at") or datetime.min, a["id"])
        for a in sorted(assignments, key=latest, reverse=True):
            self.assignments[a["appuser_id"]].append(a)
        for s in sorted(segments, key=lambda s: (s["order_index"], s["id"])):
            self.segments[s["shift_id"]].append((s["start_time"], s["end_time"]))
        for l in leaves: self.leaves[l["employee_id"]].append(l)
        self.holidays = holidays
        self.stats = {(x["member_id"], x["date"]): x for x in stats}

    def plan(self, user, day):
        """parts: the hours to attend. normal: the hours of the whole day. share: how much of it is owed (0 to 1).
        away: time on leave or between split shifts, which is never counted as idle."""
        shift = next((a for a in self.assignments.get(user, ())
                      if a["start_date"] <= day and (a["end_date"] is None or a["end_date"] >= day)), None)
        parts, rule = [], {}
        if shift:
            day_kind, rule = shift_day(shift, day)
            parts = self.segments.get(shift["shift_id"]) or [(shift["start_time"], shift["end_time"])]
        else:
            day_kind = company_day(self.schedule, day)
        if not parts or None in parts[0]: parts = [(self.settings["start_time"], self.settings["end_time"])]
        # A part that ends before it starts runs past midnight.
        parts = [(a, b if b > a else b + timedelta(days=1)) for a, b in parts]
        away = [(a[1], b[0]) for a, b in zip(parts, parts[1:]) if b[0] > a[1]]
        label, share, normal = None, 1.0, list(parts)

        if day_kind == "half":
            share, label = 0.5, "Half Day"
            # Half of a normal company day, whatever hours the half day has.
            normal = [(self.settings["start_time"], self.settings["end_time"])]
            if rule.get("hdStart") and rule.get("hdEnd"):
                a, b = clock(rule["hdStart"]), clock(rule["hdEnd"])
                if b > a: parts, away = [(a, b)], []

        stat = self.stats.get((user, day), {})
        holiday = stat.get("is_holiday") or any(h["start_date"] <= day <= (h["end_date"] or h["start_date"])
                                                for h in self.holidays)
        leaves = [l for l in self.leaves.get(user, ()) if l["leave_from"] <= day <= l["leave_to"]]
        if holiday: share, label = 0.0, "Holiday"
        elif day_kind == "off": share, label = 0.0, "Week Off"
        elif leaves or stat.get("is_on_leave"):
            kinds = {l["duration"] for l in leaves}
            middle = halves(parts)
            off_halves = {k for k in ("first_half", "second_half") if k in kinds}
            # "half_day" does not say which half, so half is owed and no hours are cut.
            if kinds == {"half_day"}: share, label = share * 0.5, "Half Day Leave"
            # Anything that is not a part-day leave (full_day, older numeric values) is a full day.
            if kinds == {"half_day"}: pass
            elif not kinds or kinds - {"first_half", "second_half", "specific_time"} or len(off_halves) == 2:
                share, label = 0.0, "Leave"
            else:
                owed = length(parts)
                for half in off_halves:
                    lo, hi = (parts[0][0], middle) if half == "first_half" else (middle, parts[-1][1])
                    share -= 0.5
                    away.append((lo, hi))
                    parts = cut(parts, lo, hi)
                    label = "Half Day Leave"
                for l in leaves:
                    a, b = l["start_time"], l["end_time"]
                    if l["duration"] != "specific_time" or a is None or b is None or b <= a: continue
                    taken = length(parts) - length(cut(parts, a, b))
                    if not taken: continue
                    share -= taken / owed
                    away.append((a, b))
                    parts = cut(parts, a, b)
                    label = "Part Day Leave"
                share = max(0.0, share)
                if not parts: share, label = 0.0, "Leave"

        return dict(share=share, label=label, normal=normal, parts=parts if share else [], away=away if share else [])
