#!/bin/bash
#SBATCH --job-name=v5-rq1
#SBATCH --partition=compute-v2
#SBATCH --cpus-per-task=2
#SBATCH --mem=32G
#SBATCH --time=1-00:00:00
#SBATCH --output=/home/vsanghra/aidev-v5-dataset/RQ1/run.log
source ~/aidev/.venv/bin/activate
cd ~/aidev-v5-dataset
python3 extract_text.py && python3 RQ1/rq1_v5.py --out RQ1 
