#!/bin/bash
#SBATCH --job-name=v5helper
#SBATCH --partition=compute-hf
#SBATCH --cpus-per-task=1
#SBATCH --mem=24G
#SBATCH --time=2-00:00:00
#SBATCH --output=/home/vsanghra/labels_v5_work/helper_%j.log
W=$HOME/labels_v5_work
cd $HOME/aidev-v6/labels/scripts || exit 1
python3 fetch_commits.py --input $W/prs.csv.gz --out $W/out_v2 --token-index $TOKEN --shard $SHARD --of 16 --scope all --batch 5 --part $PART --parts $PARTS --suffix _h$PART
