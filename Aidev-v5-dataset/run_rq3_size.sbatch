#!/bin/bash
#SBATCH --job-name=v5-rq3size
#SBATCH --partition=compute-v2
#SBATCH --cpus-per-task=1
#SBATCH --mem=4G
#SBATCH --time=2-00:00:00
#SBATCH --output=RQ3/size_%a.log
source "${VENV:-.venv}/bin/activate" 2>/dev/null || true
cd "${SLURM_SUBMIT_DIR:-.}"   # submit from the Aidev-v5-dataset folder
python3 RQ3/rq3_size_fetch_v5.py --shard $SLURM_ARRAY_TASK_ID --of $SLURM_ARRAY_TASK_COUNT --token-index $SLURM_ARRAY_TASK_ID
