"""Productivity, Focus and Activity, calculated by code from labelled activity. Each 0 to 100."""
import re
from datetime import timedelta
from app import config
from app.llm import labels, worksplit
from app.metrics.report import app_name, secs

NAMES = ("productivity", "focus", "efficiency")  # "efficiency" is shown as Activity Score

def limit(value, bounds):
    """100 up to the first bound, 0 from the second, straight in between."""
    full, zero = bounds
    return 100 * min(1, max(0, (zero - value) / (zero - full)))

def weighted(parts, weights):
    """A part with no data is left out and the other weights are rescaled."""
    used = {k: weights[k] for k, v in parts.items() if v is not None}
    return round(sum(parts[k] * w for k, w in used.items()) / sum(used.values())) if used else None

def merge(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1], b)
        else: out.append([a, b])
    return out

def labelled(f, tasks, split):
    """(start, end, row, label dict) for every piece of active time."""
    out = []
    for s, e, r in f["pieces"]:
        t = tasks.get(r["task_id"], {})
        key = (worksplit.task_label(t.get("project_name"), t.get("task_title")), r["details"] or "Unknown")
        out.append((s, e, r, split["by_key"][key]))
    return out

# ---- Productivity ------------------------------------------------------------
STOP = set("the a an and or of to in on for with is are be this that from by at it new tab page home".split())
FILLER = re.compile(r"^(test|testing|task|other|dummy|demo|abc|xyz)+$")

def meaningful(text):
    return {t for t in labels.tokens(text or "") if len(t) > 1 and t not in STOP and not t.isdigit()}

def task_text(t):
    """The task's words, or None when it is too thin to compare (empty or placeholder text)."""
    description = " ".join(re.sub(r"<[^>]+>|&nbsp;", " ", t.get("description") or "").split())
    text = " ".join(x for x in (t.get("project_name"), t.get("task_title"), description) if x)
    real = lambda v: {w for w in meaningful(v) if not FILLER.match(w)}
    # The task's own words must say something too: a long project name does not describe "testing task".
    own = real(f"{t.get('task_title') or ''} {description}")
    return text[:600] if own and len(real(text)) >= config.TASK_WORDS else None

def task_match(rows, tasks, ask_model):
    """Share of comparable work time that fits its task. None when nothing can be compared,
    or when the embedding model is not available: keywords alone would punish unfairly."""
    pairs = []
    for s, e, r, x in rows:
        task = task_text(tasks.get(r["task_id"], {}))
        title = labels.normalise(r["details"])
        if x["label"] == "work" and task and len(meaningful(title)) >= config.TASK_WORDS:
            pairs.append((title, task, (e - s).total_seconds()))
    if not pairs: return None
    v = labels.vectors([t for p in pairs for t in p[:2]], ask_model)
    if any(title not in v or task not in v for title, task, _ in pairs): return None
    corpus = labels.Corpus({x for p in pairs for x in p[:2]})
    fits = sum(sec for title, task, sec in pairs
               if labels.cosine(v[title], v[task]) >= config.TASK_MATCH_SEMANTIC
               or corpus.share(" ".join(meaningful(title)), task) >= config.TASK_MATCH_KEYWORD)
    return 100 * fits / sum(p[2] for p in pairs)

def productivity(rows, tasks, ask_model):
    total = sum((e - s).total_seconds() for s, e, _, _ in rows)
    work = sum((e - s).total_seconds() for s, e, _, x in rows if x["label"] == "work")
    parts = dict(work_share=100 * work / total if total else None, task_match=task_match(rows, tasks, ask_model))
    return parts, weighted(parts, config.PRODUCTIVITY_WEIGHTS)

# ---- Focus -------------------------------------------------------------------
def deep_seconds(rows, idle_min):
    """Work seconds inside sessions of DEEP_SESSION_MIN or longer. A session ends at a gap,
    or when non-work runs for more than NONWORK_BREAKS_SESSION_MIN."""
    deep, start, last_work, last_end, work, away = 0.0, None, None, None, 0.0, 0.0
    def close():
        nonlocal deep, start, work, away
        if start and (last_work - start).total_seconds() >= config.DEEP_SESSION_MIN * 60: deep += work
        start, work, away = None, 0.0, 0.0
    for s, e, _, x in rows:
        if last_end and (s - last_end).total_seconds() >= idle_min * 60: close()
        last_end = e
        sec = (e - s).total_seconds()
        if x["label"] == "work":
            start, last_work, work, away = start or s, e, work + sec, 0.0
        else:
            away += sec
            if away > config.NONWORK_BREAKS_SESSION_MIN * 60: close()
    close()
    return deep

def focus(f, rows):
    active = secs(f["pieces"])
    work = sum((e - s).total_seconds() for s, e, _, x in rows if x["label"] == "work")
    # Gap time left after lunch and tea; leave and split-shift time was never a gap.
    extra = [(b - a).total_seconds() - f["breaks"].get(i, (None, 0))[1] for i, (a, b) in enumerate(f["gaps"])]
    gaps = [x for x in extra if x >= f["idle_min"] * 60]
    share = f["share"] or 1  # a half day has half the gap allowance
    hours = active / 3600
    names = [app_name(r["details"]) for _, _, r in f["pieces"]]
    ids = [r["task_id"] for _, _, r in f["pieces"]]
    changes = lambda v: sum(a != b for a, b in zip(v, v[1:])) / hours
    raw = dict(deep_work=100 * deep_seconds(rows, f["idle_min"]) / work if work else 0,
               gap_minutes=sum(gaps) / 60, gap_count=len(gaps), app_switches=changes(names),
               task_switches=changes(ids) if any(ids) else None)
    scaled = lambda b: (b[0] * share, b[1] * share)
    parts = dict(
        deep_work=min(100, raw["deep_work"] / config.DEEP_FULL_SHARE),
        gap_minutes=limit(raw["gap_minutes"], scaled(config.GAP_MINUTES)),
        gap_count=limit(raw["gap_count"], scaled(config.GAP_COUNT)),
        app_switches=limit(raw["app_switches"], config.APP_SWITCHES_HOUR),
        task_switches=None if raw["task_switches"] is None else limit(raw["task_switches"], config.TASK_SWITCHES_HOUR))
    return parts, weighted(parts, config.FOCUS_WEIGHTS), raw

# ---- Activity ----------------------------------------------------------------
def blocks(rows):
    """{block start: totals} for BLOCK_MIN-minute blocks of the clock."""
    size, out = config.BLOCK_MIN * 60, {}
    for s, e, r, x in rows:
        call = bool(r.get("mic") or r.get("cam"))
        if not call and not r.get("has_input", True): continue  # the input fields are empty
        a = s
        while a < e:
            key = a.replace(minute=a.minute - a.minute % config.BLOCK_MIN, second=0, microsecond=0)
            b = min(e, key + timedelta(seconds=size))
            sec = (b - a).total_seconds()
            part = min(1, sec / r["seconds"]) if r.get("seconds") else 0
            t = out.setdefault(key, dict(sec=0, covered=0, call=0, kb=0, pointer=0, types={}))
            t["sec"] += sec
            t["covered"] += sec if call or r.get("inputs") else 0
            t["call"] += sec if call else 0
            t["kb"] += (r.get("kb") or 0) * part
            t["pointer"] += ((r.get("clicks") or 0) + (r.get("scrolls") or 0)) * part
            t["types"][x["type"]] = t["types"].get(x["type"], 0) + sec
            a = b
    return out

def block_score(t):
    if 2 * t["call"] >= t["sec"]: return 100.0
    kind = max(t["types"], key=t["types"].get)
    coverage, keys, pointer = config.ACTIVITY_LIMITS.get(kind, config.ACTIVITY_LIMITS["other"])
    if coverage is None: coverage, keys, pointer = config.ACTIVITY_LIMITS["other"]  # a "meeting" with no call
    full = t["sec"] / (config.BLOCK_MIN * 60)  # a part block needs part of the counts
    counts = [t[k] / (n * full) for k, n in (("kb", keys), ("pointer", pointer)) if n]
    return 50 * (min(1, t["covered"] / t["sec"] / coverage) + min(1, max(counts)))

def flagged_seconds(pieces, log):
    """Active seconds that are flagged, each counted once. Cleared log blocks are not counted."""
    def span(x):
        start = x["block_start"]
        end = max(x["block_end"], start + timedelta(minutes=x["duration_minutes"] or 0))
        return x["day"] + start, x["day"] + end
    open_, cleared = ([span(x) for x in log if (x["status"] == "cleared") == c] for c in (False, True))
    total = 0.0
    for s, e, r in pieces:
        found = [(s, e)] if r.get("suspicious") else [(max(s, a), min(e, b)) for a, b in open_ if max(s, a) < min(e, b)]
        for a, b in merge(found):
            total += (b - a).total_seconds() - sum(max(0, (min(b, y) - max(a, x)).total_seconds())
                                                   for x, y in merge(cleared))
    return total

def activity(f, rows, log):
    found = [t for t in blocks(rows).values() if t["sec"] >= config.BLOCK_LEAST_SEC]
    if not found: return dict(input=None, flagged=0), None
    # Weighted by active time, so a two-minute block does not weigh as much as a full one.
    score = sum(block_score(t) * t["sec"] for t in found) / sum(t["sec"] for t in found)
    share = flagged_seconds(f["pieces"], log) / secs(f["pieces"])
    return dict(input=score, flagged=100 * share), round(score * (1 - share))

# ---- Together ----------------------------------------------------------------
def _part(name, value, weight):
    return f"{name} {'no data' if value is None else round(value)} ({weight:.0%})"

def compute(data, split, ask_model):
    """{name: score or None} with a plain-words account of each. data comes from metrics/report.py."""
    f, tasks = data["figures"], data["tasks"]
    none = dict.fromkeys(NAMES)
    if not data["scheduled"]:
        return dict(none, reasons=dict.fromkeys(NAMES, f"Not scored: {data['label'] or 'day off'}."))
    if not data["scorable"]:
        return dict(none, reasons=dict.fromkeys(NAMES, data["short_note"]))
    if not split:
        return dict(none, reasons=dict.fromkeys(NAMES, "Not scored: activities are not labelled yet."))
    rows = labelled(f, tasks, split)
    p_parts, p = productivity(rows, tasks, ask_model)
    w = config.PRODUCTIVITY_WEIGHTS
    reason = ", ".join(_part(n, p_parts[k], w[k]) for k, n in (("work_share", "Work share"), ("task_match", "Task match")))
    if split.get("review_min"): reason += f". {split['review_min']}m counted as work but needs review"
    out, reasons = dict(productivity=p), dict(productivity=reason + ".")
    if any((r.get("seconds") or 0) > config.SUMMARY_ROW_SEC for _, _, r in f["pieces"]):
        note = "Not scored: this day was imported as summary rows without timing."
        out.update(focus=None, efficiency=None)
        reasons.update(focus=note, efficiency=note)
        return dict(out, reasons=reasons)
    parts, out["focus"], raw = focus(f, rows)
    names = dict(deep_work="Deep work", gap_minutes="Gap time", gap_count="Gap count",
                 app_switches="App switching", task_switches="Task switching")
    reasons["focus"] = (", ".join(_part(n, parts[k], config.FOCUS_WEIGHTS[k]) for k, n in names.items())
        + f". {round(raw['deep_work'])}% of work was in {config.DEEP_SESSION_MIN // 60}h+ sessions; "
        f"{raw['gap_count']} gaps totalling {round(raw['gap_minutes'])}m outside breaks.")
    a, out["efficiency"] = activity(f, rows, data["flags"])
    reasons["efficiency"] = ("No input data recorded." if a["input"] is None else
        f"Input against the minimum for each kind of work {round(a['input'])}, less {round(a['flagged'])}% flagged for review.")
    return dict(out, reasons=reasons)

def apply(r, s):
    """Puts the scores into the report and raises the two score alerts."""
    r["score_reasons"] = s["reasons"]
    r["key_metrics"]["productivity"].update(today=s["productivity"])
    r["key_metrics"]["focus"].update(today=s["focus"])
    r["day_values"]["efficiency"] = s["efficiency"]
    for n in ("productivity", "efficiency"):
        target = config.TARGETS[n]
        if s[n] is not None and s[n] < target:
            r["alerts"].append(dict(type=f"low_{n}", level="High" if s[n] < r["limits"]["low"] else "Medium",
                                    value=f"{s[n]}%", limit=f"{target:g}%"))
    r["alerts"].sort(key=lambda a: ("High", "Medium", "Low").index(a["level"]))
