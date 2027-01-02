"""Fixes a wrong label. The correction is used for everyone in the same department and role,
and wins over code rules and the model.

    python scripts/correct_label.py --employee 304 --title "YouTube (web) : ..." --label non_work
    python scripts/correct_label.py --employee 304 --title "..." --remove
"""
import argparse, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine
from app import config
from app.data import queries as q
from app.llm import labels, worksplit

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--employee", type=int, required=True)
    ap.add_argument("--title", required=True, help="the window title, as the report shows it")
    ap.add_argument("--label", choices=("work", "non_work"))
    ap.add_argument("--type", default="other", choices=tuple(config.ACTIVITY_LIMITS))
    ap.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    if not a.remove and not a.label: ap.error("give --label or --remove")
    with create_engine(config.DB_URL).connect() as c:
        me = q.member(c, a.employee)
        department = worksplit.person(q.department(c, me["department_id"]), me["role"])
    if a.remove: labels.forget(department, a.title)
    else: labels.save(department, a.title, a.label, a.type, "human")
    print(f"{'Removed' if a.remove else 'Saved ' + a.label} for {department}: {labels.normalise(a.title)}")

if __name__ == "__main__":
    main()
