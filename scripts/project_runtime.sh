#!/usr/bin/env bash
# Shared process ownership helpers for the three root-level Project K commands.

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
PROJECT_KEY="$(printf '%s' "$PROJECT_ROOT" | cksum | awk '{print $1}')"
PROJECT_TMP_BASE="${TMPDIR:-/tmp}"
PROJECT_RUN_DIR="${PROJECT_TMP_BASE%/}/project-k-${UID}-${PROJECT_KEY}"
PROJECT_PYTHON="$PROJECT_ROOT/.venv-phase4/bin/python"
PROJECT_LOCAL="http://127.0.0.1:8018"

project_die() {
  printf 'Project K: %s\n' "$*" >&2
  exit 1
}

project_runtime_dir() {
  if [[ -L "$PROJECT_RUN_DIR" ]]; then
    project_die "Refusing a symbolic-link runtime directory: $PROJECT_RUN_DIR"
  fi
  if [[ ! -d "$PROJECT_RUN_DIR" ]]; then
    (umask 077; mkdir -m 700 "$PROJECT_RUN_DIR") || project_die "Cannot create runtime directory."
  fi
  [[ "$(stat -f '%u' "$PROJECT_RUN_DIR")" == "$UID" ]] || project_die "Runtime directory has another owner."
  chmod 700 "$PROJECT_RUN_DIR" || project_die "Cannot protect runtime directory."
}

project_lock() {
  local lock="$PROJECT_RUN_DIR/operation.lock" owner=""
  if ! mkdir "$lock" 2>/dev/null; then
    [[ ! -L "$lock" && -d "$lock" ]] || project_die "Unsafe operation lock."
    [[ -f "$lock/pid" ]] && owner="$(cat "$lock/pid")"
    if [[ "$owner" =~ ^[0-9]+$ ]] && kill -0 "$owner" 2>/dev/null; then
      project_die "Another Project K start or stop is running (PID $owner)."
    fi
    rm -f "$lock/pid"
    rmdir "$lock" 2>/dev/null || project_die "Cannot clear a stale operation lock."
    mkdir "$lock" 2>/dev/null || project_die "Another Project K operation started."
  fi
  printf '%s\n' "$$" > "$lock/pid"
}

project_unlock() {
  local lock="$PROJECT_RUN_DIR/operation.lock"
  if [[ -f "$lock/pid" && "$(cat "$lock/pid")" == "$$" ]]; then
    rm -f "$lock/pid"
    rmdir "$lock" 2>/dev/null || true
  fi
}

project_expected_command() {
  case "$1" in
    fastapi) printf '%s' 'scripts.serve_local editor --public-tunnel' ;;
    ngrok) printf '%s' 'ngrok http 8018 --inspect=false' ;;
    caffeinate) printf '%s' 'caffeinate -dimsu' ;;
    *) return 1 ;;
  esac
}

project_record() {
  local name="$1" pid="$2" started
  started="$(ps -p "$pid" -o lstart= 2>/dev/null | sed 's/^ *//;s/ *$//')"
  [[ -n "$started" ]] || project_die "Could not identify newly started $name process."
  (umask 077; printf '%s\n%s\n' "$pid" "$started" > "$PROJECT_RUN_DIR/$name.pid.tmp")
  mv "$PROJECT_RUN_DIR/$name.pid.tmp" "$PROJECT_RUN_DIR/$name.pid"
}

project_owned() {
  local name="$1" file="$PROJECT_RUN_DIR/$1.pid" pid started actual command expected
  [[ -f "$file" && ! -L "$file" ]] || return 1
  { IFS= read -r pid; IFS= read -r started; } < "$file"
  [[ "$pid" =~ ^[0-9]+$ && -n "$started" ]] || return 1
  actual="$(ps -p "$pid" -o lstart= 2>/dev/null | sed 's/^ *//;s/ *$//')"
  [[ "$actual" == "$started" ]] || return 1
  command="$(ps -p "$pid" -o command= 2>/dev/null)"
  expected="$(project_expected_command "$name")" || return 1
  [[ "$command" == *"$expected"* ]] ||
    [[ "$name" == fastapi && "$command" == *'scripts.serve_local public --public-tunnel'* ]]
}

project_pid() {
  local pid
  [[ -f "$PROJECT_RUN_DIR/$1.pid" ]] || return 1
  IFS= read -r pid < "$PROJECT_RUN_DIR/$1.pid"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  printf '%s' "$pid"
}

project_refuse_existing() {
  local name="$1" pid
  if project_owned "$name"; then
    project_die "$name is already running under this project (PID $(project_pid "$name")). Use ./status_project.sh."
  fi
  if [[ -f "$PROJECT_RUN_DIR/$name.pid" ]]; then
    pid="$(project_pid "$name" || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      project_die "Stale $name PID record points to another live process. Inspect $PROJECT_RUN_DIR before retrying."
    fi
    rm -f "$PROJECT_RUN_DIR/$name.pid"
  fi
}

project_stop_owned() {
  local name="$1" pid attempts
  [[ -f "$PROJECT_RUN_DIR/$name.pid" ]] || return 0
  if ! project_owned "$name"; then
    pid="$(project_pid "$name" || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      printf 'Project K: left unrelated PID %s untouched (%s record).\n' "$pid" "$name" >&2
      return 1
    fi
    rm -f "$PROJECT_RUN_DIR/$name.pid"
    return 0
  fi
  pid="$(project_pid "$name")"
  kill -TERM "$pid" 2>/dev/null || true
  for attempts in {1..30}; do
    if ! project_owned "$name"; then
      rm -f "$PROJECT_RUN_DIR/$name.pid"
      printf 'Stopped %s (PID %s).\n' "$name" "$pid"
      return 0
    fi
    sleep 0.2
  done
  printf 'Project K: %s PID %s did not stop after SIGTERM; left it running.\n' "$name" "$pid" >&2
  return 1
}

project_port_listening() {
  lsof -nP -iTCP:"$1" -sTCP:LISTEN -t >/dev/null 2>&1
}

project_http_code() {
  curl --silent --show-error --max-time 10 --connect-timeout 4 \
    --header 'ngrok-skip-browser-warning: 1' --output /dev/null \
    --write-out '%{http_code}' "$1" 2>/dev/null || true
}

project_public_url() {
  "$PROJECT_PYTHON" -c 'from scripts.serve_ngrok import public_url; print(public_url() or "")' 2>/dev/null
}

project_stop_mysql_if_owned() {
  local marker="$PROJECT_RUN_DIR/mysql.container" expected actual
  [[ -f "$marker" && ! -L "$marker" ]] || return 0
  expected="$(cat "$marker")"
  [[ "$expected" =~ ^[a-f0-9]{12,64}$ ]] || project_die "Invalid managed MySQL container record."
  if project_port_listening 8019; then
    printf 'Kept MySQL running because protected port 8019 is active.\n'
    return 0
  fi
  if ! docker info >/dev/null 2>&1; then
    printf 'Project K: Docker is unavailable; managed MySQL was left running.\n' >&2
    return 1
  fi
  actual="$(docker compose ps -a -q mysql 2>/dev/null || true)"
  if [[ -n "$actual" && "$actual" != "$expected" ]]; then
    printf 'Project K: MySQL container identity changed; left it untouched.\n' >&2
    return 1
  fi
  if [[ "$actual" == "$expected" ]]; then
    docker compose stop mysql >/dev/null || return 1
    printf 'Stopped MySQL container started by Project K.\n'
  fi
  rm -f "$marker"
}
