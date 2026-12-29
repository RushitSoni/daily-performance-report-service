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
# No productivity score or rank when active time is under this share of the day's required time.
MIN_SCORE_SHARE = float(os.getenv("MIN_SCORE_SHARE", "0.25"))
