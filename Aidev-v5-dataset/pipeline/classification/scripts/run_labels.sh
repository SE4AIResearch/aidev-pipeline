#!/usr/bin/env bash
# v3 version of the classification run. For AIDev v5 use run_labels_v5.sh.
# Full strict run on the ENTIRE dataset. Run from labels/scripts. Tokens in ~/.gh_tokens (one per line, >= N lines recommended).
#   V = folder with the AIDev parquet files, N = number of shards/tokens, W = work folder.
# Every step is resumable: if a step is interrupted just run the script again.
set -euo pipefail
V=${V:-$PWD/aidev_v3}; N=${N:-9}; W=${W:-$PWD/work}; mkdir -p "$W"
python3 ../tests/test_cases.py && python3 ../tests/test_verifier.py                         # 0. rule tests and verifier negative tests must all pass
python3 prep_input.py "$V" "$W/prs.csv.gz"                                                  # 1. all PRs, FULL bodies
python3 export_dataset_commits.py "$V" "$W/pr_commits.csv.gz"                               # 1b. dataset fallback table (never used as complete evidence)
run_workers() {                                                                             # start N background workers, wait for EACH pid, fail if any worker failed
  local pids=() rc=0 k
  for k in $(seq 0 $((N-1))); do "$@" "$k" & pids+=($!); done
  for p in "${pids[@]}"; do wait "$p" || rc=1; done
  return $rc
}
fc() { python3 fetch_commits.py --input "$W/prs.csv.gz" --out "$W/out_v2" --token-index "$1" --shard "$1" --of $N --scope all; }
fp() { python3 fetch_parents.py --input "$W/prs.csv.gz" --fetched "$W/out_v2" --token-index "$1" --shard "$1" --of $N; }
fs() { python3 fetch_status.py --input "$W/prs.csv.gz" --out "$W/status_out" --token-index "$1" --shard "$1" --of $N --refresh; }
run_workers fc                                                                               # 2. every commit of every PR, schema v2, resumable
run_workers fp                                                                               # 2b. parent counts for records collected before parents were requested for all commits (no-op otherwise)
python3 classify.py --input "$W/prs.csv.gz" --fetched "$W/out_v2" --check --check-all || { echo "PRs still missing: rerun this script (add --retry to fetch_commits for not_found)"; exit 1; }
python3 classify.py --input "$W/prs.csv.gz" --fetched "$W/out_v2" --dataset-commits "$W/pr_commits.csv.gz" --strict \
  --result "$W/v3_classified.csv" --summary "$W/v3_classification_summary.txt" --commit-audit "$W/v3_commit_audit.csv.gz" --unmapped "$W/v3_unmapped_accounts.csv"   # 3.
python3 verify_output.py --classified "$W/v3_classified.csv" --audit "$W/v3_commit_audit.csv.gz" --strict   # 3b. independent check, must say VERIFIED
run_workers fs                                                                              # 4.
python3 fetch_status.py --input "$W/prs.csv.gz" --out "$W/status_out" --check
python3 fetch_status.py --input "$W/prs.csv.gz" --out "$W/status_out" --join "$W/v3_classified.csv" --result "$W/v3_classified_merge.csv"
echo "done: $W/v3_classified_merge.csv, v3_classification_summary.txt, v3_commit_audit.csv.gz, v3_unmapped_accounts.csv"
