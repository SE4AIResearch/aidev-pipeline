#!/bin/bash
#SBATCH --job-name=rm-v3
#SBATCH --partition=compute
#SBATCH --array=0-39%20
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=3-00:00:00
#SBATCH --output=logs/rm_%A_%a.log
# One task = one shard of repositories.  Change --array=0-39 and NSHARDS together (40 shards).
# Re-submit the same file to continue: finished PRs are skipped.
NSHARDS=40
cd "$(dirname "$(readlink -f "$0")")"
mkdir -p logs
module load java 2>/dev/null || true
source ~/aidev/.venv/bin/activate 2>/dev/null || true
export V3_CLONES="${TMPDIR:-/tmp}/rm_clones_$USER"
python3 3_run_refminer.py --shard "$SLURM_ARRAY_TASK_ID" --of "$NSHARDS" --workers 3 --timeout 600
