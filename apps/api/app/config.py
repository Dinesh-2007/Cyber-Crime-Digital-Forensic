import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

ROOT_DIR = Path(__file__).resolve().parents[3]
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{ROOT_DIR / 'cybertrace.db'}")
STORAGE_ROOT = Path(os.getenv("STORAGE_ROOT", str(ROOT_DIR / "storage"))).expanduser().resolve()
MAX_FILE_BYTES = int(os.getenv("MAX_FILE_BYTES", str(40 * 1024 * 1024)))
MAX_FILES_PER_REQUEST = int(os.getenv("MAX_FILES_PER_REQUEST", "10"))
MAX_REQUEST_BYTES = int(os.getenv("MAX_REQUEST_BYTES", str(100 * 1024 * 1024)))
JWT_SECRET = os.getenv("JWT_SECRET", "local-development-secret-change-me")
DEMO_EMAIL = os.getenv("DEMO_EMAIL", "investigator@cybertrace.ai").strip().lower()
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "CyberTrace-Demo-2026")
CORS_ORIGINS = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if origin.strip()]
GROUND_TRUTH_ROOT = Path(os.getenv("GROUND_TRUTH_ROOT", str(ROOT_DIR / "data" / "ground_truth"))).resolve()
AI_IMAGE_PROVIDER = os.getenv("AI_IMAGE_PROVIDER", "auto").strip().lower()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_VISION_MODEL = os.getenv("OPENAI_VISION_MODEL", "gpt-4o-mini").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_VISION_MODEL = os.getenv("GEMINI_VISION_MODEL", "gemini-2.5-flash").strip()
AI_IMAGE_TIMEOUT_SECONDS = float(os.getenv("AI_IMAGE_TIMEOUT_SECONDS", "300"))
VIRUSTOTAL_API_KEY = os.getenv("VIRUSTOTAL_API_KEY", "").strip()
VIRUSTOTAL_ENABLED = os.getenv("VIRUSTOTAL_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
VIRUSTOTAL_TIMEOUT_SECONDS = float(os.getenv("VIRUSTOTAL_TIMEOUT_SECONDS", "15.0"))
RISK_SCORING_GEMINI_ENABLED = os.getenv("RISK_SCORING_GEMINI_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}

OCR_ENGINE = os.getenv("OCR_ENGINE", "paddle").strip().lower() or "paddle"
OCR_LANG = os.getenv("OCR_LANG", "en").strip() or "en"
OCR_TIMEOUT_SECONDS = float(os.getenv("OCR_TIMEOUT_SECONDS", "30"))
DEFAULT_PHONE_REGION = os.getenv("DEFAULT_PHONE_REGION", "IN").strip().upper() or "IN"
MAX_SCHEMA_SAMPLE_VALUES = int(os.getenv("MAX_SCHEMA_SAMPLE_VALUES", "5"))
SCHEMA_MAX_COLUMNS = int(os.getenv("SCHEMA_MAX_COLUMNS", "500"))
