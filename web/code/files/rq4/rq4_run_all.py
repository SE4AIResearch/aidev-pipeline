#!/usr/bin/env python3
"""RQ4 (data: GitHub GraphQL via rq4_fetch.py)
RQ4: review effort, merged agentic vs human refactoring PRs.
Population: selected=1, analysed=1, status in (ok,partial), label pure_agent/pure_human, merge_status = merged, n_ref > 0 (at least one detected refactoring).
Metrics (per PR):
  Time_To_Merge_h        merged_at - created_at (hours); GitHub mergedAt (extra fetch) where the database has no merged_at
  Description_Length     len(PR body) chars
  Commits                GitHub PR-level commits.totalCount
  Changed_Files          GitHub PR-level changedFiles
  Additions/Deletions    GitHub PR-level additions / deletions
  Code_Churn             Additions + Deletions
  Review_Iterations      submitted reviews (state != PENDING) by accounts other than the PR author that are not bots
  Total_Comments         issue comments + inline review comments by accounts other than the PR author that are not bots
  Reviewer_Responsiveness_h  = her reviewer_workload_hours (avg over those reviews of review time - latest earlier review request for that reviewer, else PR creation)
Stats follow compare_pr_metrics.py: Mann-Whitney U two-sided; Cliff's delta = (#(a<b)-#(a>b))/(na*nb) with a=Human, b=Agent, so a positive delta means the Agent value is larger;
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
ap.add_argument("--authors", default=os.path.expanduser("~/aidev-v6/rq4/rq4_fetch3"), help="dir with rq4c_*of*.jsonl from rq4_fetch3.py (author of every comment and review)")
ap.add_argument("--human-ids", default="", help="CSV with a pr_id column; if given, the Human group is limited to these PRs")
ap.add_argument("--out", default="rq4_out")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)

def cols(path, want):
    have = [f.name for f in pq.ParquetFile(path).schema_arrow]
    return [c for c in want if c in have], have

# ---- population
import glob, json
con = sqlite3.connect(a.db)
_pc = {r[1] for r in con.execute("pragma table_info(pull_requests)")}
AGENT = "coalesce(nullif(agent_resolved,''), agent)" if "agent_resolved" in _pc else "agent"
pop = pd.read_sql(f"""select pr_id,label,repo,pr_number,created_at,merged_at,{AGENT} as agent from pull_requests
 where selected=1 and analysed=1 and status in('ok','partial') and label in('pure_agent','pure_human') and n_ref>0
 and merge_status='merged'""", con)
if a.human_ids: pop = pop[(pop.label == "pure_agent") | pop.pr_id.isin(pd.read_csv(a.human_ids).pr_id)]
pop["group"] = pop.label.map({"pure_agent": "Agent", "pure_human": "Human"})
print("population", pop.groupby("group").size().to_dict())
recs = {}
for f in glob.glob(f"{a.fetched}/rq4_*of*.jsonl"):
    for l in open(f):
        try: j = json.loads(l)
        except Exception: continue
        if j.get("status") == "ok": recs[j["pr_id"]] = j
print("fetched ok:", int(pop.pr_id.isin(recs).sum()), "of", len(pop))
au = {}
for f in glob.glob(f"{a.authors}/rq4c_*of*.jsonl"):
    for l in open(f):
        try: j = json.loads(l)
        except Exception: continue
        if j.get("status") == "ok": au[j["pr_id"]] = j
print("author data fetched for", int(pop.pr_id.isin(au).sum()), "of", int(pop.pr_id.isin(recs).sum()), "fetched PRs")
miss = pop[pop.pr_id.isin(recs) & ~pop.pr_id.isin(au)]
if len(miss): print(f"{len(miss)} fetched PRs have no author data (not found on GitHub in the author fetch) and are left out:", miss.group.value_counts().to_dict())
pop = pop[pop.pr_id.isin(recs) & pop.pr_id.isin(au)].copy()
print("analysed (fetched):", pop.groupby("group").size().to_dict())
if pop.group.nunique() < 2: sys.exit("one group has no fetched PRs yet - run rq4_fetch.py first")
pop["created"] = pd.to_datetime(pop.created_at, utc=True, errors="coerce")
pop["merged_at"] = [m if isinstance(m, str) and m else recs[p].get("merged_at") for m, p in zip(pop.merged_at, pop.pr_id)]  # works with any pandas version (missing = None or NaN)
pop["merged"] = pd.to_datetime(pop.merged_at, utc=True, errors="coerce")
pop["Time_To_Merge_h"] = (pop.merged - pop.created).dt.total_seconds() / 3600
R = pop.pr_id.map(recs)
pop["Description_Length"] = [r["body_len"] for r in R]
pop["Commits"] = [r["commits"] for r in R]
pop["Changed_Files"] = [r["changed_files"] for r in R]
pop["Additions"] = [r["additions"] for r in R]
pop["Deletions"] = [r["deletions"] for r in R]
pop["Code_Churn"] = pop.Additions + pop.Deletions
ATYPE = {}
for j in au.values():
    for k in ("issue_comments", "inline_comments", "reviews"):
        for u, t in j[k]:
            if u and t: ATYPE[u] = t
BOT_LOGINS = {"copilot", "copilot-pull-request-reviewer", "coderabbitai", "claassistant", "wolfssl-bot", "lightdash-bot", "botberry", "owidbot"}
def BOT(u): return not u or u.endswith("[bot]") or u.lower() in BOT_LOGINS or ATYPE.get(u) == "Bot"
def human_reviews(r):
    return [x for x in r["reviews"] if (x[0] or "").upper() != "PENDING" and x[2] != r["author"] and not BOT(x[2])]
def human_comments(r, j):
    return [u for u, t in j["issue_comments"] + j["inline_comments"] if u != r["author"] and not BOT(u)]
pop["Review_Iterations"] = [len(human_reviews(r)) for r in R]
pop["Total_Comments"] = [len(human_comments(r, au[pid])) for r, pid in zip(R, pop.pr_id)]
# reviewer_workload_hours: exactly as in get_pr_metrics.py (estimate_reviewer_workload_hours):
# per review: submitted_at - latest earlier review_requested for that reviewer (fallback: PR created_at); keep gaps >= 0; average per PR.
ev = {}
for f in glob.glob(f"{a.events}/rq4ev_*of*.jsonl"):
    for l in open(f):
        try: j = json.loads(l)
        except Exception: continue
        if j.get("status") == "ok": ev[j["pr_id"]] = j["requests"]
n_ev = int(pop.pr_id.isin(ev).sum())
print("review-request events available for", n_ev, "of", len(pop), "analysed PRs")
if n_ev < 0.95 * len(pop): print("WARNING: run rq4_fetch2.py to completion first; reviewer workload is incomplete")
def workload(created, r, reqs):
    rm = {}
    for t, u in reqs:
        t = pd.to_datetime(t, utc=True, errors="coerce")
        if u and pd.notna(t): rm.setdefault(u, []).append(t)
    for k in rm: rm[k].sort()
    gaps = []
    for st, t, u in human_reviews(r):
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
print("PRs with more than 100 reviews (only the first 100 are counted):", sum(r["reviews_total"] > 100 for r in R))
print("PRs whose issue comments were not all fetched:", sum(len(au[pid]["issue_comments"]) < au[pid]["issue_total"] for pid in pop.pr_id))

tot = {}
for r, pid, g in zip(R, pop.pr_id, pop.group):
    j = au[pid]
    for kind, lst in (("review", [(x[2], ATYPE.get(x[2])) for x in r["reviews"] if (x[0] or "").upper() != "PENDING"]),
                      ("issue_comment", j["issue_comments"]), ("inline_comment", j["inline_comments"])):
        for u, t in lst:
            e = tot.setdefault((kind, u or "(deleted account)"), {"account_type": t, "Agent": 0, "Human": 0, "Agent_prs": set(), "Human_prs": set(), "is_pr_author": 0})
            e[g] += 1; e[g + "_prs"].add(pid)
            if u == r["author"]: e["is_pr_author"] += 1
L = pd.DataFrame([{"kind": k, "login": u, "account_type": e["account_type"], "treated_as_bot": BOT(None if u == "(deleted account)" else u),
                   "Agent_items": e["Agent"], "Human_items": e["Human"], "Agent_prs": len(e["Agent_prs"]), "Human_prs": len(e["Human_prs"]),
                   "items_by_pr_author": e["is_pr_author"]} for (k, u), e in tot.items()])
L["items"] = L.Agent_items + L.Human_items
L = L.sort_values(["kind", "items"], ascending=[True, False])
L.to_csv(f"{a.out}/rq4_top_logins.csv", index=False)
print(L.groupby("kind").head(15).to_string(index=False))

METRICS = [("Time_To_Merge_h", "Time_To_Merge (Hours)"), ("Description_Length", "Description_Length (Char)"),
           ("Commits", "Commits"), ("Changed_Files", "Changed_Files"), ("Additions", "Additions"),
           ("Deletions", "Deletions"), ("Code_Churn", "Code_Churn"), ("Review_Iterations", "Review_Iterations"),
           ("Total_Comments", "Total_Comments"), ("Reviewer_Responsiveness_h", "Reviewer_Responsiveness (Hours)")]

def cliffs_delta(a, b):
    """verbatim logic of compare_pr_metrics.py: (#(a<b) - #(a>b)) / (na*nb); called with a = Human, b = Agent, so delta > 0 means the Agent values are larger."""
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
def holm(ps):
    ps = [1.0 if p != p else p for p in ps]
    order = sorted(range(len(ps)), key=lambda i: ps[i]); m = len(ps); adj = [0.0] * m; run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * ps[i])); adj[i] = run
    return adj
for r, ph in zip(rows, holm([r["P-value"] for r in rows])): r["P-value (Holm)"] = ph
T = pd.DataFrame(rows)
T = T[[c for c in T.columns if c not in ("P-value (Holm)", "Cliffs_delta", "Magnitude")] + ["P-value (Holm)", "Cliffs_delta", "Magnitude"]]
T.to_csv(f"{a.out}/rq4_table.csv", index=False)
pop.drop(columns=["created", "merged"]).to_csv(f"{a.out}/rq4_pr_metrics.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
print(T.to_string(index=False))

def fp(p): return "<0.001" if p < 1e-3 else f"{p:.3f}"
h = ["<table border=1 cellpadding=4 style='border-collapse:collapse;font:13px sans-serif'>",
     "<tr><th rowspan=2>Metric</th><th colspan=6>Agent PRs</th><th colspan=6>Human PRs</th><th colspan=4>Statistical Analysis</th></tr><tr>"
     + "".join(f"<th>{q}</th>" for q in ["Min", "Q1", "Median", "Mean", "Q3", "Max"] * 2)
     + "<th>P-value</th><th>P-value (Holm)</th><th>Cliff's &delta;</th><th>Magnitude</th></tr>"]
for _, r in T.iterrows():
    h.append(f"<tr><td>{r.Metric}</td>" + "".join(f"<td align=right>{r[f'{n} {q}']:,}</td>" for n in ("Agent", "Human")
             for q in ["Min", "Q1", "Median", "Mean", "Q3", "Max"]) + f"<td>{fp(r['P-value'])}</td><td>{fp(r['P-value (Holm)'])}</td><td>{r.Cliffs_delta}</td><td>{r.Magnitude}</td></tr>")
h.append("</table>")
open(f"{a.out}/rq4_table.html", "w").write("\n".join(h))

# ---- extra analyses (from rq4_pr_metrics): merged without independent review, code-churn quartiles, per agent
pop["No_Independent_Review"] = ((pop.Review_Iterations == 0) & (pop.Total_Comments == 0)).astype(int)
def share(df): return round(100 * df.No_Independent_Review.mean(), 1) if len(df) else np.nan
nr = []
for n in ("Agent", "Human"):
    d = pop[pop.group == n]
    nr.append({"Group": n, "Merged_PRs": len(d), "Merged_without_independent_review": int(d.No_Independent_Review.sum()), "Share_percent": share(d)})
NR = pd.DataFrame(nr); NR.to_csv(f"{a.out}/rq4_no_independent_review.csv", index=False)
print("\nmerged without independent review (no review and no comment by a non-author, non-bot account)"); print(NR.to_string(index=False))

def cmp_metric(d, k):
    x = d.loc[d.group == "Agent", k].dropna().astype(float); y = d.loc[d.group == "Human", k].dropna().astype(float)
    if len(x) == 0 or len(y) == 0: return {"Agent_median": np.nan, "Human_median": np.nan, "Cliffs_delta": np.nan, "P-value": np.nan}
    p = mannwhitneyu(x, y, alternative="two-sided")[1]
    return {"Agent_median": round(x.median(), 2), "Human_median": round(y.median(), 2), "Cliffs_delta": round(cliffs_delta(y, x), 3), "P-value": p}
QM = [("Time_To_Merge_h", "Time_To_Merge"), ("Review_Iterations", "Review_Iterations"), ("Total_Comments", "Total_Comments"), ("Reviewer_Responsiveness_h", "Reviewer_Responsiveness")]
pop["Churn_quartile"] = pd.qcut(pop.Code_Churn, 4, labels=["Q1", "Q2", "Q3", "Q4"])
qr = []
for qn, d in pop.groupby("Churn_quartile", observed=True):
    r = {"Churn_quartile": qn, "Churn_min": int(d.Code_Churn.min()), "Churn_max": int(d.Code_Churn.max()),
         "Agent_n": int((d.group == "Agent").sum()), "Human_n": int((d.group == "Human").sum()),
         "Agent_no_independent_review_percent": share(d[d.group == "Agent"]), "Human_no_independent_review_percent": share(d[d.group == "Human"])}
    for k, lab in QM:
        for kk, v in cmp_metric(d, k).items(): r[f"{lab}_{kk}"] = v
    qr.append(r)
QR = pd.DataFrame(qr); QR.to_csv(f"{a.out}/rq4_by_churn_quartile.csv", index=False)
print("\ncomparison within code-churn quartiles (quartiles of Code_Churn over all analysed PRs)"); print(QR.to_string(index=False))

ar = []
for name, d in [(g_, pop[(pop.group == "Agent") & (pop.agent.fillna("") == g_)]) for g_ in sorted(pop.loc[pop.group == "Agent", "agent"].fillna("(unknown)").unique())] + [("Human", pop[pop.group == "Human"])]:
    if name == "(unknown)": d = pop[(pop.group == "Agent") & (pop.agent.fillna("") == "")]
    r = {"Group": name, "PRs": len(d), "No_independent_review_percent": share(d)}
    for k, lab in QM: r[f"{lab}_median"] = round(d[k].median(), 2) if d[k].notna().any() else np.nan
    ar.append(r)
AR = pd.DataFrame(ar); AR.to_csv(f"{a.out}/rq4_by_agent.csv", index=False)
print("\nper-agent medians"); print(AR.to_string(index=False))
print("done ->", a.out)
