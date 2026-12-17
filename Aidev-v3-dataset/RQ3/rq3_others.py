#!/usr/bin/env python3
"""RQ3 Analysis A, the rest of the list: every refactoring operation that falls under "Others" in rq3_A_top10.csv,
per language (and group), with its count. Same population as the RQ3 script; the sum per language/group is checked
against the Others count in rq3_A_top10.csv.

  v5:  python3 rq3_others.py --version v5 --db data/refminer_v5.db --rq3 RQ3
  v3:  python3 rq3_others.py --version v3 --db data/refminer_v3.db --rq3 RQ3 --human-ids RQ3/human_1141_ids.csv
Writes <rq3>/rq3_A_others.csv: language, group, rank, operation, count
"""
import argparse, os, sqlite3, sys
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--version", choices=["v3", "v5"], required=True)
ap.add_argument("--db", required=True)
ap.add_argument("--rq3", required=True, help="RQ3 folder with rq3_A_top10.csv")
ap.add_argument("--human-ids", default="")
A = ap.parse_args()
LANGS = ["Java", "Kotlin", "Python", "TypeScript", "JavaScript", "C", "C++"]
GROUP = {"pure_agent": "Agent", "pure_human": "Human"}
labels = "('pure_agent')" if A.version == "v5" else "('pure_agent','pure_human')"

con = sqlite3.connect(f"file:{A.db}?mode=ro", uri=True)
pr = pd.read_sql_query(f"""SELECT pr_id,label,repo,pr_number,language FROM pull_requests
    WHERE selected=1 AND analysed=1 AND status IN ('ok','partial') AND label IN {labels} AND n_ref > 0 ORDER BY pr_id""", con)
if A.human_ids:
    pr = pr[(pr.label == "pure_agent") | pr.pr_id.isin(pd.read_csv(A.human_ids).pr_id)]
pr["_key"] = pr["repo"].str.lower() + "#" + pr["pr_number"].astype(str)
pr = pr.sort_values("pr_id").drop_duplicates("_key", keep="first")
pr = pr[pr.language.isin(LANGS)].copy()
pr["group"] = pr.label.map(GROUP)
ref = pd.read_sql_query("SELECT pr_id,type FROM refactorings", con)
con.close()
ref = ref[ref.pr_id.isin(pr.pr_id)].merge(pr[["pr_id", "language", "group"]], on="pr_id")

top = pd.read_csv(os.path.join(A.rq3, "rq3_A_top10.csv"), dtype=str)
rows, bad = [], 0
for (lang, grp), t in top.groupby(["language", "group"], sort=False):
    named = set(t[t["rank"] != "Others"].operation)
    others_pub = int(t[t["rank"] == "Others"]["count"].iloc[0])
    c = ref[(ref.language == lang) & (ref.group == grp)].type.value_counts()
    rest = c[~c.index.isin(named)]
    rest = rest.sort_values(ascending=False, kind="stable")
    ok = int(rest.sum()) == others_pub
    bad += not ok
    print(f"{lang:10s} {grp:5s}: {len(rest):3d} types, sum {int(rest.sum()):>9,} vs published Others {others_pub:>9,} {'OK' if ok else 'MISMATCH'}")
    for i, (op, n) in enumerate(rest.items(), 11):
        rows.append([lang, grp, i, op, int(n)])
out = os.path.join(A.rq3, "rq3_A_others.csv")
pd.DataFrame(rows, columns=["language", "group", "rank", "operation", "count"]).to_csv(out, index=False)
print("written", out, len(rows), "rows")
sys.exit(1 if bad else 0)
