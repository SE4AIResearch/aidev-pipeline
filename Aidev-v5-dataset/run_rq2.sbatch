#!/bin/bash
#SBATCH --job-name=v5-rq2
#SBATCH --partition=compute-v2
#SBATCH --cpus-per-task=2
#SBATCH --mem=32G
#SBATCH --time=1-00:00:00
#SBATCH --output=/home/vsanghra/aidev-v5-dataset/RQ2/run.log
source ~/aidev/.venv/bin/activate
cd ~/aidev-v5-dataset
python3 RQ2/rq2_v5.py --rq1 RQ1 --out RQ2
