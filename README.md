# Daily Performance Report

One page: pick an employee and a date, then Generate. Code calculates every number and score; a local model (Ollama) labels new activity titles and writes the descriptive text. Code checks that text and hides any field that fails. Reports are not saved.

## 1. Install (once)
- Python 3.10 or newer, MariaDB or MySQL, [Ollama](https://ollama.com), Git.
- Ollama 0.21.1 or newer, then `ollama pull gemma4:26b` and check the name with `ollama list`.
- `ollama pull nomic-embed-text` (title similarity and task match).

## 2. Database
1. Use your existing database. To load a dump instead, create an empty database and import it: `mysql -u root -p your_db < dump.sql`
2. Open `sql/report_service.sql`, replace `your_db` and `choose_a_password`, then run it as admin (Workbench or `mysql -u root -p < sql/report_service.sql`).

## 3. Run
    python3 -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env               # then edit DB_URL
    uvicorn app.main:app --host 127.0.0.1 --port 8000

Open http://127.0.0.1:8000 . Without Ollama the figures still show, without the written text.

## 4. Check it
- `pip install pytest && python -m pytest -q`
- Pick user 304, 2026-07-07: active 8h 43m, arrival 09:48, not late (company hours 10:00 to 19:00).
- `python scripts/score_days.py --limit 30` writes the scores of recent days to a CSV, to compare with your own ranking.
- Time 10 reports and adjust `LLM_TIMEOUT` in `.env`.

## 5. GitHub
Create an empty **private** repository on GitHub, then in this folder:

    git init -b main
    git add .
    git status                         # .env and dumps must not be listed
    git commit -m "Daily report service"
    git remote add origin https://github.com/YOUR_NAME/report-service.git
    git push -u origin main

For each change: `git switch -c feature/name`, commit, `git push -u origin feature/name`, open a pull request. Tests run automatically.

## Layout
    app/api        routes              app/llm        Ollama calls and prompts
    app/data       all SQL             app/validate   output schema
    app/metrics    calculations                                  
    app/facts      facts for the model app/templates  report page
    sql/           optional read-only user

## Rules and assumptions
- The report has no separate Alerts section (unplugged; see `app/templates/report.html`). Code still raises the alerts and passes them to AI Insights. A High alert is always listed under Needs Improvement, in plain wording if the model leaves it out.
- Shift: only an assignment that is active and not deleted, on a shift that is active and not deleted, counts. If several cover the date, the one updated last in the database is used. Otherwise the company hours in `settings` apply. Shift timings are read as they are in the database now, also for past dates.
- One verdict for every judged figure: met and better = Good; met and worse = On target, no concern; missed and better = Improving, still short; missed and not better = Needs attention.
- Attendance stops at 100%, each day before averaging. Extra time is mentioned only in summaries.
- Break, grace, low and peak limits and the idle gap come from `settings`; the idle alert limit from `IDLE_ALERT_MIN` in `.env` (30).
- Productivity, Focus and Activity Score are calculated by code (`app/metrics/scores.py`) on every request. Limits are in `app/config.py`; `idle_time` and `meeting_idle_max_minutes` are read from `settings`. A part with no data is left out and its weight shared.
- No scores on leave, holidays or week offs, or below `MIN_SCORE_SHARE`. Imported summary rows (over 1 hour each) get no Focus or Activity Score.
- A call (mic or camera) without keyboard or mouse counts for up to `meeting_idle_max_minutes` at a stretch.
- Approved `time_requests` are not counted.
- Rank is by Work Score: 50% attendance, 30% punctuality, 20% idle control (weights in `app/config.py`). Days that owe no time are left out; week and month average the daily scores.
- Idle = gaps between work rows of at least `settings.idle_time` minutes. Each active second is counted once.
- General windows are lunch 12:00-16:00 and tea 16:00-19:00, cut to the shift. A shift has a break only if it covers at least 1 hour of that window (see `app/metrics/windows.py`).
- Lunch = longest gap of 20+ minutes starting in the lunch window, counted up to the lunch allowance (45 min).
- Tea = longest gap starting in the tea window, counted up to the tea allowance (15 min).
- A part hour under 15 minutes is not marked peak or low and is not sent to the model.
- Facts sent to the model share one shape: value, goal, result, history. Break wording is used only when a break was found.
- Idle outside breaks = all gaps minus the lunch and tea actually found. Extra time over an allowance stays idle.
- Expected hours = scheduled time (shift segments, or company hours) minus the allowances of the breaks it has. `user_breaks_daily` is used only by the break tip.
- Holidays (not optional ones), week offs and full-day approved leave owe no time. Half days and half-day leave owe half; `specific_time` leave reduces the day by its length. The halves split at the middle of the scheduled time.
- Work done on a day that owes no time is shown, with no late, short-hours or early-leave judgement.
- Time between split shifts, and on part-day leave, is not idle.
- No scores below `MIN_SCORE_SHARE` (default 0.25) of the day's required time.
- Break tip: the 28 days before the report date; at least 5 days needed.
- Week, month and rank count only days that have activity.
- Each activity title is labelled Work or Non-work; unclear ones count as Work. Every Non-work title is listed with its time. Empty browser tabs are always Work. Labels come from: your correction, a code rule, a saved title, a near match (keyword and semantic similarity both 0.9 or more), then the model. They are saved in `data/labels_v2.sqlite`; the company database is only read. Fix a wrong label with `scripts/correct_label.py`.

## Before others use it
No login yet: keep it on 127.0.0.1. Add access control and limit database grants first.
