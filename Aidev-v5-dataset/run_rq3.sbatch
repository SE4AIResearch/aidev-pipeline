#!/bin/bash
#SBATCH --job-name=v5-rq3
#SBATCH --partition=compute-v2
#SBATCH --cpus-per-task=2
#SBATCH --mem=32G
#SBATCH --time=1-00:00:00
#SBATCH --output=RQ3/run.log
source "${VENV:-.venv}/bin/activate" 2>/dev/null || true
cd "${SLURM_SUBMIT_DIR:-.}"   # submit from the Aidev-v5-dataset folder
python3 RQ3/rq3_v5.py --out RQ3
