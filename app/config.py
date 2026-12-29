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
