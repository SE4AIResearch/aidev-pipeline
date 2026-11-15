#!/bin/bash
# Run ON JARVIS (login node). Builds ~/aidev_v3_bundle.tar.gz with the big data files for the Desktop folder.
# Contents: pipeline scripts, results database (with subtype/reason), RefactoringMiner shard logs, 12 table CSVs, verification logs.
set -e
B=$HOME/aidev_v3_bundle; rm -rf "$B"; mkdir -p "$B/pipeline/data" "$B/results"
P=$HOME/aidev-v3-pipeline; L=$HOME/labels_v4_work; T=$HOME/t5
# 1 pipeline scripts (no old statistics script, no old folders)
for f in $P/*.py $P/*.sbatch $P/*.sh; do [ -f "$f" ] && case "$(basename $f)" in 5_statistics.py|6_ui.py|common.py) ;; *) cp "$f" "$B/pipeline/";; esac; done
# 2 database copy + classification columns
cp $P/data/refminer_v3.db "$B/pipeline/data/refminer_v3.db"
python3 "$(dirname "$(readlink -f "$0")")/add_classification_to_db.py" --labels $L/v3_classified_merge.csv --db "$B/pipeline/data/refminer_v3.db"
# 3 RefactoringMiner run logs
mkdir -p "$B/pipeline/data/runs"; cp $P/data/runs/shard_*.jsonl "$B/pipeline/data/runs/" 2>/dev/null || true
# 4 classification output and table CSVs
cp $L/v3_classified_merge.csv "$B/results/"
cp $L/tables_v5/*.csv "$B/results/" 2>/dev/null || true
cp $L/tables_v5_final/*.csv "$B/results/" 2>/dev/null || true
cp $L/rm_selection/selected_all.csv $L/rm_selection/prs_to_run.csv "$B/results/" 2>/dev/null || true
# 5 verification logs (re-run so they are current)
python3 $T/verify_tables_v5.py --labels $L/v3_classified_merge.csv --db $P/data/refminer_v3.db --tables-dir $L/tables_v5 > "$B/results/verification_tables_1-8.txt" 2>&1 || true
python3 $T/verify_tables_9_12.py --labels $L/v3_classified_merge.csv --db $P/data/refminer_v3.db --tables-dir $L/tables_v5_final > "$B/results/verification_tables_9-12.txt" 2>&1 || true
tail -n 2 "$B/results/verification_tables_1-8.txt" "$B/results/verification_tables_9-12.txt"
tar czf $HOME/aidev_v3_bundle.tar.gz -C $HOME aidev_v3_bundle
du -sh $HOME/aidev_v3_bundle.tar.gz
echo "DONE: ~/aidev_v3_bundle.tar.gz"
