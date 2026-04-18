#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT_DIR/data/logs"
TIMESTAMP="$(date +"%Y%m%d_%H%M%S")"
LOG_FILE="$LOG_DIR/ingestion_$TIMESTAMP.log"

mkdir -p "$LOG_DIR"

echo "[run_ingestion] logging to $LOG_FILE"

{
  echo "[run_ingestion] started at $(date -Iseconds)"
  cd "$ROOT_DIR"
  python data/ingestion/unitedstates_legislators.py
  python data/ingestion/house_disclosures.py
  python data/ingestion/govinfo_reports.py
  python data/ingestion/legislators.py
  python data/pipeline.py
  python data/build_graph.py
  echo "[run_ingestion] finished at $(date -Iseconds)"
} | tee "$LOG_FILE"
