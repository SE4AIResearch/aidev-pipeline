#!/bin/bash
#SBATCH --job-name=rm-v3
#SBATCH --partition=compute
#SBATCH --array=0-39%20
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=2-00:00:00
#SBATCH --output=logs/rm_%A_%a.log
export PATH=$HOME/gitbin:$PATH GIT_EXEC_PATH=$HOME/gitbin/core
module load java/mysql-connector-j-9.0.0/jdk23
source ~/aidev/.venv/bin/activate 2>/dev/null
export V3_CLONES=/tmp/rm_clones_$USER
cd ~/aidev-v3-pipeline
python3 3_run_refminer.py --shard $SLURM_ARRAY_TASK_ID --of 40 --workers 3 --timeout 600
