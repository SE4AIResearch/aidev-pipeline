"""Run on the Mac with ~/venv-aidev/bin/python3. Builds prs.csv.gz (all 939,409 v3 PRs) for the fetch job."""
import re, sys, pandas as pd
V = sys.argv[1] if len(sys.argv) > 1 else "."
OUT = sys.argv[2] if len(sys.argv) > 2 else "prs.csv.gz"
rx = re.compile(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)")
parts = []
for f in ("all_pull_request", "human_pull_request"):
    d = pd.read_parquet(f"{V}/{f}.parquet")
    d["src"] = f
    parts.append(d)
d = pd.concat(parts, ignore_index=True)
m = d["html_url"].astype(str).str.extract(rx)
d["owner"], d["repo"], d["number"] = m[0], m[1], m[2]
bad = d["owner"].isna().sum()
d["body"] = d["body"].fillna("").astype(str).str.slice(0, 1500)
d["title"] = d["title"].fillna("").astype(str)
d = d.rename(columns={"id": "pr_id"})
cols = ["pr_id", "owner", "repo", "number", "agent", "user", "state", "created_at", "merged_at", "src", "html_url", "title", "body"]
d[cols].dropna(subset=["owner"]).to_csv(OUT, index=False, compression="gzip")
print("PRs written:", len(d) - bad, "| unparsable url:", bad, "->", OUT)
