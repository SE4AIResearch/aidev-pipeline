"""Table 1: v5 Dataset split (classification).

The whole AIDev v5 dataset (all_pull_request.parquet, 7,685,281 PRs) split by the classification files (g*_classified.csv,
column "category": agent, hybrid, unclassified; v5 has no human group), with merged / unmerged (merged_at set or not) and
distinct repositories (repo_id). PRs that are in no classification file count as Unclassified.
This study uses the Agent PRs; the v5 database (data/refminer_v5.db) holds only those, so this table is computed from the
raw AIDev v5 files instead of the database (the other v5 tables come from the database, see make_tables_v5.py).

Run from the Aidev-v5-dataset folder (about 30 GB of memory):
  AIDEV_V5_RAW=<AIDev v5 folder> AIDEV_V5_LABELS=<classification output> python3 tables/table_01_dataset_split.py OUT.csv
  (defaults: data/aidev_v5 and data/classify_out, the same as pipeline/prep_v5.py)
"""
import glob, os, re, sys
import pandas as pd
import pyarrow.parquet as pq

out = sys.argv[1] if len(sys.argv) > 1 else "table_01_dataset_split.csv"
ns = {"H": os.path.join(os.environ.get("AIDEV_V5_RAW", "data/aidev_v5"), ""),       # the same folders as pipeline/prep_v5.py
      "C": os.path.join(os.environ.get("AIDEV_V5_LABELS", "data/classify_out"), "")}
lab = pd.concat(ch for f in sorted(glob.glob(ns["C"] + "g*_classified.csv"))
                for ch in pd.read_csv(f, usecols=["pr_id", "category"], dtype=str, chunksize=1000000)).drop_duplicates("pr_id")
lab["pr_id"] = lab["pr_id"].astype("int64")
pr = pq.read_table(ns["H"] + "all_pull_request.parquet", columns=["id", "merged_at", "repo_id"]).to_pandas().rename(columns={"id": "pr_id"})
df = pr.merge(lab, on="pr_id", how="left")
df["category"] = df["category"].fillna("unclassified")
df["m"] = df["merged_at"].notna()
names = {"agent": "Agent", "human": "Human", "hybrid": "Hybrid (human + agent)", "unclassified": "Unclassified"}
order = ["agent", "human", "hybrid", "unclassified"]
rows = []
for c in sorted(df["category"].unique(), key=lambda c: order.index(c) if c in order else 99):
    d = df[df["category"] == c]
    rows.append([names.get(c, c), len(d), round(100.0 * len(d) / len(df), 1), int(d["m"].sum()), int((~d["m"]).sum()), d["repo_id"].nunique()])
rows.append(["Total", len(df), 100.0, int(df["m"].sum()), int((~df["m"]).sum()), df["repo_id"].nunique()])
t = pd.DataFrame(rows, columns=["Group", "PRs", "% of total", "Merged", "Unmerged", "Repositories"])
t.to_csv(out, index=False)
print(t.to_string(index=False))
