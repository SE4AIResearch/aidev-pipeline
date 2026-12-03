#!/bin/bash
#SBATCH --job-name=rm_rerun
#SBATCH --partition=compute-hf                     # EDIT FOR YOUR CLUSTER
#SBATCH --array=0-9
#SBATCH --cpus-per-task=4
#SBATCH --mem=48G
#SBATCH --time=2-00:00:00
#SBATCH --output=logs/rerun_%A_%a.log
# Re-run ONLY the PRs that timed out or were skipped in the first run: no PR time limit, no commit-count limit,
# 4 h safety cap per commit. Submit from the pipeline folder after run_refminer.sbatch has finished:
#   cd pipeline && mkdir -p logs && sbatch --wait run_refminer_rerun.sbatch
# Resumable: submit again to continue.
export PATH=$HOME/gitbin:$PATH GIT_EXEC_PATH=$HOME/gitbin/core   # EDIT FOR YOUR CLUSTER: folder of a recent git
module load java/mysql-connector-j-9.0.0/jdk23                    # EDIT FOR YOUR CLUSTER: a Java 17+ module
source ~/aidev/.venv/bin/activate 2>/dev/null                     # EDIT FOR YOUR CLUSTER: your Python environment
export V3_CLONES=/tmp/rm_clones_$USER
cd "${SLURM_SUBMIT_DIR:-$PWD}"
python3 3_run_refminer.py --shard $SLURM_ARRAY_TASK_ID --of 10 --workers 3 --only-status timeout,skipped --timeout 0 --max-commits 0 --commit-timeout 14400
