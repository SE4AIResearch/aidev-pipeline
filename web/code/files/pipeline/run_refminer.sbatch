#!/bin/bash
#SBATCH --job-name=rm-v6
#SBATCH --partition=compute-v2                     # EDIT FOR YOUR CLUSTER
#SBATCH --array=0-9
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=1-00:00:00
#SBATCH --output=logs/rm_%A_%a.log
# First RefactoringMiner run over every selected PR. Submit from the pipeline folder after "mkdir -p logs":
#   cd pipeline && mkdir -p logs && sbatch --wait run_refminer.sbatch
# The database is $V3_DATA/refminer_v3.db (default: data/refminer_v3.db). Resumable: submit again until every shard prints "Done".
export PATH=$HOME/gitbin:$PATH GIT_EXEC_PATH=$HOME/gitbin/core   # EDIT FOR YOUR CLUSTER: folder of a recent git
module load java/mysql-connector-j-9.0.0/jdk23                    # EDIT FOR YOUR CLUSTER: a Java 17+ module
source ~/aidev/.venv/bin/activate 2>/dev/null                     # EDIT FOR YOUR CLUSTER: your Python environment
export V3_CLONES=/tmp/rm_clones_$USER
cd "${SLURM_SUBMIT_DIR:-$PWD}"
python3 3_run_refminer.py --shard $SLURM_ARRAY_TASK_ID --of 10 --workers 3 --timeout 900 --commit-timeout 300
