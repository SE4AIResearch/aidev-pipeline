#!/bin/bash
#SBATCH --job-name=v5-rq4
#SBATCH --partition=compute-v2
#SBATCH --cpus-per-task=2
#SBATCH --mem=48G
#SBATCH --time=1-00:00:00
#SBATCH --output=/home/vsanghra/aidev-v5-dataset/RQ4/run.log
source ~/aidev/.venv/bin/activate
cd ~/aidev-v5-dataset
python3 RQ4/rq4_v5.py --out RQ4
