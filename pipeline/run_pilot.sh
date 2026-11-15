#!/usr/bin/env bash
# Quick pilot on your Mac: 5 PRs per label x language, then statistics and the UI.
set -e
cd "$(dirname "$0")"
./2_setup_refminer.sh
python3 1_select.py --per-cell 5
python3 3_run_refminer.py --workers 3
python3 4_build_db.py
python3 5_statistics.py
python3 6_ui.py
