import sys, pandas as pd, pyarrow.parquet as pq
from huggingface_hub import HfApi, hf_hub_download
R = "hao-li/AIDev"
refs = HfApi().list_repo_refs(R, repo_type="dataset")
cand = [("tag", t.name) for t in refs.tags] + [("branch", b.name) for b in refs.branches if not b.ref.startswith(("refs/convert", "refs/pr"))]
paths, rows = {}, {}
for kind, name in cand:
    try:
        p = hf_hub_download(R, "pull_request.parquet", repo_type="dataset", revision=name)
        paths[name] = p; rows[name] = pq.ParquetFile(p).metadata.num_rows
        print(f"{kind:7s} {name:20s} pull_request rows = {rows[name]:,}", flush=True)
    except Exception as e:
        print(f"{kind:7s} {name:20s} no pull_request.parquet ({type(e).__name__})", flush=True)
paper = [n for n, c in rows.items() if c == 33596]
v3 = [n for n, c in rows.items() if c == 33707]
print("\nrelease(s) with 33,596 rows:", paper, "| release(s) with 33,707 rows:", v3)
if not paper or not v3:
    sys.exit("Could not find both releases. Paste the list above to Claude.")
a, b = pd.read_parquet(paths[paper[0]]), pd.read_parquet(paths[v3[0]])
print("columns:", list(b.columns))
ID = "id"
new_ids, miss_ids = set(b[ID]) - set(a[ID]), set(a[ID]) - set(b[ID])
print(f"\nPR ids in v3 not in paper release (new): {len(new_ids)}")
print(f"PR ids in paper release not in v3 (missing): {len(miss_ids)}")
print(f"duplicate ids: paper {a[ID].duplicated().sum()}, v3 {b[ID].duplicated().sum()}")
new, miss = b[b[ID].isin(new_ids)].copy(), a[a[ID].isin(miss_ids)].copy()
new.to_csv("curated_new_in_v3.csv", index=False); miss.to_csv("curated_missing_in_v3.csv", index=False)
for label, d in (("NEW", new), ("MISSING", miss)):
    if not len(d): continue
    print(f"\n== {label} ({len(d)})")
    if "created_at" in d:
        t = pd.to_datetime(d["created_at"], utc=True, errors="coerce")
        print("created_at min/max:", t.min(), "/", t.max())
        print("created after 2025-08-01 (paper cutoff):", int((t >= pd.Timestamp("2025-08-01", tz="UTC")).sum()))
    for c in ("agent", "state"):
        if c in d: print(c, d[c].value_counts().to_dict())
    rc = next((c for c in ("repo_url", "repository_url", "repo") if c in d), None)
    if rc:
        other = a if label == "NEW" else b
        print("distinct repos:", d[rc].nunique(), "| of these repos present in the other release:", int(d[rc].drop_duplicates().isin(set(other[rc])).sum()))
print("\nSaved curated_new_in_v3.csv and curated_missing_in_v3.csv")
