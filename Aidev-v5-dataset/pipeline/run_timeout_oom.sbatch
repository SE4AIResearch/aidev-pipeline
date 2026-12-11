#!/bin/bash
#SBATCH --job-name=rm-v5-oom
#SBATCH --partition=compute-v2
#SBATCH --array=0-95%24
#SBATCH --cpus-per-task=4
#SBATCH --mem=96G
#SBATCH --time=2-00:00:00
#SBATCH --output=logs/rm5oom_%A_%a.log
[ -d "$HOME/gitbin" ] && export PATH=$HOME/gitbin:$PATH GIT_EXEC_PATH=$HOME/gitbin/core   # Jarvis only: newer git
module load java/mysql-connector-j-9.0.0/jdk23 2>/dev/null || true   # Jarvis module; elsewhere put Java 17+ on PATH
source "${VENV:-.venv}/bin/activate" 2>/dev/null || true
export V3_CLONES=${SCRATCH:-/tmp/$USER}/rm_clones_v5full_$USER
mkdir -p ${SCRATCH:-/tmp/$USER}/jtmp_$SLURM_JOB_ID && export TMPDIR=${SCRATCH:-/tmp/$USER}/jtmp_$SLURM_JOB_ID JAVA_TOOL_OPTIONS="-Djava.io.tmpdir=$TMPDIR" && trap "rm -rf $TMPDIR" EXIT
cd "${SLURM_SUBMIT_DIR:-.}"   # submit from the pipeline/ folder
sleep $(( (SLURM_ARRAY_TASK_ID % 16) * 20 )); export V3_DATA=${V3_DATA:-$PWD/data}
python3 3_run_refminer.py --shard $SLURM_ARRAY_TASK_ID --of 96 --workers 2 --only-status timeout,skipped --timeout 0 --max-commits 0 --commit-timeout 14400
