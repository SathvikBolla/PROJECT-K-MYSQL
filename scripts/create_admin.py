"""Create a new administrator using a password entered at a private terminal."""
from getpass import getpass
import sys

import pymysql

from backend.database.connection import migration_settings, transaction
from backend.security.auth import PASSWORDS, USERNAME
from backend.services.revisions import add_audit


def create_admin(settings, username, password):
    if not USERNAME.fullmatch(username) or not 15 <= len(password) <= 256:
        raise ValueError("Use a 3–64 character lowercase username and a 15–256 character password")
    password_hash = PASSWORDS.hash(password)
    with transaction(settings) as db:
        db.execute("""INSERT INTO government_users (username, password_hash, role_code)
                      VALUES (%s, %s, 'administrator')""", (username, password_hash))
        actor_id = db.lastrowid
        add_audit(db, "bootstrap_admin", "government_user", actor_id=actor_id, entity_id=str(actor_id))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        raise SystemExit("Run this command in an interactive terminal")
    password = getpass("New password: ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords did not match")
    try:
        create_admin(migration_settings(), args.username, password)
    except (ValueError, pymysql.IntegrityError):
        raise SystemExit("Invalid account details or username already in use")
    print("Administrator created")
