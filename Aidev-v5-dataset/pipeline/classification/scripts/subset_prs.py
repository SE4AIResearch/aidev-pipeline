"""Cut a subset of prs.csv.gz by PR ids from a parquet table (streaming).
  python3 subset_prs.py prs.csv.gz <ids.parquet with column id> prs_curated.csv.gz"""
import sys, gzip, pandas as pd, pyarrow.parquet as pq
src, ids_pq, out = sys.argv[1:4]
ids = set(pq.read_table(ids_pq, columns=["id"]).column(0).to_pylist()); n = 0; first = True
with gzip.open(out, "wt", newline="", encoding="utf-8") as w:
    for ch in pd.read_csv(src, chunksize=200000, dtype=str, keep_default_na=False):
        k = ch[ch["pr_id"].astype("int64").isin(ids)]; n += len(k); k.to_csv(w, index=False, header=first); first = False
print("subset PRs:", f"{n:,}", "of", f"{len(ids):,}", "requested ->", out)
