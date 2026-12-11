#!/bin/bash
#SBATCH --job-name=v5helper
#SBATCH --partition=compute-hf
#SBATCH --cpus-per-task=1
#SBATCH --mem=24G
#SBATCH --time=2-00:00:00
#SBATCH --output=helper_%j.log
W=${W:-$PWD/work}          # work folder: prs.csv.gz in, out_v2/ (fetched commits) out; submit from classification/scripts
cd "${SLURM_SUBMIT_DIR:-.}" || exit 1
python3 fetch_commits.py --input $W/prs.csv.gz --out $W/out_v2 --token-index $TOKEN --shard $SHARD --of 16 --scope all --batch 5 --part $PART --parts $PARTS --suffix _h$PART
