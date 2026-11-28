import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Paths
PROJECT_ROOT = Path(__file__).parent
RUBRICS_DIR = PROJECT_ROOT / "rubrics"
PROBLEMS_DIR = PROJECT_ROOT / "problems"
DB_PATH = PROJECT_ROOT / "sessions.db"

# Gemini
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = "gemini-2.5-flash"

# Chrome DevTools
CHROME_DEBUG_PORT = 9222
CHROME_DEBUG_URL = f"http://localhost:{CHROME_DEBUG_PORT}"

# Session history
MAX_HISTORY_SESSIONS = 10
WEAKNESS_THRESHOLD = 3  # score below this is flagged as weak
