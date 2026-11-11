"""Mac, with ~/venv-aidev/bin/python3: writes pr_commits.csv.gz from the dataset's commit table."""
import sys, pandas as pd
V = sys.argv[1] if len(sys.argv) > 1 else "."
OUT = sys.argv[2] if len(sys.argv) > 2 else "pr_commits.csv.gz"
d = pd.read_parquet(f"{V}/pr_commits.parquet")[["pr_id", "author", "committer", "message"]]
for c in ("author", "committer"): d[c] = d[c].fillna("").astype(str)
m = d["message"].fillna("").astype(str)
d["message"] = m.where(m.str.len() <= 2000, m.str.slice(0, 1000) + "\n...\n" + m.str.slice(-1000))
d.to_csv(OUT, index=False, compression="gzip")
print("commits written:", len(d), "for", d["pr_id"].nunique(), "PRs ->", OUT)
