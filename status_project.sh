#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/scripts/project_runtime.sh"
cd "$PROJECT_ROOT"
project_runtime_dir

printf 'Project K status\n'
printf '%s\n' '---------------'
if ! command -v docker >/dev/null || ! docker info >/dev/null 2>&1; then
  printf 'MySQL:       Docker Desktop unavailable\n'
else
  mysql_id="$(docker compose ps -q mysql 2>/dev/null || true)"
  if [[ -z "$mysql_id" ]]; then
    printf 'MySQL:       stopped\n'
  elif docker compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot -N -e "SELECT 1"' \
       >/dev/null 2>&1; then
    printf 'MySQL:       ready (%s)\n' "${mysql_id:0:12}"
  else
    printf 'MySQL:       running, not ready (%s)\n' "${mysql_id:0:12}"
  fi
fi

if project_owned fastapi; then
  if [[ "$(project_http_code "$PROJECT_LOCAL/api/v1/ready")" == 200 ]]; then
    printf 'FastAPI:     ready on 127.0.0.1:8018 (PID %s)\n' "$(project_pid fastapi)"
  else
    printf 'FastAPI:     running, local readiness failed (PID %s)\n' "$(project_pid fastapi)"
  fi
else
  if project_port_listening 8018; then
    if [[ "$(project_http_code "$PROJECT_LOCAL/api/v1/ready")" == 200 ]]; then
      printf 'FastAPI:     ready on 127.0.0.1:8018 (unmanaged listener)\n'
    else
      printf 'FastAPI:     port 8018 is occupied by an unmanaged listener\n'
    fi
  else
    printf 'FastAPI:     stopped\n'
  fi
fi

public_url=""
if project_owned ngrok; then
  public_url="$(project_public_url || true)"
  if [[ -n "$public_url" ]]; then
    printf 'ngrok:       running (PID %s) → %s\n' "$(project_pid ngrok)" "$public_url"
  else
    printf 'ngrok:       running, tunnel URL unavailable (PID %s)\n' "$(project_pid ngrok)"
  fi
else
  if project_port_listening 4040; then
    public_url="$(project_public_url || true)"
    if [[ -n "$public_url" ]]; then
      printf 'ngrok:       tunnel present but unmanaged → %s\n' "$public_url"
    else
      printf 'ngrok:       port 4040 is occupied by an unmanaged listener\n'
    fi
  else
    printf 'ngrok:       stopped\n'
  fi
fi

if project_owned caffeinate; then
  printf 'Sleep guard: active (PID %s)\n' "$(project_pid caffeinate)"
else
  printf 'Sleep guard: inactive\n'
fi

if [[ -n "$public_url" ]]; then
  if [[ "$(project_http_code "$public_url/api/v1/ready")" == 200 && \
        "$(project_http_code "$public_url/")" == 200 ]]; then
    printf 'Public site: available (%s/)\n' "$public_url"
  else
    printf 'Public site: unavailable or not ready (%s/)\n' "$public_url"
  fi
else
  printf 'Public site: unavailable\n'
fi

printf 'Logs/PIDs:   %s\n' "$PROJECT_RUN_DIR"
