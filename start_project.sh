#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/scripts/project_runtime.sh"
cd "$PROJECT_ROOT"
umask 077
project_runtime_dir
project_lock

armed=0
completed=0
on_exit() {
  local result=$?
  trap - EXIT
  if [[ "$completed" != 1 && "$armed" == 1 ]]; then
    printf 'Project K startup failed; stopping only processes from this attempt.\n' >&2
    project_stop_owned ngrok || true
    project_stop_owned fastapi || true
    project_stop_owned caffeinate || true
    project_stop_mysql_if_owned || true
    rm -f "$PROJECT_RUN_DIR/public.url"
  fi
  project_unlock
  exit "$result"
}
trap on_exit EXIT

for service in fastapi ngrok caffeinate; do
  project_refuse_existing "$service"
done
if [[ -f "$PROJECT_RUN_DIR/mysql.container" ]]; then
  project_die "A prior managed MySQL session remains. Run ./stop_project.sh before a fresh start."
fi
if project_port_listening 8018 || project_port_listening 4040; then
  project_die "Port 8018 or 4040 is already in use. Stop that listener before starting Project K."
fi
if pgrep -x ngrok >/dev/null 2>&1; then
  project_die "An ngrok agent is already running; refusing to create another tunnel."
fi

for command in docker ngrok caffeinate curl lsof open; do
  command -v "$command" >/dev/null || project_die "Required macOS command is missing: $command"
done
[[ -x "$PROJECT_PYTHON" ]] || project_die "Missing existing .venv-phase4 Python environment."
source "$PROJECT_ROOT/.venv-phase4/bin/activate"
ngrok config check >/dev/null || project_die "Configure your ngrok Free authtoken privately, then retry."
armed=1

if ! docker info >/dev/null 2>&1; then
  printf 'Starting Docker Desktop...\n'
  open -a Docker || project_die "Docker Desktop is not installed or could not be opened."
  docker_ready=0
  for _ in {1..60}; do
    if docker info >/dev/null 2>&1; then docker_ready=1; break; fi
    sleep 2
  done
  [[ "$docker_ready" == 1 ]] || project_die "Docker Desktop did not become ready within two minutes."
fi

existing_mysql="$(docker compose ps -q mysql)"
if [[ -z "$existing_mysql" ]]; then
  printf 'Starting the existing MySQL service...\n'
  docker compose up -d --no-build --no-recreate --pull never mysql >/dev/null
  managed_mysql="$(docker compose ps -q mysql)"
  [[ "$managed_mysql" =~ ^[a-f0-9]{12,64}$ ]] || project_die "MySQL did not start with an identifiable container."
  printf '%s\n' "$managed_mysql" > "$PROJECT_RUN_DIR/mysql.container"
else
  printf 'Reusing the already running MySQL container.\n'
fi

mysql_ready=0
for _ in {1..40}; do
  if docker compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot -N -e "SELECT 1"' \
      >/dev/null 2>&1; then mysql_ready=1; break; fi
  sleep 1
done
[[ "$mysql_ready" == 1 ]] || project_die "MySQL did not answer a read-only readiness query."

printf 'Starting authenticated editor FastAPI on 127.0.0.1:8018...\n'
fastapi_pid="$("$PROJECT_PYTHON" -m scripts.project_daemon "$PROJECT_RUN_DIR/fastapi.log" \
  "$PROJECT_PYTHON" -m scripts.serve_local editor --public-tunnel)"
project_record fastapi "$fastapi_pid"
local_ready=0
for _ in {1..45}; do
  if [[ "$(project_http_code "$PROJECT_LOCAL/api/v1/ready")" == 200 ]]; then local_ready=1; break; fi
  project_owned fastapi || project_die "FastAPI exited; inspect $PROJECT_RUN_DIR/fastapi.log"
  sleep 1
done
[[ "$local_ready" == 1 ]] || project_die "FastAPI did not become ready; inspect $PROJECT_RUN_DIR/fastapi.log"
"$PROJECT_PYTHON" -c 'from scripts.serve_ngrok import check_public; check_public()' \
  || project_die "Public security preflight failed; no tunnel was opened."

printf 'Starting ngrok Free for port 8018...\n'
ngrok_pid="$("$PROJECT_PYTHON" -m scripts.project_daemon "$PROJECT_RUN_DIR/ngrok.log" \
  ngrok http 8018 --inspect=false)"
project_record ngrok "$ngrok_pid"
public_url=""
for _ in {1..40}; do
  public_url="$(project_public_url || true)"
  [[ -n "$public_url" ]] && break
  project_owned ngrok || project_die "ngrok exited; inspect $PROJECT_RUN_DIR/ngrok.log"
  sleep 1
done
[[ -n "$public_url" ]] || project_die "ngrok did not provide an HTTPS URL; inspect $PROJECT_RUN_DIR/ngrok.log"
"$PROJECT_PYTHON" -c 'import sys; from scripts.editor_secrets import load_editor_config; raise SystemExit(0 if sys.argv[1] == load_editor_config()["origin"] else 1)' "$public_url" \
  || project_die "The assigned ngrok URL differs from the configured editor HTTPS origin."

public_ready=0
for _ in {1..15}; do
  if [[ "$(project_http_code "$public_url/api/v1/ready")" == 200 && \
        "$(project_http_code "$public_url/")" == 200 && \
        "$(project_http_code "$public_url/citizen")" == 200 && \
        "$(project_http_code "$public_url/government")" == 200 ]]; then
    public_ready=1
    break
  fi
  project_owned ngrok || project_die "ngrok stopped before public health succeeded."
  sleep 2
done
[[ "$public_ready" == 1 ]] || project_die "Public HTTPS health failed; inspect $PROJECT_RUN_DIR/ngrok.log"

caffeinate_pid="$("$PROJECT_PYTHON" -m scripts.project_daemon "$PROJECT_RUN_DIR/caffeinate.log" \
  caffeinate -dimsu)"
project_record caffeinate "$caffeinate_pid"
project_owned caffeinate || project_die "caffeinate failed to start."
project_owned fastapi || project_die "FastAPI stopped during final startup checks."
project_owned ngrok || project_die "ngrok stopped during final startup checks."
printf '%s\n' "$public_url" > "$PROJECT_RUN_DIR/public.url"
completed=1

printf '\nProject K is ready.\n'
printf 'Website:    %s/\n' "$public_url"
printf 'Citizen:    %s/citizen\n' "$public_url"
printf 'Government: %s/government\n' "$public_url"
printf 'Logs/PIDs:  %s\n' "$PROJECT_RUN_DIR"
printf 'Status:     ./status_project.sh\nStop:       ./stop_project.sh\n'
