"""Updates 3 expected labels, adds rows for the new prompt lines, and runs only the affected rows."""
import json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import config
from app.llm import worksplit as w

for line in ("AI assistants:", "Learning that suits the role", "Quizzes, contests", "Summer schools", "App messages"):
    if line not in w.PROMPT: sys.exit(f"Prompt is missing the line '{line}'. Edit app/llm/worksplit.py first.")

FILE = ROOT / "scripts" / "test_set.json"
rows = json.loads(FILE.read_text(encoding="utf-8"))

RELABEL = ["Master React JS", "Next JS Projects Tutorial", "Course: Learn to build an e-commerce"]
AFFECTED = RELABEL + [
    "FastAPI + Docker Tutorial", "Vector Stores in LangChain", "Unsloth Documentation", "Fine-tuning unsloth",
    "PHP Match Expression", "a match expression", "ERROR! Parse error", "PHP Loops", "Longest Common Suffix",
    "TOC Question Paper", "practical exam time table", "Earliest Finish Time", "Boring But Stable", "Resume Reading",
    "Hotel Example", "AI PROJECTS-1", "Google News", "moltbook", "golden letter", "Threshold anomalies",
    "intel uhd graphics", "YouTube Premium", "premium youtube"]

def tab(title): return f"{title} (web) : {title} - Google Chrome"
def yt(title): return f"**YouTube**(app) : {title} - YouTube - Google Chrome"

NEW = [
    ("work", tab("Google Gemini")), ("work", "**Chat GPT**(app) : ChatGPT - Google Chrome"),
    ("work", tab("Claude")), ("work", yt("Self Attention in Transformers | Deep Learning")),
    ("work", yt("Learn Fast API With This ONE Project")), ("work", tab("what is mase value - Google Search")),
    ("work", tab("Webhook vs API")), ("work", "Microsoft Word (app) : Opening - Word (Product Activation Failed)"),
    ("non_work", tab("Maximum Product Subarray - LeetCode")),
    ("non_work", tab("Unstop - Competitions, Quizzes, Hackathons")),
    ("non_work", yt("Amazon ML Summer School Registrations Open")),
    ("non_work", tab("Confirm Ticket - Train Ticket booking Online")),
    ("non_work", yt("Stock Market for Beginners | How to Invest")),
    ("non_work", tab("General Knowledge Quiz")),
]
have = {r["activity"] for r in rows}
for expected, activity in NEW:
    if activity not in have:
        rows.append(dict(category="assistant_and_learning", expected=expected,
                         department="Interns Department (Interns)", activity=activity,
                         task="test project: us birth rate predictor", task_note="", company_project="",
                         before="", after=""))
for r in rows:
    if any(s in r["activity"] for s in RELABEL): r["expected"] = "work"
FILE.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")

new = {a for _, a in NEW}
picked = [r for r in rows if r["activity"] in new or any(s in r["activity"] for s in AFFECTED)]
groups = {}
for r in picked:
    item = dict(key=(r["department"], r["task"], r["activity"]), note=r["task_note"],
                product=r["company_project"], before=r["before"], after=r["after"])
    groups.setdefault(r["department"], []).append((r, item))

lines, wrong, start = [], 0, time.time()
for department, group in groups.items():
    print(f"asking the model: {department} ({len(group)} rows)", flush=True)
    if not w._label([item for _, item in group]): sys.exit("The model gave no answer. Is Ollama running?")
    for r, item in group:
        got = w._cache[item["key"]]
        if got != r["expected"]:
            wrong += 1
            lines.append(f"  expected {r['expected']}, got {got}: {department} | {r['activity'][:90]}")
text = "\n".join([f"model: {config.MODEL}", f"correct: {len(picked) - wrong} of {len(picked)}",
                  f"seconds: {time.time() - start:.0f}", "wrong rows:"] + lines) + "\n"
out = ROOT / "test_results" / f"affected_{time.strftime('%Y%m%d-%H%M%S')}.txt"
out.parent.mkdir(exist_ok=True)
out.write_text(text, encoding="utf-8")
sys.stdout.reconfigure(errors="replace")
print(f"\n{text}\nSaved in {out}")
