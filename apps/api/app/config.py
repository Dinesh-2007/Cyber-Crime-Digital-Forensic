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
