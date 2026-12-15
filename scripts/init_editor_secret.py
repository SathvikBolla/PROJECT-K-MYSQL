"""One-time private password and password-hash provisioning for the ngrok editor."""
from argparse import ArgumentParser
from pathlib import Path
from secrets import token_bytes, token_urlsafe
import os

from backend.security.editor_auth import password_digest
from backend.security.write_policy import WritePolicy
from scripts.editor_secrets import CONFIG, PASSWORD, PRIVATE_DIR


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Assigned ngrok Free HTTPS origin, without a trailing slash")
    parser.add_argument("--artifacts", required=True, type=Path, help="Existing verified model artifact directory")
    args = parser.parse_args()
    try:
        WritePolicy.configure("editor-session", args.origin, "", production=False)
    except ValueError:
        parser.error("Supply the exact ngrok HTTPS origin without a trailing slash")
    artifacts = args.artifacts.expanduser().resolve()
    if not (artifacts / "optimized-model.manifest.json").is_file():
        parser.error("The verified model manifest was not found")
    os.umask(0o077)
    PRIVATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    if CONFIG.exists() or PASSWORD.exists():
        parser.error("Editor secrets already exist; refusing to overwrite them")
    password = token_urlsafe(32)
    digest = password_digest(password, token_bytes(16))
    config = (f"PK_EDITOR_ORIGIN={args.origin}\nPK_EDITOR_PASSWORD_HASH={digest}\n"
              f"PK_EDITOR_ARTIFACTS={artifacts}\n")
    with CONFIG.open("x", encoding="utf-8") as stream:
        stream.write(config)
    with PASSWORD.open("x", encoding="utf-8") as stream:
        stream.write(password + "\n")
    print(f"Private editor configuration: {CONFIG}")
    print(f"Private password file: {PASSWORD}")
    print("Read the password locally when signing in; it was not printed or committed.")


if __name__ == "__main__":
    main()
