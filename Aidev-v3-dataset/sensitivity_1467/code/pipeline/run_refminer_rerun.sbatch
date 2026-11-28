#!/bin/bash
#SBATCH --job-name=rm_rerun
#SBATCH --partition=compute-hf
#SBATCH --array=0-9
#SBATCH --cpus-per-task=4
#SBATCH --mem=48G
#SBATCH --time=2-00:00:00
#SBATCH --output=rerun_%A_%a.out
# Re-run ONLY timeout + skipped PRs: no PR time limit, no commit-count limit, 4 h safety cap per commit. Resumable (re-submit continues).
cd ~/aidev-v6/pipeline
export PATH=$HOME/gitbin:$PATH GIT_EXEC_PATH=$HOME/gitbin/git-core
module load java 2>/dev/null
export V3_CLONES=/tmp/rm_clones_$USER
python3 3_run_refminer.py --shard $SLURM_ARRAY_TASK_ID --of 10 --workers 3 --only-status timeout,skipped --timeout 0 --max-commits 0 --commit-timeout 14400
