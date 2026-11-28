import argparse, csv, os, sqlite3
from collections import Counter
ap = argparse.ArgumentParser()
ap.add_argument("--db", default="pipeline/data/refminer_v3.db")
ap.add_argument("--out", default=".")
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
CLEAN = "human-associated opener, complete commit evidence, no detectable AI-production evidence"
W = "selected=1 AND analysed=1 AND status IN ('ok','partial') AND label='pure_human' AND n_ref>0"
con = sqlite3.connect(A.db)
rows = con.execute(f"SELECT pr_id, repo, pr_number, pr_url, merge_status, reason, ai_evidence, human_cotrailer FROM pull_requests WHERE {W} ORDER BY pr_id").fetchall()
def category(reason, ev):
    reason, ev = reason or "", ev or ""
    if reason == CLEAN: return "pass"
    if "agent_primary_author" in reason or "opener_agent" in reason: return "agent_primary_author"
    if ev: return "ai_evidence"
    if "unresolved_primary_author" in reason: return "unresolved_primary_author"
    if "opener_automation" in reason: return "opener_automation"
    return "other"
keep, drop = [], []
for r in rows:
    c = category(r[5], r[6])
    (keep if c == "pass" else drop).append((r, c))
with open(os.path.join(A.out, "human_1141_ids.csv"), "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["pr_id"]); w.writerows([[r[0]] for r, _ in keep])
with open(os.path.join(A.out, "excluded_326.csv"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["pr_id", "repo", "pr_number", "pr_url", "merge_status", "exclusion_category", "reason", "ai_evidence", "human_cotrailer"])
    for r, c in drop: w.writerow([r[0], r[1], r[2], r[3], r[4], c, r[5], r[6], r[7]])
print("passing:", len(keep), "| excluded:", len(drop), dict(Counter(c for _, c in drop)))
