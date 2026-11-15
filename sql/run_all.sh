#!/bin/bash
# Runs the 12 table queries against the database and checks every number against the study tables (pipeline/data/stats.json).
cd "$(dirname "$0")"
DB="${1:-../pipeline/data/refminer_v3.db}"
[ -f "$DB" ] || { echo "Database not found: $DB"; exit 1; }
mkdir -p output
for f in table_*.sql; do
  sqlite3 -header -csv "$DB" < "$f" > "output/${f%.sql}.csv" && echo "ran $f"
done
python3 compare.py ../pipeline/data/stats.json
echo; echo "CSV results are in $(pwd)/output"
