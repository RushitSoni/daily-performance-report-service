"""Tests only the Work / Non-work labelling, on every busy employee-day. No scores, no report text.

    python scripts/check_classification.py --limit 3     # quick check
    python scripts/check_classification.py               # all busy days, resumes if stopped
    python scripts/check_classification.py --sample      # 500 mixed activities (sql/classification_sample.sql)
    python scripts/check_classification.py --score path/to/review.csv
"""
import argparse, csv, hashlib, json, re, sys, time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx
from sqlalchemy import create_engine, text
from app import config
from app.data import queries as q
from app.llm import client, worksplit as w
from app.metrics.report import pieces

BUSY = text("""SELECT appuserId AS user_id, date FROM store_activity_level
  WHERE COALESCE(ActivityDetails,'') NOT LIKE 'Idle (app)%' AND appuserId IN (SELECT id FROM members)
  GROUP BY appuserId, date HAVING COUNT(DISTINCT ActivityDetails) >= :n ORDER BY date, appuserId""")

COLS = ["date", "employee_id", "department", "task", "title", "seconds", "before", "after",
        "about", "label", "source"]

def load_days(min_titles):
    """The busy days, prepared exactly as the report prepares them."""
    with create_engine(config.DB_URL).connect() as c:
        tasks, names, out = q.tasks(c), q.project_names(c), []
        for row in c.execute(BUSY, {"n": min_titles}).fetchall():
            user, day = row.user_id, row.date
            me = q.member(c, user)
            dept = w.person(q.department(c, me["department_id"]), me["role"])
            items = w.entries(pieces(q.activity(c, user, day, day)), tasks, dept, names)
            out.append((user, str(day), items))
    return out

SAMPLE = ROOT / "sql" / "classification_sample.sql"

def load_sample():
    """The fixed sample, grouped by department into batches of the app's size.
    Each unit is (department and role, batch number, items), in the place of (employee, date, items)."""
    sql = SAMPLE.read_text(encoding="utf-8").strip().rstrip(";")
    with create_engine(config.DB_URL).connect() as c:
        # no_parameters: the query's own % and : are not placeholders.
        rows = c.execution_options(no_parameters=True).exec_driver_sql(sql).mappings().all()
        known = w.products(q.project_names(c))
    groups = {}
    for r in rows:
        dept, task = w.person(r["department"], r["role"]), w.task_label(r["project"], r["task"])
        groups.setdefault(dept, []).append(dict(
            key=(dept, task, r["title"]), note=w.note(r["description"]), product=w.product_in(r["title"], known), sec=float(r["seconds"] or 0),
            before=r["before_title"], after=r["after_title"], user=r["user_id"], date=str(r["date"])))
    return [(dept, n // w.BATCH_ITEMS + 1, items[n:n + w.BATCH_ITEMS])
            for dept, items in groups.items() for n in range(0, len(items), w.BATCH_ITEMS)]

def check_ollama():
    try:
        r = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=10)
        r.raise_for_status()
        names = [m["name"] for m in r.json().get("models", [])]
    except Exception as e:
        sys.exit(f"Cannot reach Ollama at {config.OLLAMA_URL}: {e}")
    if config.MODEL not in names and f"{config.MODEL}:latest" not in names:
        sys.exit(f"Model {config.MODEL} is not installed. Installed: {', '.join(names) or 'none'}")

def meta_key(dept, task, title): return (dept, task, title[:w.TITLE_CHARS])

def recorder(meta, log):
    """Wraps the app's model call, to keep what _label() throws away: `about` and skipped ids."""
    real = client.ask
    def ask(system, data, model, reject=None):
        start = time.perf_counter()
        out = real(system, data, model, reject=reject)
        got = {o["id"]: o for o in out or []}
        for a in data["activities"]:
            k = meta_key(data["department"], a["task"], a["activity"])
            o = got.get(a["id"])
            meta[k] = (o["about"], "model") if o else ("", "defaulted" if out is not None else "failed")
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(seconds=round(time.perf_counter() - start, 1), sent=data, got=out),
                               default=str) + "\n")
        return out
    return ask

def safe(v):
    """Stops Excel reading a window title as a formula."""
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v

def write_csv(path, cols, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        out = csv.DictWriter(f, cols, extrasaction="ignore")
        out.writeheader()
        out.writerows({k: safe(v) for k, v in r.items()} for r in rows)

def save(folder, done, total):
    """results.csv: every activity of every day. review.csv: each different one once, to mark by hand."""
    rows = [r for day in done.values() for r in day]
    write_csv(folder / "results.csv", COLS, rows)
    unique = {}
    for r in rows:
        key = (r["department"], r["task"], r["title"])
        u = unique.setdefault(key, dict(r, seconds=0, times=0, correct_label=""))
        u["seconds"] += r["seconds"]
        u["times"] += 1
    review = sorted(unique.values(), key=lambda r: (r["label"] != "non_work", str(r["department"]), -r["seconds"]))
    cols = ["department", "task", "title", "about", "label", "correct_label", "source", "seconds", "times"]
    # Never overwrite a file that may hold hand-written marks.
    target = folder / "review.csv"
    if target.exists():
        with target.open(encoding="utf-8-sig", newline="") as f:
            if any((x.get("correct_label") or "").strip() for x in csv.DictReader(f)):
                target = folder / "review_new.csv"
    write_csv(target, cols, review)

    labels, sources = Counter(r["label"] for r in unique.values()), Counter(r["source"] for r in unique.values())
    lines = [f"model: {config.MODEL}", f"days or batches done: {len(done)} of {total}", f"activity rows: {len(rows)}",
             f"different activities: {len(unique)}", f"labels: {dict(labels)}", f"sources: {dict(sources)}", "",
             "department: work / non_work minutes"]
    for d in sorted({str(r["department"]) for r in rows}):
        sec = Counter()
        for r in rows:
            if str(r["department"]) == d: sec[r["label"]] += r["seconds"]
        lines.append(f"  {d}: {round(sec['work'] / 60)} / {round(sec['non_work'] / 60)}")
    (folder / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

def score(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        sep = ";" if ";" in f.readline().split("title")[0] else ","  # Excel may save with ;
        f.seek(0)
        rows = list(csv.DictReader(f, delimiter=sep))
    marked = []
    for r in rows:
        v = re.sub(r"[\s-]+", "_", (r.get("correct_label") or "").strip().lower())
        if v in ("work", "non_work") and r["label"] in ("work", "non_work"): marked.append((r["label"], v, r))
    if not marked: sys.exit("No rows have correct_label set to work or non_work.")
    pairs = Counter((got, want) for got, want, _ in marked)
    right = pairs["work", "work"] + pairs["non_work", "non_work"]
    print(f"marked: {len(marked)}  correct: {right}  accuracy: {100 * right / len(marked):.1f}%")
    print(f"work wrongly marked non_work: {pairs['non_work', 'work']}")
    print(f"non_work missed (marked work): {pairs['work', 'non_work']}")
    for got, want, r in marked:
        if got != want: print(f"  [{r['department']}] {got} -> should be {want}: {r['title'][:100]}")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, help="only the first N busy days (or sample batches)")
    ap.add_argument("--sample", action="store_true", help="test the fixed sample instead of the busy days")
    ap.add_argument("--min-titles", type=int, default=10, help="titles that make a day busy (default 10)")
    ap.add_argument("--score", metavar="CSV", help="accuracy of a hand-marked review.csv")
    args = ap.parse_args()
    if args.score: return score(args.score)

    check_ollama()
    if args.sample:
        days = load_sample()
        print(f"{sum(len(x[2]) for x in days)} sampled activities in {len(days)} batches")
    else:
        days = load_days(args.min_titles)
        print(f"{len(days)} busy employee-days found")
    if args.limit: days = days[:args.limit]

    # A new folder whenever the labelling code or model changes, so runs are never mixed.
    tag = hashlib.sha1((Path(w.__file__).read_text(encoding="utf-8") + config.MODEL + (SAMPLE.read_text(encoding="utf-8") if args.sample else "")).encode()).hexdigest()[:8]
    folder = ROOT / "test_results" / f"{'sample_' if args.sample else ''}{re.sub(r'[^A-Za-z0-9.]+', '-', config.MODEL)}_{tag}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "prompt.txt").write_text(w.PROMPT, encoding="utf-8")

    progress, done, meta = folder / "progress.jsonl", {}, {}
    if progress.exists():
        for line in progress.read_text(encoding="utf-8").splitlines():
            try: x = json.loads(line)
            except ValueError: continue  # a line cut off when the run was stopped
            done[x["user"], x["date"]] = x["rows"]
            for r in x["rows"]:
                if r["source"] == "failed": continue
                key = (r["department"], r["task"], r["title"])
                w._cache[key] = r["label"]
                meta[meta_key(*key)] = (r["about"], r["source"])

    client.ask = recorder(meta, folder / "calls.jsonl")
    start = time.perf_counter()
    for n, (user, day, items) in enumerate(days, 1):
        old = done.get((user, day))
        if old and not any(r["source"] == "failed" for r in old): continue
        w._label(items)  # the app's own batching, prompt, retry and new-tab rule
        rows = []
        for x in items:
            dept, task, title = x["key"]
            label = w._cache.get(x["key"])
            about, source = meta.get(meta_key(dept, task, title), ("", "new-tab rule" if w.BLANK.search(title) else "failed"))
            rows.append(dict(date=x.get("date", day), employee_id=x.get("user", user), department=dept, task=task, title=title,
                             seconds=round(x["sec"]), before=x["before"], after=x["after"], about=about,
                             label=label or "", source=source if label else "failed"))
        done[user, day] = rows
        with progress.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(user=user, date=day, rows=rows)) + "\n")
        save(folder, done, len(days))
        failed = sum(r["source"] == "failed" for r in rows)
        name = f"{user} batch {day}" if args.sample else f"employee {user} {day}"
        print(f"[{n}/{len(days)}] {name}: {len(rows)} activities, "
              f"{sum(r['label'] == 'non_work' for r in rows)} non_work, {failed} failed "
              f"({time.perf_counter() - start:.0f}s elapsed)", flush=True)
    save(folder, done, len(days))
    print(f"\n{(folder / 'summary.txt').read_text(encoding='utf-8')}\nSaved in {folder}")

if __name__ == "__main__":
    main()
