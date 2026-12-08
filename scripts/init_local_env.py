"""Create a private local .env using independently generated credentials."""
import os
import secrets

from backend.config import ROOT


def main():
    config = (ROOT / ".env.example").read_text()
    for name in ("PK_DB_PASSWORD", "PK_MIGRATION_PASSWORD", "PK_TEST_DB_PASSWORD", "MYSQL_ROOT_PASSWORD"):
        config = config.replace(f"{name}=\n", f"{name}={secrets.token_urlsafe(36)}\n")
    try:
        fd = os.open(ROOT / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("Existing .env kept")
        return
    with os.fdopen(fd, "w") as env:
        env.write(config)
    print("Wrote local .env with mode 0600")


if __name__ == "__main__":
    main()
