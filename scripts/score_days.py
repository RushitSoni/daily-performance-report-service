"""Scores many recent employee-days into a CSV, to compare with your own ranking.

    python scripts/score_days.py --limit 30              # labels new titles with the model
    python scripts/score_days.py --limit 30 --no-model   # only titles already labelled

Fill the your_rank column by hand (1 = best day).
"""
import argparse, csv, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sqlalchemy import create_engine, text
from app import config
from app.llm import worksplit
from app.metrics import scores
from app.metrics.report import build

DAYS = text("""SELECT appuserId AS user_id, date FROM store_activity_level
  WHERE appuserId IN (SELECT id FROM members) AND COALESCE(ActivityDetails,'') NOT LIKE 'Idle (app)%'
  GROUP BY appuserId, date HAVING SUM(seconds) >= 4*3600 AND MAX(seconds) <= :summary
  ORDER BY date DESC, appuserId LIMIT :n""")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--no-model", action="store_true")
    a = ap.parse_args()
    engine, rows = create_engine(config.DB_URL), []
    with engine.connect() as c:
        days = c.execute(DAYS, dict(n=a.limit, summary=config.SUMMARY_ROW_SEC)).fetchall()
    for n, (user, day) in enumerate(days, 1):
        with engine.connect() as c: r = build(c, user, day)
        if r["status"] != "ok": continue
        split = worksplit.get(r["activity_entries"], not a.no_model)
        s = scores.compute(r["score_input"], split, not a.no_model)
        rows.append(dict(employee_id=user, employee=r["employee"], date=day,
                         productivity=s["productivity"], focus=s["focus"], activity=s["efficiency"], your_rank="",
                         **{f"{k}_detail": s["reasons"][n_] for k, n_ in
                            (("productivity", "productivity"), ("focus", "focus"), ("activity", "efficiency"))}))
        print(f"[{n}/{len(days)}] {r['employee']} {day}: productivity={s['productivity']} "
              f"focus={s['focus']} activity={s['efficiency']}", flush=True)
    if not rows: sys.exit("No days found.")
    out = ROOT / "test_results" / "scores.csv"
    out.parent.mkdir(exist_ok=True)
    if out.exists(): out = out.with_name("scores_new.csv")  # never overwrite hand-written ranks
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print(f"Saved {out}")

if __name__ == "__main__":
    main()
