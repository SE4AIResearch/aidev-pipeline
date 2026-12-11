#!/bin/bash
#SBATCH --job-name=v5-rq4f3
#SBATCH --partition=compute-v2
#SBATCH --cpus-per-task=1
#SBATCH --mem=8G
#SBATCH --time=2-00:00:00
#SBATCH --output=RQ4/f3_%a.log
source "${VENV:-.venv}/bin/activate" 2>/dev/null || true
cd "${SLURM_SUBMIT_DIR:-.}"   # submit from the Aidev-v5-dataset folder
python3 RQ4/rq4_fetch3_v5.py --shard $SLURM_ARRAY_TASK_ID --of $SLURM_ARRAY_TASK_COUNT --token-index $SLURM_ARRAY_TASK_ID
