import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from backend.routing.provider_config import ProviderConfig
from backend.security.write_policy import WritePolicy

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    database: str
    username: str
    password: str = field(repr=False)
    tls_ca: str
    production: bool
    write_policy: WritePolicy
    writer_username: str = ""
    writer_password: str = field(default="", repr=False)
    ml_enabled: bool = False
    ml_artifacts: str = ""
    providers: ProviderConfig = field(default_factory=ProviderConfig)
    editor_password_hash: str = field(default="", repr=False)

    @classmethod
    def from_env(cls):
        environment = os.getenv("PK_ENV", "development")
        if environment not in {"development", "production", "test"}:
            raise ValueError("Unsupported PK_ENV")
        database = os.getenv("PK_DB_NAME", "project_k_mysql")
        if database not in {"project_k_mysql", "project_k_mysql_test", "project_k_mysql_demo"}:
            raise ValueError("Use a dedicated Project K MySQL schema")
        production = environment == "production"
        write_policy = WritePolicy.configure(
            os.getenv("PK_WRITE_MODE", "disabled"),
            os.getenv("PK_WRITE_ORIGIN", ""),
            os.getenv("PK_TRUSTED_WRITE_NETWORKS", ""),
            production=production,
        )
        return cls(
            os.getenv("PK_DB_HOST", "127.0.0.1"),
            int(os.getenv("PK_DB_PORT", "33306")),
            database,
            os.getenv("PK_DB_USER", "project_k_app"),
            os.getenv("PK_DB_PASSWORD", ""),
            os.getenv("PK_DB_TLS_CA", ""),
            production,
            write_policy,
            os.getenv("PK_WRITER_USER", ""),
            os.getenv("PK_WRITER_PASSWORD", ""),
            os.getenv("PK_ML_ENABLED", "0") == "1",
            os.getenv("PK_ML_ARTIFACTS", ""),
            ProviderConfig.from_env(),
        )
