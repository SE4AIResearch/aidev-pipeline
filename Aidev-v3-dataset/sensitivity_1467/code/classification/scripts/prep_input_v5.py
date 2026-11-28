"""Builds prs.csv.gz for AIDev v5 by STREAMING row groups (7.7M PRs, FULL bodies, low memory). Same columns as prep_input.py.
  python3 prep_input_v5.py <v5 folder> prs.csv.gz [--include-human-from <folder with human_pull_request.parquet>]"""
import csv, gzip, re, sys, pyarrow.parquet as pq, pandas as pd
V, OUT = sys.argv[1], sys.argv[2]
HUM = sys.argv[sys.argv.index("--include-human-from") + 1] if "--include-human-from" in sys.argv else None
rx = re.compile(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)")
cols = ["pr_id", "owner", "repo", "number", "agent", "user", "state", "created_at", "merged_at", "src", "html_url", "title", "body"]
n = bad = 0; first = True
def emit(d, src, w):
    global n, bad, first
    m = d["html_url"].astype(str).str.extract(rx); d = d.assign(src=src, owner=m[0], repo=m[1], number=m[2]).rename(columns={"id": "pr_id"})
    d["body"] = d["body"].fillna("").astype(str); d["title"] = d["title"].fillna("").astype(str)
    ok = d["owner"].notna(); bad += int((~ok).sum()); d = d[ok][cols]; n += len(d)
    d.to_csv(w, index=False, header=first); first = False
with gzip.open(OUT, "wt", newline="", encoding="utf-8") as w:
    for name in ("all_pull_request",) + (("human_pull_request",) if HUM else ()):
        f = pq.ParquetFile(f"{HUM if name == 'human_pull_request' else V}/{name}.parquet")
        for i in range(f.metadata.num_row_groups):
            emit(f.read_row_group(i).to_pandas(), name, w); print(name, "rowgroup", i + 1, "/", f.metadata.num_row_groups, "| PRs so far", f"{n:,}", flush=True)
print("PRs written:", f"{n:,}", "| unparsable url:", bad, "->", OUT)
c = pq.read_table(f"{V}/pr_commits.parquet", columns=["pr_id"]).column(0).to_pandas()
print("v5 pr_commits table covers", f"{c.nunique():,}", "PRs,", f"{len(c):,}", "commit rows (fallback only)")
