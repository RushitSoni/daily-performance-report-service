import os
from dotenv import load_dotenv
load_dotenv()
DB_URL = os.getenv("DB_URL", "")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.getenv("MODEL", "gemma4:26b")
TIMEOUT = int(os.getenv("LLM_TIMEOUT", "300"))
RETRIES = int(os.getenv("LLM_RETRIES", "1"))
NUM_CTX = int(os.getenv("NUM_CTX", "8192"))
TEMPERATURE = float(os.getenv("TEMPERATURE", "0.1"))
THINK = os.getenv("THINK", "false").lower() == "true"
TENANT = os.getenv("TENANT_NAME", "Spaculus Software (spac)")
# Targets with no database setting. Change them in .env.
TARGETS = {n: float(os.getenv(f"TARGET_{n.upper()}", "60")) for n in ("productivity", "focus", "efficiency")}
# No productivity, focus or efficiency score when active time is under this share of the day's required time.
MIN_SCORE_SHARE = float(os.getenv("MIN_SCORE_SHARE", "0.25"))
# Rank is by Work Score. To extend it, add a part here and give its value in metrics/report.py.
WORK_WEIGHTS = dict(attendance=0.5, punctuality=0.3, idle_control=0.2)
IDLE_ALERT_MIN = int(os.getenv("IDLE_ALERT_MIN", "30"))  # idle outside breaks before an alert
LATE_ZERO_MIN = 60                      # punctuality reaches 0 this many minutes late
IDLE_FULL_MIN, IDLE_ZERO_MIN = IDLE_ALERT_MIN, 120  # idle control: 100 up to the first, 0 from the second
WORK_TARGET = 60

# ---- Classification cache ----------------------------------------------------
# Labels are saved in a local file; the company database is only read.
LABEL_DB = os.getenv("LABEL_DB", "data/labels_v2.sqlite")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
# A saved title is reused for a different title only when BOTH similarities reach these.
NEAR_KEYWORD, NEAR_SEMANTIC = 0.9, 0.9

# ---- Score limits ------------------------------------------------------------
# idle_time and meeting_idle_max_minutes are NOT here: they are read from the
# settings table on every request. These limits have no database column.
PRODUCTIVITY_WEIGHTS = dict(work_share=0.85, task_match=0.15)
# A title matches its task when either is reached. Untested starting values.
TASK_MATCH_KEYWORD, TASK_MATCH_SEMANTIC, TASK_WORDS = 0.3, 0.65, 3
FOCUS_WEIGHTS = dict(deep_work=0.40, gap_minutes=0.25, gap_count=0.20, app_switches=0.10, task_switches=0.05)
DEEP_SESSION_MIN, DEEP_FULL_SHARE, NONWORK_BREAKS_SESSION_MIN = 120, 0.5, 5
# (score 100 up to, score 0 at)
GAP_MINUTES, GAP_COUNT, APP_SWITCHES_HOUR, TASK_SWITCHES_HOUR = (30, 120), (8, 20), (30, 80), (4, 12)
BLOCK_MIN, BLOCK_LEAST_SEC = 10, 120  # Activity blocks; shorter active time in a block is not judged
# type: (minimum coverage, minimum keys per block, minimum clicks + scrolls per block). None: not asked.
ACTIVITY_LIMITS = dict(coding=(0.6, 30, 20), design=(0.7, 30, 50), chat_docs=(0.6, 20, 20),
                       reading=(0.5, None, 20), meeting=(None, None, None), other=(0.5, 20, 20))
# A row longer than this is an imported summary with no timing, so Focus and Activity cannot be judged.
SUMMARY_ROW_SEC = 3600
