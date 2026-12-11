#!/bin/bash
#SBATCH --partition=compute-hf
#SBATCH --job-name=rq3size
#SBATCH --array=0-3
#SBATCH --cpus-per-task=1
#SBATCH --mem=2G
#SBATCH --time=1-00:00:00
#SBATCH --output=%x_%A_%a.log
# 4 workers, one token each (lines 1-4 of ~/.gh_tokens). N = number of shards. Resumable: resubmit if a job ends.
N=${N:-4}
cd "${SLURM_SUBMIT_DIR:-.}" || exit 1   # submit from the rq3 folder
python3 rq3_size_fetch.py --out rq3_size --token-index $SLURM_ARRAY_TASK_ID --shard $SLURM_ARRAY_TASK_ID --of $N
