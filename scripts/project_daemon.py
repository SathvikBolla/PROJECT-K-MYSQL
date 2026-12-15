"""Launch one Project K child detached from the invoking terminal session."""

import os
from pathlib import Path
import subprocess
import sys


def main():
    if len(sys.argv) < 3:
        raise SystemExit("usage: project_daemon LOG COMMAND [ARG ...]")
    log_path = Path(sys.argv[1])
    if log_path.is_symlink():
        raise SystemExit("refusing a symbolic-link log")
    descriptor = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "ab") as log:
        process = subprocess.Popen(
            sys.argv[2:], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, close_fds=True,
        )
    print(process.pid, flush=True)


if __name__ == "__main__":
    main()
