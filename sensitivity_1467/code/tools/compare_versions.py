#!/usr/bin/env python3
"""Inspect and compare two AIDev dataset folders (parquet files). No RefactoringMiner, read-only.
usage: python3 tools/compare_versions.py --old DIR_V3 --new DIR_V5 --out compare_v3_v5
"""
import argparse, os, sys, glob
import pyarrow.parquet as pq, pandas as pd

def files(d): return {os.path.basename(p)[:-8]: p for p in sorted(glob.glob(os.path.join(d, "**", "*.parquet"), recursive=True))}

def meta(p):
    f = pq.ParquetFile(p); return f.metadata.num_rows, [c for c in f.schema_arrow.names], os.path.getsize(p)

def load(p, want):
    cols = [c for c in pq.ParquetFile(p).schema_arrow.names if c in want]
    return pd.read_parquet(p, columns=cols) if cols else pd.DataFrame()

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--old", required=True); ap.add_argument("--new", required=True); ap.add_argument("--out", default="compare_v3_v5")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    o, n = files(a.old), files(a.new); L = []
    P = lambda *x: (print(*x), L.append(" ".join(str(i) for i in x)))
    P("== TABLES (rows / size MB) ==")
    rows = []
    for t in sorted(set(o) | set(n)):
        ro = meta(o[t]) if t in o else (None, [], 0); rn = meta(n[t]) if t in n else (None, [], 0)
        rows.append(dict(table=t, v3_rows=ro[0], v5_rows=rn[0], diff=(rn[0] - ro[0]) if ro[0] is not None and rn[0] is not None else None,
                         v3_mb=round(ro[2]/1e6, 1), v5_mb=round(rn[2]/1e6, 1), cols_added=",".join(sorted(set(rn[1]) - set(ro[1]))), cols_removed=",".join(sorted(set(ro[1]) - set(rn[1])))))
    T = pd.DataFrame(rows); T.to_csv(f"{a.out}/tables.csv", index=False); P(T.to_string(index=False))
    for name in ("all_pull_request", "human_pull_request"):
        if name not in o or name not in n: P(f"\n!! {name} missing in one version"); continue
        want = {"id", "number", "agent", "user", "user_id", "repo_url", "html_url", "state", "created_at", "merged_at", "closed_at"}
        x, y = load(o[name], want), load(n[name], want); P(f"\n== {name} ==")
        P("rows v3/v5:", len(x), len(y), "| unique id:", x["id"].nunique(), y["id"].nunique())
        for c in ("created_at",):
            if c in x and c in y: P("created_at range v3:", pd.to_datetime(x[c], utc=True).min(), "→", pd.to_datetime(x[c], utc=True).max(), "| v5:", pd.to_datetime(y[c], utc=True).min(), "→", pd.to_datetime(y[c], utc=True).max())
        if "repo_url" in x and "repo_url" in y: P("repos v3/v5:", x.repo_url.nunique(), y.repo_url.nunique(), "| in both:", len(set(x.repo_url) & set(y.repo_url)))
        if "user" in x and "user" in y: P("users v3/v5:", x.user.nunique(), y.user.nunique())
        ix, iy = set(x["id"]), set(y["id"]); P("PR ids only in v3:", len(ix - iy), "| only in v5:", len(iy - ix), "| in both:", len(ix & iy))
        if "agent" in x and "agent" in y:
            ag = pd.concat([x.agent.value_counts().rename("v3"), y.agent.value_counts().rename("v5")], axis=1).fillna(0).astype(int); ag["diff"] = ag.v5 - ag.v3
            P("per agent:\n" + ag.to_string()); ag.to_csv(f"{a.out}/{name}_agents.csv")
        if "state" in x and "state" in y:
            st = pd.concat([x.state.value_counts().rename("v3"), y.state.value_counts().rename("v5")], axis=1).fillna(0).astype(int); P("per state:\n" + st.to_string())
        if "merged_at" in x and "merged_at" in y: P("merged v3/v5:", int(x.merged_at.notna().sum()), int(y.merged_at.notna().sum()))
        # rows whose content changed for shared ids
        both = x.merge(y, on="id", suffixes=("_3", "_5"))
        for c in ("state", "merged_at", "agent", "html_url", "repo_url"):
            if f"{c}_3" in both: d = (both[f"{c}_3"].fillna("").astype(str) != both[f"{c}_5"].fillna("").astype(str)).sum(); P(f"shared ids with changed {c}:", int(d))
    out = f"{a.out}/summary.txt"; open(out, "w").write("\n".join(L)); print("\nwritten", out, "and", f"{a.out}/tables.csv")
main()
