#!/usr/bin/env bash
# Universal Linux/macOS refresh script for Aliyun ECS / Cron / Static Hosting
# Examples:
#   ./scripts/refresh.sh --site --no-cache
#   ./scripts/refresh.sh --site --site-dir /var/www/stock.hkfubase.com --cname stock.hkfubase.com
#   ./scripts/refresh.sh --no-cache

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export TZ="${TZ:-Asia/Shanghai}"
export SEC_USER_AGENT="${SEC_USER_AGENT:-HKFuBaseWatchboard/2.1 (admin@hkfubase.com)}"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "${PYTHON_BIN}" >/dev/null 2>&1; then
  PYTHON_BIN="python"
fi

MODE="snapshot"
NO_CACHE=""
SITE_DIR="${ROOT_DIR}/site"
CNAME="stock.hkfubase.com"
OUTPUT_HTML="${ROOT_DIR}/output/watchboard.html"
REDACT_FLAG="--redact-portfolio"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --site)
      MODE="site"
      shift
      ;;
    --no-cache)
      NO_CACHE="--no-cache"
      shift
      ;;
    --site-dir)
      SITE_DIR="$2"
      shift 2
      ;;
    --cname)
      CNAME="$2"
      shift 2
      ;;
    --output)
      OUTPUT_HTML="$2"
      shift 2
      ;;
    --include-portfolio)
      REDACT_FLAG="--include-portfolio"
      shift
      ;;
    *)
      echo "[refresh.sh] Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

LOCK_FILE="/tmp/hkfubase_watchboard_refresh.lock"
if command -v flock >/dev/null 2>&1; then
  exec 9>"${LOCK_FILE}"
  if ! flock -n 9; then
    echo "[$(date '+%F %T')] Another refresh job is already running, skipping."
    exit 0
  fi
fi

echo "[$(date '+%F %T')] Starting watchboard refresh (mode=${MODE}, python=${PYTHON_BIN})..."

if [[ "${MODE}" == "site" ]]; then
  EXTRA_ARGS=(--build-site --site-dir "${SITE_DIR}" --cname "${CNAME}")
  if [[ "${REDACT_FLAG}" == "--include-portfolio" ]]; then
    EXTRA_ARGS+=(--include-portfolio)
  fi
  if [[ -n "${NO_CACHE}" ]]; then
    EXTRA_ARGS+=("${NO_CACHE}")
  fi
  "${PYTHON_BIN}" "${ROOT_DIR}/watchboard.py" "${EXTRA_ARGS[@]}"
  echo "[$(date '+%F %T')] Static site refreshed -> ${SITE_DIR}/index.html"
else
  EXTRA_ARGS=(--output "${OUTPUT_HTML}")
  if [[ -n "${NO_CACHE}" ]]; then
    EXTRA_ARGS+=("${NO_CACHE}")
  fi
  "${PYTHON_BIN}" "${ROOT_DIR}/watchboard.py" "${EXTRA_ARGS[@]}"
  echo "[$(date '+%F %T')] Static snapshot refreshed -> ${OUTPUT_HTML}"
fi
