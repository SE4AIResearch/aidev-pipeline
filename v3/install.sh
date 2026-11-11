#!/bin/bash
# Builds ~/Desktop/AiDev-v3/pipeline from your existing pipeline folder and puts the updated UI code on top.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${PIPELINE_SRC:-$HOME/Desktop/aidev-fresh/v3/pipeline}"
DEST="$HERE/pipeline"
[ -d "$SRC" ] || { echo "Cannot find your pipeline folder: $SRC"; exit 1; }
echo "Copying from $SRC  ($(du -sh "$SRC" | cut -f1)) ..."
mkdir -p "$DEST"
cp -R "$SRC"/. "$DEST"/
rm -rf "$DEST/ui_backup" "$DEST/__pycache__"
find "$DEST" \( -name '*.bak_update' -o -name '.DS_Store' \) -delete
cp -R "$HERE/_updates/." "$DEST/"
rm -rf "$HERE/_updates"
chmod +x "$HERE/sql/run_all.sh"
echo
echo "Done. Folder: $HERE"
echo "  pipeline/   all your scripts and data, with the updated UI (6_ui.py, web/, data/stats.json)"
echo "  sql/        the 12 table queries (run_all.sh runs them and checks the numbers)"
echo
echo "Start the UI:     cd \"$DEST\" && ~/venv-aidev/bin/python3 6_ui.py"
echo "Run the 12 SQL:   bash \"$HERE/sql/run_all.sh\""
