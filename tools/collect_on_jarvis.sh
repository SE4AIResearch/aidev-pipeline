#!/bin/bash
# Run ON JARVIS after the whole v6 run is finished. Builds ~/aidev_v6_bundle.tar.gz from ONE snapshot (database, manifest, tables, verification logs, selection exports with hashes).
#   W = work folder with the classification outputs (default ~/labels_v6_work)   S = snapshot folder (build_snapshot.py --out)   P = pipeline folder with data/ (default ~/aidev-v6/pipeline)
set -euo pipefail
W=${W:-$HOME/labels_v6_work}; S=${S:-$W/snapshot}; P=${P:-$HOME/aidev-v6/pipeline}; R=${R:-$HOME/aidev-v6}
B=$HOME/aidev_v6_bundle; rm -rf "$B"; mkdir -p "$B/pipeline/data" "$B/results"
DB=$P/data/refminer_v3.db
cd "$R/tools"
python3 build_tables.py --db "$DB" --out "$W/tables" > "$B/results/build_tables_log.txt"
python3 verify_tables_1_8.py  --labels "$W/v3_classified_merge.csv" --db "$DB" --tables-dir "$W/tables" > "$B/results/verification_tables_1-8.txt" 2>&1 || true
python3 verify_tables_9_12.py --labels "$W/v3_classified_merge.csv" --db "$DB" --tables-dir "$W/tables" --manifest "$S/manifest.json" --rm-commits "$W/v3_rm_commits.csv.gz" > "$B/results/verification_tables_9-12.txt" 2>&1 || true
python3 make_stats_json.py --tables-dir "$W/tables" --out "$B/pipeline/data/stats.json"
python3 - <<PY
import sqlite3, csv
con = sqlite3.connect("file:$DB?mode=ro", uri=True)
cols = ['pr_id','canonical_pr','source_ids','cohort','language','status','n_contributed','n_merge_commits','n_rm_eligible','n_commits','attempted','rm_complete','analysed','exclusion_reason','snapshot_id']
with open("$B/results/selected_all.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(cols); w.writerows(con.execute("SELECT " + ",".join(cols) + " FROM pull_requests WHERE selected=1 ORDER BY pr_id"))
PY
cp "$W"/tables/*.csv "$B/results/"; cp "$S/cross_cohort_conflicts.csv" "$S/manifest.json" "$W/v3_classification_summary.txt" "$B/results/"
cp "$DB" "$B/pipeline/data/refminer_v3.db"; cp -r "$R/pipeline/web" "$R/pipeline/"*.py "$R/pipeline/"*.sh "$R/pipeline/"*.sbatch "$B/pipeline/" 2>/dev/null || true
( cd "$B" && find . -type f ! -name SHA256SUMS -exec sha256sum {} + | sort -k2 > results/SHA256SUMS )
tail -n 2 "$B/results/verification_tables_1-8.txt" "$B/results/verification_tables_9-12.txt"
tar czf "$HOME/aidev_v6_bundle.tar.gz" -C "$HOME" aidev_v6_bundle; du -sh "$HOME/aidev_v6_bundle.tar.gz"; echo "DONE: ~/aidev_v6_bundle.tar.gz  (the 443 MB classification CSV is NOT in the bundle: $W/v3_classified_merge.csv; its sha256 is in manifest.json)"
