"""Private, user-owned editor settings kept outside the Git checkout."""
from pathlib import Path
import os
import stat

from dotenv import dotenv_values

from backend.config import ROOT

PRIVATE_DIR = Path.home() / "Library" / "Application Support" / "ProjectK"
CONFIG = PRIVATE_DIR / "editor.env"
PASSWORD = PRIVATE_DIR / "editor-password.txt"


def private_file(path: Path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing private editor file: {path}")
    path = path.resolve()
    if path.is_relative_to(ROOT) or path.stat().st_uid != os.getuid() or stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError("Editor secret files must be owned by this user, private, and outside the repository")
    return path


def load_editor_config():
    values = dotenv_values(private_file(CONFIG))
    origin = values.get("PK_EDITOR_ORIGIN", "")
    password_hash = values.get("PK_EDITOR_PASSWORD_HASH", "")
    artifacts = values.get("PK_EDITOR_ARTIFACTS", "")
    if (not origin.startswith("https://") or not password_hash.startswith("scrypt:16384:8:1:")
            or not isinstance(artifacts, str) or not artifacts):
        raise ValueError("Private editor origin or password hash is invalid")
    path = Path(artifacts).expanduser().resolve()
    if path.is_relative_to(ROOT) or not (path / "optimized-model.manifest.json").is_file():
        raise ValueError("Use the verified model artifacts outside the repository")
    return {"origin": origin, "password_hash": password_hash, "artifacts": str(path)}


def load_editor_password():
    return private_file(PASSWORD).read_text(encoding="utf-8").strip()
