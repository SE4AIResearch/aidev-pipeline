#!/bin/bash
#SBATCH --partition=compute-hf
#SBATCH --job-name=v5fetch
#SBATCH --array=0-15
#SBATCH --cpus-per-task=1
#SBATCH --mem=24G
#SBATCH --time=2-00:00:00
#SBATCH --output=fetch_%A_%a.log
# One worker per GitHub token: worker k uses line k+1 of ~/.gh_tokens and handles every N-th PR starting at k.
# N MUST equal the number of tokens (distinct accounts) and the array size. Resumable: finished PRs are skipped, so resubmit if a job ends.
# Never change N after the first run (output files are named by shard count).
N=${N:-16}
W=${W:-$PWD/work}          # work folder: prs.csv.gz in, out_v2/ (fetched commits) out; submit from classification/scripts
cd "${SLURM_SUBMIT_DIR:-.}" || exit 1
python3 fetch_commits.py --input $W/prs.csv.gz --out $W/out_v2 --token-index $SLURM_ARRAY_TASK_ID --shard $SLURM_ARRAY_TASK_ID --of $N --scope all --batch ${BATCH:-25} --part ${PART:-0} --parts ${PARTS:-1}
