#!/usr/bin/env python3
"""RQ4 (data: GitHub GraphQL via rq4_fetch.py)
RQ4: review effort, merged agentic vs human refactoring PRs.
Population: selected=1, analysed=1, status in (ok,partial), label pure_agent/pure_human, merge_status = merged, n_ref > 0 (at least one detected refactoring).
Metrics (per PR):
  Time_To_Close_h        merged_at - created_at (hours); GitHub mergedAt (extra fetch) where the database has no merged_at
  Description_Length     len(PR body) chars
  Commits                distinct commits of the PR (pr_commits; fallback DB n_commits)
  Changed_Files          distinct file names touched across the PR's commits
  Additions/Deletions    sum over distinct commits of commit_stats_additions/deletions
  Code_Churn             Additions + Deletions
  Review_Iterations      number of submitted reviews (pr_reviews, state != PENDING)
  Total_Comments         issue comments (pr_comments) + inline review comments (pr_review_comments)
  Reviewer_Responsiveness_h  = her reviewer_workload_hours (avg over reviews of review time - latest earlier review request for that reviewer, else PR creation)
Stats follow compare_pr_metrics.py: Mann-Whitney U two-sided; Cliff's delta = (#(a<b)-#(a>b))/(na*nb) with a=Agent, b=Human;
magnitude: |d|<0.147 Negligible, <0.33 Small, <0.474 Medium, else Large.
"""
import argparse, os, sqlite3, sys
import numpy as np, pandas as pd, pyarrow.parquet as pq
from scipy.stats import mannwhitneyu

ap = argparse.ArgumentParser()
ap.add_argument("--db", default=os.path.expanduser("~/aidev-v6/pipeline/data/refminer_v3.db"))
ap.add_argument("--v3", default=os.path.expanduser("~/aidev/v3"))
ap.add_argument("--events", default=os.path.expanduser("~/aidev-v6/rq4/rq4_events"), help="dir with rq4ev_*of*.jsonl from rq4_fetch2.py (review_requested events)")
ap.add_argument("--fetched", default=os.path.expanduser("~/aidev-v6/rq4/rq4_fetch"), help="dir with rq4_*of*.jsonl from rq4_fetch.py")
ap.add_argument("--out", default="rq4_out")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)

def cols(path, want):
    have = [f.name for f in pq.ParquetFile(path).schema_arrow]
    return [c for c in want if c in have], have

# ---- population
import glob, json
con = sqlite3.connect(a.db)
pop = pd.read_sql("""select pr_id,label,repo,pr_number,created_at,merged_at from pull_requests
 where selected=1 and analysed=1 and status in('ok','partial') and label in('pure_agent','pure_human') and n_ref>0
 and merge_status='merged'""", con)
pop["group"] = pop.label.map({"pure_agent": "Agent", "pure_human": "Human"})
print("population", pop.groupby("group").size().to_dict())
recs = {}
for f in glob.glob(f"{a.fetched}/rq4_*of*.jsonl"):
    for l in open(f):
        try: j = json.loads(l)
        except Exception: continue
        if j.get("status") == "ok": recs[j["pr_id"]] = j
print("fetched ok:", int(pop.pr_id.isin(recs).sum()), "of", len(pop))
pop = pop[pop.pr_id.isin(recs)].copy()
print("analysed (fetched):", pop.groupby("group").size().to_dict())
if pop.group.nunique() < 2: sys.exit("one group has no fetched PRs yet - run rq4_fetch.py first")
pop["created"] = pd.to_datetime(pop.created_at, utc=True, errors="coerce")
pop["merged_at"] = [m if m else recs[p].get("merged_at") for m, p in zip(pop.merged_at, pop.pr_id)]
pop["merged"] = pd.to_datetime(pop.merged_at, utc=True, errors="coerce")
pop["Time_To_Close_h"] = (pop.merged - pop.created).dt.total_seconds() / 3600
R = pop.pr_id.map(recs)
pop["Description_Length"] = [r["body_len"] for r in R]
pop["Commits"] = [r["commits"] for r in R]
pop["Changed_Files"] = [r["changed_files"] for r in R]
pop["Additions"] = [r["additions"] for r in R]
pop["Deletions"] = [r["deletions"] for r in R]
pop["Code_Churn"] = pop.Additions + pop.Deletions
pop["Review_Iterations"] = [sum(1 for x in r["reviews"] if (x[0] or "").upper() != "PENDING") for r in R]
pop["Total_Comments"] = [r["issue_comments"] + r["thread_comments"] for r in R]
# reviewer_workload_hours: exactly as in get_pr_metrics.py (estimate_reviewer_workload_hours):
# per review: submitted_at - latest earlier review_requested for that reviewer (fallback: PR created_at); keep gaps >= 0; average per PR.
ev = {}
for f in glob.glob(f"{a.events}/rq4ev_*of*.jsonl"):
    for l in open(f):
        try: j = json.loads(l)
        except Exception: continue
        if j.get("status") == "ok": ev[j["pr_id"]] = j["requests"]
print("review-request events fetched for", len(ev), "of", len(pop), "PRs")
if len(ev) < 0.95 * len(pop): print("WARNING: run rq4_fetch2.py to completion first; reviewer workload is incomplete")
def workload(created, r, reqs):
    rm = {}
    for t, u in reqs:
        t = pd.to_datetime(t, utc=True, errors="coerce")
        if u and pd.notna(t): rm.setdefault(u, []).append(t)
    for k in rm: rm[k].sort()
    gaps = []
    for st, t, u in r["reviews"]:
        sub = pd.to_datetime(t, utc=True, errors="coerce")
        if pd.isna(sub): continue
        chosen = None
        for ts in reversed(rm.get(u, [])):
            if ts <= sub: chosen = ts; break
        if chosen is None: chosen = created
        if pd.notna(chosen):
            h = (sub - chosen).total_seconds() / 3600
            if h >= 0: gaps.append(h)
    return sum(gaps) / len(gaps) if gaps else np.nan
pop["Reviewer_Responsiveness_h"] = [workload(c, r, ev.get(pid, [])) for c, r, pid in zip(pop.created, R, pop.pr_id)]
print("PRs with truncated review/comment lists:", sum(r.get("truncated", False) for r in R))

METRICS = [("Time_To_Close_h", "Time_To_Close (Hours)"), ("Description_Length", "Description_Length (Char)"),
           ("Commits", "Commits"), ("Changed_Files", "Changed_Files"), ("Additions", "Additions"),
           ("Deletions", "Deletions"), ("Code_Churn", "Code_Churn"), ("Review_Iterations", "Review_Iterations"),
           ("Total_Comments", "Total_Comments"), ("Reviewer_Responsiveness_h", "Reviewer_Responsiveness (Hours)")]

def cliffs_delta(a, b):
    """verbatim logic of compare_pr_metrics.py: (#(a<b) - #(a>b)) / (na*nb); a = Agent, b = Human, so delta < 0 means Agent values are larger."""
    a = np.sort(pd.Series(a).dropna().values); b = np.sort(pd.Series(b).dropna().values)
    if len(a) == 0 or len(b) == 0: return np.nan
    less = np.searchsorted(b, a, side="left").sum()      # pairs with b < a
    more = np.searchsorted(a, b, side="left").sum()      # pairs with a < b
    return float((more - less) / (len(a) * len(b)))

def mag(d):
    d = abs(d)
    return "Negligible" if d < .147 else "Small" if d < .33 else "Medium" if d < .474 else "Large"

rows = []
for k, lab in METRICS:
    g = {n: pop.loc[pop.group == n, k].dropna().astype(float) for n in ("Agent", "Human")}
    r = {"Metric": lab}
    for n in ("Agent", "Human"):
        s = g[n]
        for q, v in zip(["Min", "Q1", "Median", "Mean", "Q3", "Max"],
                        [s.min(), s.quantile(.25), s.median(), s.mean(), s.quantile(.75), s.max()]):
            r[f"{n} {q}"] = round(v, 2)
        r[f"{n} n"] = len(s)
    U, p = mannwhitneyu(g["Agent"], g["Human"], alternative="two-sided")
    d = cliffs_delta(g["Human"], g["Agent"])
    r["P-value"] = p; r["Cliffs_delta"] = round(d, 3); r["Magnitude"] = mag(d)
    rows.append(r)
T = pd.DataFrame(rows)
T.to_csv(f"{a.out}/rq4_table.csv", index=False)
pop.drop(columns=["created", "merged"]).to_csv(f"{a.out}/rq4_pr_metrics.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
print(T.to_string(index=False))

def fp(p): return "<0.001" if p < 1e-3 else f"{p:.3f}"
h = ["<table border=1 cellpadding=4 style='border-collapse:collapse;font:13px sans-serif'>",
     "<tr><th rowspan=2>Metric</th><th colspan=6>Agent PRs</th><th colspan=6>Human PRs</th><th colspan=3>Statistical Analysis</th></tr><tr>"
     + "".join(f"<th>{q}</th>" for q in ["Min", "Q1", "Median", "Mean", "Q3", "Max"] * 2)
     + "<th>P-value</th><th>Cliff's &delta;</th><th>Magnitude</th></tr>"]
for _, r in T.iterrows():
    h.append(f"<tr><td>{r.Metric}</td>" + "".join(f"<td align=right>{r[f'{n} {q}']:,}</td>" for n in ("Agent", "Human")
             for q in ["Min", "Q1", "Median", "Mean", "Q3", "Max"]) + f"<td>{fp(r['P-value'])}</td><td>{r.Cliffs_delta}</td><td>{r.Magnitude}</td></tr>")
h.append("</table>")
open(f"{a.out}/rq4_table.html", "w").write("\n".join(h))
print("done ->", a.out)
