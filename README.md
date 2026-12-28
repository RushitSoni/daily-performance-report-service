# Daily Performance Report

One page: pick an employee and a date, then Generate. Code calculates every number; a local model (Ollama) writes all the descriptive text. Code checks that text and hides any field that fails. Reports are not saved.

## 1. Install (once)
- Python 3.10 or newer, MariaDB or MySQL, [Ollama](https://ollama.com), Git.
- `ollama pull qwen3.5:9b` then check the name with `ollama list`.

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
- Pick user 304, 2026-07-07: active 8h 43m, arrival 09:48, late 78 min, productivity 46%.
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
    sql/           new tables and read-only user

## Rules and assumptions
- Late Start, Idle Outside Breaks and Low Activity alerts follow fixed limits; the model writes their message. The model may add further alerts, with no limit on the count.
- Break, grace, low and peak limits and the idle gap come from `settings`; the idle alert limit (30 min) from `report_service.report_settings`.
- Focus = time on the longest task / active time.
- Idle = gaps between work rows of at least `settings.idle_time` minutes. Each active second is counted once.
- General windows are lunch 12:00-16:00 and tea 16:00-19:00, cut to the shift. A shift has a break only if it covers at least 1 hour of that window (see `app/metrics/windows.py`).
- Lunch = longest gap of 20+ minutes starting in the lunch window, counted up to the lunch allowance (45 min).
- Tea = longest gap starting in the tea window, counted up to the tea allowance (15 min).
- A part hour under 15 minutes is not marked peak or low and is not sent to the model.
- Facts sent to the model share one shape: value, goal, result, history. Break wording is used only when a break was found.
- Idle outside breaks = all gaps minus the lunch and tea actually found. Extra time over an allowance stays idle.
- Expected hours = shift length minus the allowances of the breaks that shift has. `user_breaks_daily` is used only by the break tip.
- Break tip: the 28 days before the report date; at least 5 days needed.
- Week, month and rank count only days that have activity.
- Review the starter app categories; browsers are marked Work.

## Before others use it
No login yet: keep it on 127.0.0.1. Add access control and limit database grants first.
