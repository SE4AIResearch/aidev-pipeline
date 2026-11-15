#!/usr/bin/env bash
# Full strict run on the ENTIRE dataset. Run from labels/scripts. Tokens in ~/.gh_tokens (one per line, >= N lines recommended).
#   V = folder with the AIDev parquet files, N = number of shards/tokens, W = work folder.
# Every step is resumable: if a step is interrupted just run the script again.
set -euo pipefail
V=${V:-$HOME/aidev-v3-data}; N=${N:-9}; W=${W:-$HOME/labels_v4_work}; mkdir -p "$W"
python3 ../tests/test_cases.py                                                              # 0. rule tests must all pass
python3 prep_input.py "$V" "$W/prs.csv.gz"                                                  # 1. all PRs, FULL bodies
python3 export_dataset_commits.py "$V" "$W/pr_commits.csv.gz"                               # 1b. dataset fallback table (never used as complete evidence)
for k in $(seq 0 $((N-1))); do                                                              # 2. every commit of every PR, schema v2, resumable
  python3 fetch_commits.py --input "$W/prs.csv.gz" --out "$W/out_v2" --token-index $k --shard $k --of $N --scope all &
done; wait
python3 classify.py --input "$W/prs.csv.gz" --fetched "$W/out_v2" --check || { echo "PRs still missing: rerun this script (add --retry to fetch_commits for not_found)"; exit 1; }
python3 classify.py --input "$W/prs.csv.gz" --fetched "$W/out_v2" --dataset-commits "$W/pr_commits.csv.gz" --strict \
  --result "$W/v3_classified.csv" --summary "$W/v3_classification_summary.txt" --commit-audit "$W/v3_commit_audit.csv.gz" --unmapped "$W/v3_unmapped_accounts.csv"   # 3.
python3 verify_output.py --classified "$W/v3_classified.csv" --audit "$W/v3_commit_audit.csv.gz" --strict   # 3b. independent check, must say VERIFIED
for k in $(seq 0 $((N-1))); do python3 fetch_status.py --input "$W/prs.csv.gz" --out "$W/status_out" --token-index $k --shard $k --of $N --refresh & done; wait   # 4.
python3 fetch_status.py --input "$W/prs.csv.gz" --out "$W/status_out" --check
python3 fetch_status.py --input "$W/prs.csv.gz" --out "$W/status_out" --join "$W/v3_classified.csv" --result "$W/v3_classified_merge.csv"
echo "done: $W/v3_classified_merge.csv, v3_classification_summary.txt, v3_commit_audit.csv.gz, v3_unmapped_accounts.csv"
