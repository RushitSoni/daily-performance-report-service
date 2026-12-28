"""Checks the numbers in AI text against the numbers that code calculated.

A number must match in value AND type: a duration, a clock time, a percentage,
points, or a plain count. Numbers written as words ("four") are not checked.
"""
import re

TOKEN = re.compile(r"""
    (?P<time>(?<![\d.])\d{1,2}:\d{2}(?:\s?[AaPp][Mm]\b)?|(?<![\d.:])\d{1,2}\s?[AP]M\b)
  | (?P<hours>(?<![\d.])\d+(?:\.\d+)?\s?(?:h\b|hours?\b)(?:\s*(?:and\s+)?\d+\s?(?:m|mins?|minutes?)\b)?)
  | (?P<mins>(?<![\d.])\d+(?:\.\d+)?[\s-]?(?:m|mins?|minutes?)\b)
  | (?P<pct>\d+(?:\.\d+)?\s?(?:%|percent\b))
  | (?P<points>\d+(?:\.\d+)?\s(?:percentage\s)?points?\b)
  | (?P<number>\d+(?:\.\d+)?)
""", re.X)

def extract(text):
    """[(type, value, text as written)] for every number in the text."""
    found = []
    for m in TOKEN.finditer(text):
        kind, raw = m.lastgroup, m.group()
        n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", raw)]
        if kind == "time":
            hour, minute = int(n[0]), int(n[1]) if len(n) > 1 else 0
            half = re.search(r"[AaPp][Mm]", raw)
            if half: hour = hour % 12 + (12 if half.group().lower() == "pm" else 0)
            found.append(("time", hour * 60 + minute, raw))
        elif kind == "hours":
            found.append(("duration", n[0] * 60 + (n[1] if len(n) > 1 else 0), raw))
        elif kind == "mins":
            found.append(("duration", n[0], raw))
        else:
            found.append((kind, n[0], raw))
    return found

# Numeric facts have no unit in their value, so the key says what else they can be.
PERCENT_KEYS = {"score", "group_average_score", "top_score_in_group", "target_score", "low_score_limit"}

def allowed(facts, key=""):
    """Set of (type, value) that the AI is allowed to write."""
    if isinstance(facts, dict):
        out = set()
        for k, v in facts.items():
            out |= allowed(str(k).replace("_", " ")) | allowed(v, str(k))
        return out
    if isinstance(facts, (list, tuple)):
        return set().union(*(allowed(v, key) for v in facts))
    if facts is None or isinstance(facts, bool): return set()
    if isinstance(facts, (int, float)):
        v = abs(float(facts))
        out = {("number", v)}
        if "min" in key: out.add(("duration", v))
        if "hours" in key: out.add(("duration", v * 60))
        if key in PERCENT_KEYS or "pct" in key or "percent" in key: out.add(("pct", v))
        return out
    return {(kind, v) for kind, v, _ in extract(str(facts))}

def wrong_numbers(text, facts):
    """The numbers, as written, that do not match any calculated figure."""
    good = allowed(facts)
    return [raw for kind, v, raw in extract(text) if (kind, v) not in good]

def keep_good(value, is_bad):
    """Removes only the failing sentences. Returns None if nothing is left."""
    if isinstance(value, list):
        return [x for x in (keep_good(v, is_bad) for v in value) if x] or None
    sentences = re.split(r"(?<=[.!?])\s+", value.strip())
    return " ".join(s for s in sentences if s and not is_bad(s)) or None
