import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


class Config:
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_USER = os.getenv("DB_USER", "")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DEPLOY_DB_NAME = os.getenv("DEPLOY_DB_NAME", "student_promotion_deployment")
    TRAIN_DB_NAME = os.getenv("TRAIN_DB_NAME", "student_promotion_lo2_lab")
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "")
    MODEL_PATH = os.getenv("MODEL_PATH", str(ROOT / "artifacts" / "student_promotion_pipeline.joblib"))
    ACADEMIC_YEAR = os.getenv("ACADEMIC_YEAR", "2025/2026")
    PASS_MARK = 50.0                                   # working threshold, NOT an official regulation
    # ---- session / cookie hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"   # set 1 behind HTTPS
    PERMANENT_SESSION_LIFETIME = 30 * 60               # 30-minute idle timeout
    SESSION_REFRESH_EACH_REQUEST = True
    WTF_CSRF_TIME_LIMIT = 3600
    MAX_CONTENT_LENGTH = 1 * 1024 * 1024
    MAX_FAILED_LOGINS = 5
    LOCKOUT_MINUTES = 15
    PAGE_SIZE = 15
    LOG_DIR = str(ROOT / "logs")

    @classmethod
    def validate(cls):
        problems = []
        if len(cls.SECRET_KEY) < 32:
            problems.append("FLASK_SECRET_KEY must be set to a random string of at least 32 characters (see .env.example)")
        if not cls.DB_USER:
            problems.append("DB_USER / DB_PASSWORD are not set (copy .env.example to .env)")
        if cls.DEPLOY_DB_NAME == cls.TRAIN_DB_NAME:
            problems.append("DEPLOY_DB_NAME must differ from TRAIN_DB_NAME - the training database must never be the operational database")
        return problems
