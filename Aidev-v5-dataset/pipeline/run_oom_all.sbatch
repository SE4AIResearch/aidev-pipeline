#!/bin/bash
#SBATCH --job-name=rm-v5-full
#SBATCH --partition=compute-v2
#SBATCH --array=0,1,2,3,4,5,7,10,11,12,14,15,16,18,20,22,23,24,25,27,28,30,32,33,34,35,36,37,38,39,40,41,42,43,44,46,47,48,49,50,52,53,54,55,56,59,61,63,68%12
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=1-00:00:00
#SBATCH --output=logs/rm5_%A_%a.log
[ -d "$HOME/gitbin" ] && export PATH=$HOME/gitbin:$PATH GIT_EXEC_PATH=$HOME/gitbin/core   # Jarvis only: newer git
module load java/mysql-connector-j-9.0.0/jdk23 2>/dev/null || true   # Jarvis module; elsewhere put Java 17+ on PATH
source "${VENV:-.venv}/bin/activate" 2>/dev/null || true
export V3_CLONES=${SCRATCH:-/tmp/$USER}/rm_clones_v5full_$USER
mkdir -p ${SCRATCH:-/tmp/$USER}/jtmp_$SLURM_JOB_ID && export TMPDIR=${SCRATCH:-/tmp/$USER}/jtmp_$SLURM_JOB_ID JAVA_TOOL_OPTIONS="-Djava.io.tmpdir=$TMPDIR" && trap "rm -rf $TMPDIR" EXIT
cd "${SLURM_SUBMIT_DIR:-.}"   # submit from the pipeline/ folder
export V3_DATA=${V3_DATA:-$PWD/data}
python3 3_run_refminer.py --shard $SLURM_ARRAY_TASK_ID --of 96 --workers 3 --timeout 900 --commit-timeout 300
