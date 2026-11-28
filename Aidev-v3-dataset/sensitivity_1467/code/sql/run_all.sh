#!/bin/bash
# Builds Tables 1-12 as CSV files from the database.   Usage: ./run_all.sh [database] [output folder]
cd "$(dirname "$0")"
DB="${1:-../pipeline/data/refminer_v3.db}"
OUT="${2:-../../tables}"
[ -f "$DB" ] || { echo "Database not found: $DB"; exit 1; }
python3 make_tables.py "$DB" "$OUT"
