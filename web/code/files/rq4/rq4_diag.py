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
pop["merged_at"] = [m if m else recs[p].get("merged_at") for m, p in zip(pop.merged_at, pop.pr_id)]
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
BOT_LOGINS = {"copilot", "copilot-pull-request-reviewer", "coderabbitai", "claassistant", "wolfssl-bot"}
def BOT(u): return not u or u.endswith("[bot]") or u.lower() in BOT_LOGINS or ATYPE.get(u) == "Bot"
def human_reviews(r):
    return [x for x in r["reviews"] if (x[0] or "").upper() != "PENDING" and x[2] != r["author"] and not BOT(x[2])]
def human_comments(r, j):
    return [u for u, t in j["issue_comments"] + j["inline_comments"] if u != r["author"] and not BOT(u)]
pop["Review_Iterations"] = [len(human_reviews(r)) for r in R]

def pct(m, g): 
    s = pop[pop.group == g]
    return round(100 * m[s.index].mean(), 1)
V = {}
def rev_ok(x): return (x[0] or "").upper() != "PENDING"
V["A ours: non-author, non-bot, submitted"] = [len(human_reviews(r)) == 0 for r in R]
V["B non-author, submitted, bots count"] = [not any(rev_ok(x) and x[2] != r["author"] for x in r["reviews"]) for r in R]
V["C non-author, any state incl PENDING, bots count"] = [not any(x[2] != r["author"] for x in r["reviews"]) for r in R]
V["D any review at all (even by author)"] = [len(r["reviews"]) == 0 for r in R]
V["E non-author non-bot review OR non-bot comment"] = [len(human_reviews(r)) == 0 and len(human_comments(r, au[p])) == 0 for r, p in zip(R, pop.pr_id)]
V["F non-author review (bots count) OR any non-author comment"] = [not any(rev_ok(x) and x[2] != r["author"] for x in r["reviews"]) and not any(u != r["author"] for u, t in au[p]["issue_comments"] + au[p]["inline_comments"]) for r, p in zip(R, pop.pr_id)]
V["G non-bot review, submitted, ignoring author check"] = [not any(rev_ok(x) and not BOT(x[2]) for x in r["reviews"]) for r in R]
V["H approved/changes-requested by non-author non-bot"] = [not any((x[0] or "").upper() in ("APPROVED", "CHANGES_REQUESTED") and x[2] != r["author"] and not BOT(x[2]) for x in r["reviews"]) for r in R]
V["I approved by non-author (bots count)"] = [not any((x[0] or "").upper() == "APPROVED" and x[2] != r["author"] for x in r["reviews"]) for r in R]
V["J approved by non-author non-bot"] = [not any((x[0] or "").upper() == "APPROVED" and x[2] != r["author"] and not BOT(x[2]) for x in r["reviews"]) for r in R]
print("\ntarget: Agent 59.4  Human 29.1")
for k, v in V.items():
    m = pd.Series(v, index=pop.index).astype(int)
    print(f"{k:60s} Agent {pct(m,'Agent'):5.1f}  Human {pct(m,'Human'):5.1f}")
