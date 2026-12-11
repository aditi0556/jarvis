"""Settings, loaded from the .env file next to this script."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

# --- Brain: Groq or Gemini (both have free tiers) ---
PROVIDERS = {
    "groq": {"base_url": "https://api.groq.com/openai/v1",
             "model": "openai/gpt-oss-120b",
             # tried in order if the configured model is retired
             "fallbacks": ["openai/gpt-oss-120b", "qwen/qwen3", "openai/gpt-oss-20b", "llama"]},
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
               "model": "gemini-2.5-flash",
               "fallbacks": ["gemini-flash-latest", "flash", "gemini"]},
}
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
if LLM_PROVIDER not in PROVIDERS:
    raise SystemExit(f"LLM_PROVIDER must be 'groq' or 'gemini', not '{LLM_PROVIDER}'.")

GROQ_API_KEY = os.getenv("GROQ_API_KEY") or os.getenv("LLM_API_KEY", "")  # LLM_API_KEY: older .env files
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

LLM_API_KEY = GROQ_API_KEY if LLM_PROVIDER == "groq" else GEMINI_API_KEY
LLM_BASE_URL = PROVIDERS[LLM_PROVIDER]["base_url"]
LLM_MODEL = os.getenv("LLM_MODEL") or PROVIDERS[LLM_PROVIDER]["model"]
LLM_FALLBACKS = PROVIDERS[LLM_PROVIDER]["fallbacks"]

# --- Speech to text: Groq Whisper (free), used with either brain ---
STT_API_KEY = GROQ_API_KEY
STT_BASE_URL = "https://api.groq.com/openai/v1"
STT_MODEL = os.getenv("STT_MODEL", "whisper-large-v3-turbo")

# --- Text to speech (Microsoft Edge voices, free, no key) ---
TTS_VOICE = os.getenv("TTS_VOICE", "en-GB-RyanNeural")

# --- About you ---
USER_NAME = os.getenv("USER_NAME", "")
HOME_CITY = os.getenv("HOME_CITY", "")

# --- Email (IMAP/SMTP with an app password) ---
EMAIL_ADDRESS = os.getenv("EMAIL_ADDRESS", "")
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD", "").replace(" ", "")  # Google shows it with spaces
IMAP_HOST = os.getenv("IMAP_HOST", "imap.gmail.com")
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))

# --- Dashboard ---
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "8765"))
