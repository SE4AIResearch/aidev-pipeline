"""Writes pr_commits.csv.gz from the dataset's commit table, with FULL messages (nothing shortened).
This table is only a fallback for PRs GitHub no longer serves. It has no OIDs / account types / parents, so classify.py never treats it as complete evidence.
  python3 export_dataset_commits.py <folder with pr_commits.parquet> pr_commits.csv.gz
"""
import sys, pandas as pd
V = sys.argv[1] if len(sys.argv) > 1 else "."
OUT = sys.argv[2] if len(sys.argv) > 2 else "pr_commits.csv.gz"
d = pd.read_parquet(f"{V}/pr_commits.parquet")
keep = [c for c in ("pr_id", "sha", "oid", "author", "committer", "message") if c in d.columns]
d = d[keep].copy()
for c in ("author", "committer", "message"): d[c] = d[c].fillna("").astype(str)
d.to_csv(OUT, index=False, compression="gzip")
print("commits written:", len(d), "for", d["pr_id"].nunique(), "PRs ->", OUT, "| columns:", keep)
