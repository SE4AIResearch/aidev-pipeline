#!/usr/bin/env python3
"""Stream-compare AIDev v3 vs v5 (read-only, low memory: never loads body/title).
usage: python3 tools/compare_v3_v5.py --v3 ~/aidev/v3 --v5 ~/aidev/v5 --out ~/compare_v3_v5"""
import argparse, os, pandas as pd, pyarrow.parquet as pq
ap = argparse.ArgumentParser(); ap.add_argument("--v3", required=True); ap.add_argument("--v5", required=True); ap.add_argument("--out", default="compare_v3_v5"); a = ap.parse_args()
os.makedirs(a.out, exist_ok=True); L = []
def P(*x):
    s = " ".join(str(i) for i in x); print(s, flush=True); L.append(s)
COLS = ["id", "agent", "user", "repo_id", "repo_url", "state", "created_at", "merged_at"]
def stream(path):
    f = pq.ParquetFile(path); cols = [c for c in COLS if c in f.schema_arrow.names]; parts = []
    for i in range(f.metadata.num_row_groups):
        t = f.read_row_group(i, columns=cols).to_pandas()
        for c in ("agent", "state", "user", "repo_url"):
            if c in t: t[c] = t[c].astype("category")
        t["created_at"] = pd.to_datetime(t["created_at"], utc=True, errors="coerce"); t["merged"] = t["merged_at"].notna(); t = t.drop(columns=["merged_at"])
        parts.append(t); print("  rowgroup", i + 1, "/", f.metadata.num_row_groups, flush=True)
    return pd.concat(parts, ignore_index=True)
def describe(name, d):
    P(f"\n=== {name}: {len(d):,} rows | unique id {d.id.nunique():,} | duplicated ids {len(d)-d.id.nunique():,}")
    P("created_at:", d.created_at.min(), "->", d.created_at.max(), "| null dates:", int(d.created_at.isna().sum()))
    if "repo_url" in d: P("repos:", f"{d.repo_url.nunique():,}", "| users:", f"{d.user.nunique():,}")
    P("merged:", f"{int(d.merged.sum()):,}"); P("states:", d.state.value_counts().to_dict())
    P("agents:\n" + d.agent.value_counts(dropna=False).to_string())
P("loading v3 ..."); v3a = stream(f"{a.v3}/all_pull_request.parquet"); v3h = stream(f"{a.v3}/human_pull_request.parquet")
P("loading v5 all_pull_request ..."); v5 = stream(f"{a.v5}/all_pull_request.parquet")
P("loading v5 pull_request ..."); v5c = stream(f"{a.v5}/pull_request.parquet")
describe("v3 all_pull_request", v3a); describe("v3 human_pull_request", v3h); describe("v5 all_pull_request", v5); describe("v5 pull_request (curated?)", v5c)
i3a, i3h, i5, i5c = (set(x.id.values) for x in (v3a, v3h, v5, v5c))
P("\n=== ID OVERLAP ===")
P(f"v3 agentic in v5 all: {len(i3a & i5):,} of {len(i3a):,} | missing from v5: {len(i3a - i5):,}")
P(f"v3 human   in v5 all: {len(i3h & i5):,} of {len(i3h):,} | missing from v5: {len(i3h - i5):,}")
P(f"v5 all not in v3 (agentic or human): {len(i5 - i3a - i3h):,}")
P(f"v5 curated pull_request in v5 all: {len(i5c & i5):,} of {len(i5c):,}")
P(f"v3 human ids found in v5 curated: {len(i3h & i5c):,}")
if "agent" in v5:
    P("\nv5 agent values for the v3-human ids:", v5[v5.id.isin(i3h)].agent.value_counts(dropna=False).to_dict())
    t = pd.concat([v3a.agent.value_counts().rename("v3_agentic"), v5.agent.value_counts().rename("v5_all"), v5c.agent.value_counts().rename("v5_curated")], axis=1).fillna(0).astype(int)
    t.to_csv(f"{a.out}/agents.csv"); P("\nagent table:\n" + t.to_string())
r3 = set(v3a.repo_url.astype(str)) | set(v3h.repo_url.astype(str)); r5 = set(v5.repo_url.astype(str))
P(f"\nrepos v3 {len(r3):,} | v5 {len(r5):,} | v3 repos in v5 {len(r3 & r5):,}")
m = v3a.merge(v5, on="id", suffixes=("_3", "_5"))
for c in ("agent", "state", "merged", "repo_url"): P(f"shared agentic ids with changed {c}:", int((m[c + "_3"].astype(str) != m[c + "_5"].astype(str)).sum()))
open(f"{a.out}/summary.txt", "w").write("\n".join(L)); P("\nwritten", f"{a.out}/summary.txt")
