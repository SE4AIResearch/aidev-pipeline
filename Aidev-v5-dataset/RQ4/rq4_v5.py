#!/usr/bin/env python3
"""RQ4 for AIDev v5 (Agent PRs only): review effort of merged Agent refactoring PRs.
Same rules as the v3 RQ4 script (rq4_run_all.py), with only the outputs that do not compare Agent with Human.
Population: selected=1, analysed=1, status in (ok,partial), pure_agent, merge_status = merged, n_ref > 0.
Data: GitHub GraphQL, fetched by rq4_fetch_v5.py (PR details), rq4_fetch2_v5.py (review requests), rq4_fetch3_v5.py (comment/review authors).
Metrics (per PR, same definitions as v3):
  Time_To_Merge_h        merged_at - created_at (hours), both from GitHub (createdAt, mergedAt as fetched). PRs that GitHub reports as not merged are left out
                         (their GitHub record no longer matches the AIDev PR: rq4_github_not_merged.csv). PRs whose GitHub createdAt is after mergedAt
                         get no Time_To_Merge (rq4_negative_merge_time.csv); their other metrics are kept
  Description_Length     len(PR body) chars
  Commits, Changed_Files, Additions, Deletions   GitHub PR-level values; Code_Churn = Additions + Deletions
  Review_Iterations      submitted reviews (state != PENDING) by accounts other than the PR author that are not bots
  Total_Comments         issue comments + inline review comments by accounts other than the PR author that are not bots
  Reviewer_Responsiveness_h  avg over those reviews of (review time - latest earlier review request for that reviewer, else PR creation)
Outputs (in --out): rq4_table.csv/.html (Min, Q1, Median, Mean, Q3, Max, n per metric), rq4_pr_metrics.csv, rq4_top_logins.csv,
  rq4_no_independent_review.csv, rq4_by_churn_quartile.csv, rq4_by_agent.csv (agents with fewer than 100 PRs flagged),
  rq4_single_review_accounts.csv (non-bot accounts that left exactly one review on each of 100+ PRs: possible automated approvals).
Left out (they compare Agent with Human, and v5 has no Human group): Mann-Whitney p-values, Holm, Cliff's delta, magnitude.
Run from the Aidev-v5-dataset folder:  python3 RQ4/rq4_v5.py --out RQ4
"""
import argparse, glob, json, os, sqlite3, sys
import numpy as np, pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--db", default="data/refminer_v5.db")
ap.add_argument("--fetched", default="RQ4/rq4_fetch", help="dir with rq4_*of*.jsonl from rq4_fetch_v5.py")
ap.add_argument("--events", default="RQ4/rq4_events", help="dir with rq4ev_*of*.jsonl from rq4_fetch2_v5.py")
ap.add_argument("--authors", default="RQ4/rq4_fetch3", help="dir with rq4c_*of*.jsonl from rq4_fetch3_v5.py")
ap.add_argument("--out", default="RQ4")
ap.add_argument("--extra-bots", default="", help="comma-separated logins to treat as bots in addition to BOT_LOGINS")
ap.add_argument("--single-review-min", type=int, default=100, help="list non-bot accounts with exactly one review on each of at least this many PRs")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)

def load(pattern):
    d = {}
    for f in glob.glob(pattern):
        for l in open(f):
            try: j = json.loads(l)
            except Exception: continue
            if j.get("status") == "ok": d[j["pr_id"]] = j
    return d

# ---- population (same as v3, Agent only)
con = sqlite3.connect(a.db)
_pc = {r[1] for r in con.execute("pragma table_info(pull_requests)")}
AGENT = "coalesce(nullif(agent_resolved,''), agent)" if "agent_resolved" in _pc else "agent"
pop = pd.read_sql(f"""select pr_id,label,repo,pr_number,created_at,merged_at,{AGENT} as agent from pull_requests
 where selected=1 and analysed=1 and status in('ok','partial') and label='pure_agent' and n_ref>0 and merge_status='merged'""", con)
pop["group"] = "Agent"
print("population (merged Agent PRs with at least one refactoring):", len(pop))
recs = load(f"{a.fetched}/rq4_*of*.jsonl")
print("fetched ok:", int(pop.pr_id.isin(recs).sum()), "of", len(pop))
au = load(f"{a.authors}/rq4c_*of*.jsonl")
print("author data fetched for", int(pop.pr_id.isin(au).sum()), "of", int(pop.pr_id.isin(recs).sum()), "fetched PRs")
miss = pop[pop.pr_id.isin(recs) & ~pop.pr_id.isin(au)]
if len(miss): print(f"{len(miss)} fetched PRs have no author data and are left out")
pop = pop[pop.pr_id.isin(recs) & pop.pr_id.isin(au)].copy()
print("analysed (fetched):", len(pop))
if not len(pop): sys.exit("no fetched PRs yet - run the three fetches first")
# GitHub dates (createdAt, mergedAt). A PR that GitHub reports as not merged is left out: its GitHub record no longer matches the AIDev PR
# (for example the repository was recreated and the PR number reused), so its review data would belong to another PR.
nm = pop[[not recs[p].get("merged_at") for p in pop.pr_id]].copy()
nm["github_created_at"] = [recs[p].get("created_at") for p in nm.pr_id]
nm[["pr_id", "repo", "pr_number", "created_at", "merged_at", "github_created_at"]].rename(columns={"created_at": "aidev_created_at", "merged_at": "aidev_merged_at"}).to_csv(f"{a.out}/rq4_github_not_merged.csv", index=False)
print("left out: GitHub reports the PR as not merged (record does not match the AIDev PR):", len(nm))
pop = pop[~pop.pr_id.isin(nm.pr_id)].copy()
pop["created_at"] = [recs[p]["created_at"] for p in pop.pr_id]
pop["merged_at"] = [recs[p]["merged_at"] for p in pop.pr_id]
pop["created"] = pd.to_datetime(pop.created_at, utc=True, errors="coerce")
pop["merged"] = pd.to_datetime(pop.merged_at, utc=True, errors="coerce")
pop["Time_To_Merge_h"] = (pop.merged - pop.created).dt.total_seconds() / 3600
ng = pop[pop.Time_To_Merge_h < 0]
ng[["pr_id", "repo", "pr_number", "created_at", "merged_at", "Time_To_Merge_h"]].to_csv(f"{a.out}/rq4_negative_merge_time.csv", index=False)
print("GitHub createdAt after mergedAt (no Time_To_Merge, other metrics kept):", len(ng))
pop.loc[pop.Time_To_Merge_h < 0, "Time_To_Merge_h"] = np.nan
R = pop.pr_id.map(recs)
pop["Description_Length"] = [r["body_len"] for r in R]
pop["Commits"] = [r["commits"] for r in R]
pop["Changed_Files"] = [r["changed_files"] for r in R]
pop["Additions"] = [r["additions"] for r in R]
pop["Deletions"] = [r["deletions"] for r in R]
pop["Code_Churn"] = pop.Additions + pop.Deletions

# ---- reviews and comments by non-author, non-bot accounts (same rules as v3)
ATYPE = {}
for j in au.values():
    for k in ("issue_comments", "inline_comments", "reviews"):
        for u, t in j[k]:
            if u and t: ATYPE[u] = t
BOT_LOGINS = {"copilot", "copilot-pull-request-reviewer", "coderabbitai", "claassistant", "wolfssl-bot", "lightdash-bot", "botberry", "owidbot",
              "codecov-commenter"}   # codecov-commenter: GitHub type "User", but it is the Codecov bot
BOT_LOGINS |= {x.strip().lower() for x in a.extra_bots.split(",") if x.strip()}
def BOT(u): return not u or u.endswith("[bot]") or u.lower() in BOT_LOGINS or ATYPE.get(u) == "Bot"
def human_reviews(r):
    return [x for x in r["reviews"] if (x[0] or "").upper() != "PENDING" and x[2] != r["author"] and not BOT(x[2])]
def human_comments(r, j):
    return [u for u, t in j["issue_comments"] + j["inline_comments"] if u != r["author"] and not BOT(u)]
pop["Review_Iterations"] = [len(human_reviews(r)) for r in R]
pop["Total_Comments"] = [len(human_comments(r, au[pid])) for r, pid in zip(R, pop.pr_id)]
ev = {k: v["requests"] for k, v in load(f"{a.events}/rq4ev_*of*.jsonl").items()}
n_ev = int(pop.pr_id.isin(ev).sum())
print("review-request events available for", n_ev, "of", len(pop), "analysed PRs")
if n_ev < 0.95 * len(pop): print("WARNING: run rq4_fetch2_v5.py to completion first; reviewer responsiveness is incomplete")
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

# ---- top logins
tot = {}
for r, pid in zip(R, pop.pr_id):
    j = au[pid]
    for kind, lst in (("review", [(x[2], ATYPE.get(x[2])) for x in r["reviews"] if (x[0] or "").upper() != "PENDING"]),
                      ("issue_comment", j["issue_comments"]), ("inline_comment", j["inline_comments"])):
        for u, t in lst:
            e = tot.setdefault((kind, u or "(deleted account)"), {"account_type": t, "items": 0, "prs": set(), "is_pr_author": 0})
            e["items"] += 1; e["prs"].add(pid)
            if u == r["author"]: e["is_pr_author"] += 1
L = pd.DataFrame([{"kind": k, "login": u, "account_type": e["account_type"], "treated_as_bot": BOT(None if u == "(deleted account)" else u),
                   "Agent_items": e["items"], "Agent_prs": len(e["prs"]), "items_by_pr_author": e["is_pr_author"]} for (k, u), e in tot.items()])
if len(L): L = L.sort_values(["kind", "Agent_items"], ascending=[True, False])
L.to_csv(f"{a.out}/rq4_top_logins.csv", index=False)
if len(L): print(L.groupby("kind").head(15).to_string(index=False))

# ---- accounts that left exactly one review on each of many PRs (possible automated approvals, e.g. henrylkirk)
rv = {}
for r in R:
    c = {}
    for x in r["reviews"]:
        if (x[0] or "").upper() != "PENDING" and x[2] and x[2] != r["author"]: c[x[2]] = c.get(x[2], 0) + 1
    for u, n in c.items():
        e = rv.setdefault(u, [0, 0]); e[0] += 1; e[1] += (n == 1)
SR = pd.DataFrame([{"login": u, "account_type": ATYPE.get(u), "treated_as_bot": BOT(u), "PRs_reviewed": e[0], "PRs_with_exactly_one_review": e[1]}
                   for u, e in rv.items() if e[0] >= a.single_review_min and e[1] == e[0] and not BOT(u)],
                  columns=["login", "account_type", "treated_as_bot", "PRs_reviewed", "PRs_with_exactly_one_review"]).sort_values("PRs_reviewed", ascending=False)
SR.to_csv(f"{a.out}/rq4_single_review_accounts.csv", index=False)
print(f"\nnon-bot accounts with exactly one review on each of {a.single_review_min}+ PRs (check whether automated):"); print(SR.to_string(index=False) if len(SR) else "none")

# ---- table: descriptive statistics per metric (Agent)
METRICS = [("Time_To_Merge_h", "Time_To_Merge (Hours)"), ("Description_Length", "Description_Length (Char)"),
           ("Commits", "Commits"), ("Changed_Files", "Changed_Files"), ("Additions", "Additions"),
           ("Deletions", "Deletions"), ("Code_Churn", "Code_Churn"), ("Review_Iterations", "Review_Iterations"),
           ("Total_Comments", "Total_Comments"), ("Reviewer_Responsiveness_h", "Reviewer_Responsiveness (Hours)")]
Q = ["Min", "Q1", "Median", "Mean", "Q3", "Max"]
rows = []
for k, lab in METRICS:
    s = pop[k].dropna().astype(float); r = {"Metric": lab}
    for q, v in zip(Q, [s.min(), s.quantile(.25), s.median(), s.mean(), s.quantile(.75), s.max()]): r[f"Agent {q}"] = round(v, 2)
    r["Agent n"] = len(s); rows.append(r)
T = pd.DataFrame(rows); T.to_csv(f"{a.out}/rq4_table.csv", index=False)
pop.drop(columns=["created", "merged"]).to_csv(f"{a.out}/rq4_pr_metrics.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
print(T.to_string(index=False))
h = ["<table border=1 cellpadding=4 style='border-collapse:collapse;font:13px sans-serif'>",
     f"<tr><th rowspan=2>Metric</th><th colspan=7>Agent PRs (merged, n = {len(pop):,})</th></tr><tr>" + "".join(f"<th>{q}</th>" for q in Q + ["n"]) + "</tr>"]
for _, r in T.iterrows():
    h.append(f"<tr><td>{r.Metric}</td>" + "".join(f"<td align=right>{r[f'Agent {q}']:,}</td>" for q in Q) + f"<td align=right>{int(r['Agent n']):,}</td></tr>")
h.append("</table>")
open(f"{a.out}/rq4_table.html", "w").write("\n".join(h))

# ---- merged without independent review, code-churn quartiles, per agent
pop["No_Independent_Review"] = ((pop.Review_Iterations == 0) & (pop.Total_Comments == 0)).astype(int)
def share(df): return round(100 * df.No_Independent_Review.mean(), 1) if len(df) else np.nan
NR = pd.DataFrame([{"Group": "Agent", "Merged_PRs": len(pop), "Merged_without_independent_review": int(pop.No_Independent_Review.sum()), "Share_percent": share(pop)}])
NR.to_csv(f"{a.out}/rq4_no_independent_review.csv", index=False)
print("\nmerged without independent review (no review and no comment by a non-author, non-bot account)"); print(NR.to_string(index=False))
QM = [("Time_To_Merge_h", "Time_To_Merge"), ("Review_Iterations", "Review_Iterations"), ("Total_Comments", "Total_Comments"), ("Reviewer_Responsiveness_h", "Reviewer_Responsiveness")]
pop["Churn_quartile"] = pd.qcut(pop.Code_Churn, 4, labels=["Q1", "Q2", "Q3", "Q4"], duplicates="drop") if pop.Code_Churn.nunique() > 3 else "Q1"
qr = []
for qn, d in pop.groupby("Churn_quartile", observed=True):
    r = {"Churn_quartile": qn, "Churn_min": int(d.Code_Churn.min()), "Churn_max": int(d.Code_Churn.max()), "Agent_n": len(d),
         "Agent_no_independent_review_percent": share(d)}
    for k, lab in QM: r[f"{lab}_Agent_median"] = round(d[k].median(), 2) if d[k].notna().any() else np.nan
    qr.append(r)
QR = pd.DataFrame(qr); QR.to_csv(f"{a.out}/rq4_by_churn_quartile.csv", index=False)
print("\nwithin code-churn quartiles"); print(QR.to_string(index=False))
ar = []
for name in sorted(pop.agent.fillna("(unknown)").unique()):
    d = pop[pop.agent.fillna("(unknown)") == name]
    r = {"Group": name, "PRs": len(d), "small_sample": "yes" if len(d) < 100 else "no", "No_independent_review_percent": share(d)}
    for k, lab in QM: r[f"{lab}_median"] = round(d[k].median(), 2) if d[k].notna().any() else np.nan
    ar.append(r)
AR = pd.DataFrame(ar); AR.to_csv(f"{a.out}/rq4_by_agent.csv", index=False)
print("\nper-agent medians"); print(AR.to_string(index=False))
print("done ->", a.out)
