#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/scripts/project_runtime.sh"
cd "$PROJECT_ROOT"
project_runtime_dir
project_lock
trap project_unlock EXIT

result=0
project_stop_owned ngrok || result=1
project_stop_owned fastapi || result=1
project_stop_owned caffeinate || result=1

if [[ "$result" == 0 ]]; then
  project_stop_mysql_if_owned || result=1
  rm -f "$PROJECT_RUN_DIR/public.url"
else
  printf 'Project K: MySQL was left running because one or more processes could not be safely stopped.\n' >&2
fi

if [[ "$result" == 0 ]]; then
  if project_port_listening 8018 || project_port_listening 4040; then
    printf 'Managed Project K session stopped; an unmanaged listener remains on port 8018 or 4040.\n'
  else
    printf 'Project K public session stopped. Docker Desktop and unrelated services were left alone.\n'
  fi
fi
exit "$result"
