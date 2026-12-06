#!/bin/bash
#SBATCH --job-name=rm-v5-oom
#SBATCH --partition=compute-v2
#SBATCH --array=0-95%24
#SBATCH --cpus-per-task=4
#SBATCH --mem=96G
#SBATCH --time=2-00:00:00
#SBATCH --output=/home/vsanghra/aidev-v5-run/full/v5/pipeline/logs/rm5oom_%A_%a.log
export PATH=$HOME/gitbin:$PATH GIT_EXEC_PATH=$HOME/gitbin/core
module load java/mysql-connector-j-9.0.0/jdk23
source ~/aidev/.venv/bin/activate 2>/dev/null
export V3_DATA=$HOME/aidev-v5-run/full/v5/pipeline/data
export V3_CLONES=/local/$USER/rm_clones_v5full_$USER
mkdir -p /local/$USER/jtmp_$SLURM_JOB_ID && export TMPDIR=/local/$USER/jtmp_$SLURM_JOB_ID JAVA_TOOL_OPTIONS="-Djava.io.tmpdir=$TMPDIR" && trap "rm -rf $TMPDIR" EXIT
cd $HOME/aidev-v5-run/full/v5/pipeline
sleep $(( (SLURM_ARRAY_TASK_ID % 16) * 20 )); python3 3_run_refminer.py --shard $SLURM_ARRAY_TASK_ID --of 96 --workers 2 --only-status timeout,skipped --timeout 0 --max-commits 0 --commit-timeout 14400
