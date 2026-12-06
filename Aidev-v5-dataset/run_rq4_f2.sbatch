#!/bin/bash
#SBATCH --job-name=v5-rq4f2
#SBATCH --partition=compute-v2
#SBATCH --cpus-per-task=1
#SBATCH --mem=8G
#SBATCH --time=2-00:00:00
#SBATCH --output=/home/vsanghra/aidev-v5-dataset/RQ4/f2_%a.log
source ~/aidev/.venv/bin/activate
cd ~/aidev-v5-dataset
python3 RQ4/rq4_fetch2_v5.py --shard $SLURM_ARRAY_TASK_ID --of $SLURM_ARRAY_TASK_COUNT --token-index $SLURM_ARRAY_TASK_ID
