#!/bin/bash
#SBATCH --partition=compute-hf
#SBATCH --job-name=rq4authors
#SBATCH --array=0-15
#SBATCH --cpus-per-task=1
#SBATCH --mem=4G
#SBATCH --time=1-00:00:00
#SBATCH --output=%h/aidev-v6/rq4/fetch_%A_%a.log
# One worker per GitHub token (line k+1 of ~/.gh_tokens). N must equal the number of tokens. Resumable: resubmit if a job ends.
N=${N:-16}
cd $HOME/aidev-v6/rq4 || exit 1
python3 rq4_fetch3.py --out rq4_fetch3 --fetched rq4_fetch --token-index $SLURM_ARRAY_TASK_ID --shard $SLURM_ARRAY_TASK_ID --of $N
