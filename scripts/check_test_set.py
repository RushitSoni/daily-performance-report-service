"""Runs the whole test set through the current prompt. Needs Ollama, not the database.

    python scripts/check_test_set.py

Saves results.csv, wrong.csv, summary.txt and prompt.txt in a new folder under test_results.
"""
import csv, json, sys, time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from app import config
from app.llm import client, worksplit as w

COLS = ["result", "category", "expected", "got", "about", "department", "task", "activity", "company_project", "before", "after"]

def safe(v):
    """Stops Excel reading a window title as a formula."""
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v

def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        out = csv.DictWriter(f, COLS, extrasaction="ignore")
        out.writeheader()
        out.writerows({k: safe(str(r.get(k, ""))) for k in COLS} for r in rows)

def main():
    rows = json.loads((HERE / "test_set.json").read_text(encoding="utf-8"))
    groups = {}
    for r in rows:
        r["item"] = dict(key=(r["department"], r["task"], r["activity"]), note=r["task_note"],
                         product=r["company_project"], before=r["before"], after=r["after"])
        groups.setdefault(r["department"], []).append(r)
    about, ask = {}, client.ask
    def record(system, data, model, reject=None):
        """Keeps the model's topic for each title, to show why a row went wrong."""
        out = ask(system, data, model, reject=reject)
        got = {o["id"]: o["about"] for o in out or []}
        for a in data["activities"]:
            about[data["department"], a["task"], a["activity"]] = got.get(a["id"], "(skipped by the model)")
        return out
    client.ask = record
    start = time.time()
    for department, group in groups.items():
        print(f"asking the model: {department} ({len(group)} rows)", flush=True)
        if not w._label([r["item"] for r in group]): sys.exit("The model gave no answer. Is Ollama running?")
    for r in rows:
        r["got"] = w._cache[r["item"]["key"]]
        r["about"] = about.get((r["department"], r["task"], r["activity"][:w.TITLE_CHARS]), "")
        r["result"] = "ok" if r["got"] == r["expected"] else "WRONG"

    folder = ROOT / "test_results" / f"testset_{config.MODEL.replace(':', '-').replace('/', '-')}_{time.strftime('%Y%m%d-%H%M%S')}"
    folder.mkdir(parents=True, exist_ok=True)
    wrong = [r for r in rows if r["result"] == "WRONG"]
    write_csv(folder / "results.csv", rows)
    write_csv(folder / "wrong.csv", wrong)
    (folder / "prompt.txt").write_text(w.PROMPT, encoding="utf-8")

    total, ok = Counter(r["category"] for r in rows), Counter(r["category"] for r in rows if r["result"] == "ok")
    lines = [f"model: {config.MODEL}  temperature: {config.TEMPERATURE}  think: {config.THINK}",
             f"correct: {len(rows) - len(wrong)} of {len(rows)} ({100 * (len(rows) - len(wrong)) / len(rows):.1f}%)",
             f"work wrongly marked non_work: {sum(r['expected'] == 'work' for r in wrong)}",
             f"non_work wrongly marked work: {sum(r['expected'] == 'non_work' for r in wrong)}",
             f"seconds: {time.time() - start:.0f}", "", "correct by category:"]
    lines += [f"  {c}: {ok[c]} of {n}" for c, n in total.items()]
    lines += ["", "wrong rows:"] + [f"  [{r['category']}] expected {r['expected']}: {r['department']} | {r['activity'][:90]}" for r in wrong]
    text = "\n".join(lines) + "\n"
    (folder / "summary.txt").write_text(text, encoding="utf-8")
    print(f"\n{text}\nSaved in {folder}")

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # some titles have characters a Windows console cannot show
    main()
