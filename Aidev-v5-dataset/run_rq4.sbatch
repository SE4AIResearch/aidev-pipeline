#!/bin/bash
#SBATCH --job-name=v5-rq4
#SBATCH --partition=compute-v2
#SBATCH --cpus-per-task=2
#SBATCH --mem=48G
#SBATCH --time=1-00:00:00
#SBATCH --output=RQ4/run.log
source "${VENV:-.venv}/bin/activate" 2>/dev/null || true
cd "${SLURM_SUBMIT_DIR:-.}"   # submit from the Aidev-v5-dataset folder
python3 RQ4/rq4_v5.py --out RQ4
