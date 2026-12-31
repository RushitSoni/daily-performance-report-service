"""Runs only the hand-picked doubtful rows through the current prompt. Needs Ollama, not the database.

    python scripts/check_flagged.py

flagged_samples.json holds what the model was sent for each row in an earlier run, plus the expected label.
"""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app.llm import worksplit as w

def main():
    rows = json.loads((HERE / "flagged_samples.json").read_text(encoding="utf-8"))
    groups = {}
    for r in rows:
        item = dict(key=(r["department"], r.get("task", ""), r["activity"]), note=r.get("task_note", ""),
                    product=r.get("company_project", ""), before=r.get("before", ""), after=r.get("after", ""))
        groups.setdefault(r["department"], []).append((r, item))
    for department, group in groups.items():
        print(f"asking the model: {department} ({len(group)} rows)", flush=True)
        if not w._label([item for _, item in group]): sys.exit("The model gave no answer. Is Ollama running?")

    wrong = 0
    print(f"\n{'result':7}{'expected':10}{'got':10}department | title")
    for group in groups.values():
        for r, item in group:
            got = w._cache[item["key"]]
            wrong += got != r["expected"]
            print(f"{'ok' if got == r['expected'] else 'WRONG':7}{r['expected']:10}{got:10}{r['department']} | {r['activity'][:70]}")
    print(f"\n{len(rows) - wrong} of {len(rows)} match the expected label")

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # some titles have characters a Windows console cannot show
    main()
