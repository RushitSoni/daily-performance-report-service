import os
from dotenv import load_dotenv
load_dotenv()
DB_URL = os.getenv("DB_URL", "")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.getenv("MODEL", "qwen3.5:9b")
TIMEOUT = int(os.getenv("LLM_TIMEOUT", "90"))
RETRIES = int(os.getenv("LLM_RETRIES", "1"))
NUM_CTX = int(os.getenv("NUM_CTX", "8192"))
TEMPERATURE = float(os.getenv("TEMPERATURE", "0.1"))
THINK = os.getenv("THINK", "false").lower() == "true"
CHECK_NUMBERS = os.getenv("CHECK_NUMBERS", "false").lower() == "true"
TENANT = os.getenv("TENANT_NAME", "Spaculus Software (spac)")
# Targets with no database setting. Change them in .env.
TARGETS = {n: float(os.getenv(f"TARGET_{n.upper()}", "60")) for n in ("productivity", "focus", "efficiency")}
