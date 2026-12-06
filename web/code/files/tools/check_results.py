#!/usr/bin/env python3
"""Acceptance test: compares regenerated outputs with the published reference outputs.
Counts and text must be identical; decimal values must agree within a relative tolerance (default 1e-9).
Rows are compared regardless of order. Exits with status 1 if any file fails.
  python3 check_results.py --out <output folder with rq1/ rq2/ rq3/ rq4/ ...> --ref <reference folder with the same layout>"""
import argparse, glob, os, sys
import numpy as np, pandas as pd

SKIP = {"rq1_analysed_prs.csv", "rq1_filled_text.csv"}          # inputs, not results
ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); ap.add_argument("--ref", required=True)
ap.add_argument("--rtol", type=float, default=1e-9); a = ap.parse_args()

TIES = {"rq3_A_top10.csv"}                                       # ranks of tied counts have no fixed order

def norm(df):
    num = [c for c in df.columns if pd.api.types.is_float_dtype(df[c])]
    for c in df.columns:                                          # text: empty cells as "" (pandas 3 keeps them as missing)
        if c not in num: df[c] = df[c].astype(object).where(df[c].notna(), "").astype(str)
    key = [c for c in df.columns if c not in num]
    srt = df.assign(**{f"_r_{c}": df[c].round(6) for c in num})
    return srt.sort_values(key + [f"_r_{c}" for c in num], kind="stable", na_position="last").reset_index(drop=True)[list(df.columns)], num

fails = passes = 0
for ref in sorted(glob.glob(os.path.join(a.ref, "**", "*.csv"), recursive=True)):
    rel = os.path.relpath(ref, a.ref); name = os.path.basename(ref)
    if name in SKIP: continue
    out = os.path.join(a.out, rel)
    if not os.path.exists(out): print(f"FAIL  {rel}: not produced"); fails += 1; continue
    r, o = pd.read_csv(ref), pd.read_csv(out); why = None
    if name in TIES:
        r, o = r.drop(columns=[c for c in r.columns if "rank" in c.lower()]), o.drop(columns=[c for c in o.columns if "rank" in c.lower()])
    if list(r.columns) != list(o.columns): why = "different columns"
    elif len(r) != len(o): why = f"{len(o)} rows, expected {len(r)}"
    else:
        r, num = norm(r); o, _ = norm(o)
        for c in r.columns:
            if c in num:
                ok = np.isclose(r[c].to_numpy(float), o[c].to_numpy(float), rtol=a.rtol, atol=0, equal_nan=True)
            else:
                ok = (r[c] == o[c]).to_numpy()
            if not ok.all(): why = f"column {c}: {int((~ok).sum())} values differ"; break
    if why: print(f"FAIL  {rel}: {why}"); fails += 1
    else: print(f"PASS  {rel}"); passes += 1
print(f"\n{passes} passed, {fails} failed")
sys.exit(1 if fails or not passes else 0)
