#!/bin/bash
#SBATCH --job-name=rm-v6
#SBATCH --partition=compute-v2
#SBATCH --array=0-9
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=1-00:00:00
#SBATCH --output=logs/rm_%A_%a.log
# Run from the pipeline folder that holds data/refminer_v3.db (the snapshot database). Re-submit the same script until every shard prints "Done" (resumable; verified results are reused).
export PATH=$HOME/gitbin:$PATH GIT_EXEC_PATH=$HOME/gitbin/core
module load java/mysql-connector-j-9.0.0/jdk23
source ~/aidev/.venv/bin/activate 2>/dev/null
export V3_CLONES=/tmp/rm_clones_$USER
cd "${SLURM_SUBMIT_DIR:-$PWD}"
python3 3_run_refminer.py --shard $SLURM_ARRAY_TASK_ID --of 10 --workers 3 --timeout 900 --commit-timeout 300
