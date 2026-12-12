#!/usr/bin/env bash
# AIDev v5 classification, with the commands used for the v5 run (Nov 2026). Run from pipeline/classification/scripts.
#   V = folder with the AIDev v5 parquet files, W = work folder, N = fetch shards (= GitHub tokens = Slurm array size), G = groups.
# GitHub tokens: one per line in ~/.gh_tokens, at least N lines. (run_labels.sh is the v3 version.)
#   ./run_labels_v5.sh prep       1. all 7.7M PRs with full titles and bodies -> $W/prs.csv.gz
#   ./run_labels_v5.sh fetch      2. submit the GitHub fetch (Slurm array, one worker per token); resumable, resubmit until every shard is done (days)
#   ./run_labels_v5.sh classify   3. classify in G groups -> $W/classify_out/g<g>_*.csv (about 120 GB of memory per group; one run over all PRs ran out of memory)
set -euo pipefail
V=${V:-${AIDEV_V5_RAW:-$PWD/aidev_v5}}; W=${W:-$PWD/work}; N=${N:-16}; G=${G:-8}; OUT=$W/classify_out
export W N
mkdir -p "$W" "$OUT"
case "${1:-}" in
  prep)  python3 prep_input_v5.py "$V" "$W/prs.csv.gz" ;;
  fetch) sbatch --array=0-$((N-1)) run_fetch_v5.sbatch ;;
  classify)
    for g in $(seq 0 $((G-1))); do      # the v5 run submitted each group as its own job: sbatch -c 2 --mem=120G -t 1-00:00:00 --wrap "<the two lines below>"
      python3 split_classify.py "$g" "$G" "$W"
      python3 classify.py --input "$W/grp$g/prs.csv.gz" --fetched "$W/grp$g/out" \
        --result "$OUT/g${g}_classified.csv" --summary "$OUT/g${g}_summary.txt" --commit-audit "$OUT/g${g}_commit_audit.csv.gz" \
        --unmapped "$OUT/g${g}_unmapped.csv" --rm-commits "$OUT/g${g}_rm_commits.csv.gz"
    done
    echo "done: $OUT/g*_classified.csv and g*_rm_commits.csv.gz (read by pipeline/prep_v5.py: set AIDEV_V5_LABELS=$OUT)" ;;
  *) sed -n '2,8p' "$0"; exit 1 ;;
esac
