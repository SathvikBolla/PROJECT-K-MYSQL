import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    database: str
    username: str
    password: str
    tls_ca: str
    production: bool
    session_minutes: int

    @classmethod
    def from_env(cls):
        environment = os.getenv("PK_ENV", "development")
        if environment not in {"development", "production", "test"}:
            raise ValueError("Unsupported PK_ENV")
        database = os.getenv("PK_DB_NAME", "project_k_mysql")
        if database not in {"project_k_mysql", "project_k_mysql_test"}:
            raise ValueError("Use a dedicated Project K MySQL schema")
        minutes = int(os.getenv("PK_SESSION_MINUTES", "60"))
        if not 5 <= minutes <= 720:
            raise ValueError("PK_SESSION_MINUTES must be between 5 and 720")
        return cls(
            os.getenv("PK_DB_HOST", "127.0.0.1"),
            int(os.getenv("PK_DB_PORT", "33306")),
            database,
            os.getenv("PK_DB_USER", "project_k_app"),
            os.getenv("PK_DB_PASSWORD", ""),
            os.getenv("PK_DB_TLS_CA", ""),
            environment == "production",
            minutes,
        )
