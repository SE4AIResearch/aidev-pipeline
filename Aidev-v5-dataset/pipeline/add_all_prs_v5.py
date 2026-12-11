"""Adds every other AIDev v5 PR (Hybrid and Unclassified, about 6.2 million) to a copy of the v5 database, so the website's
Browse tab can search all 7,685,281 AIDev v5 PRs. The Agent PRs already in the database (with their RefactoringMiner
results) are not touched: rows are only inserted for PR ids that are not there yet. The added PRs are listed and searchable,
with label hybrid / unclassified, selected = 0, status 'not analysed' and no refactorings, like the Human and Unclassified
PRs of the v3 database. RQ1-RQ4 and the tables only use the analysed Agent PRs, so no study result changes.

Run from the Aidev-v5-dataset folder (about 30 GB of memory), on a COPY of the database:
  cp data/refminer_v5.db refminer_v5_all.db
  AIDEV_V5_RAW=<AIDev v5 folder> AIDEV_V5_LABELS=<classification output> python3 pipeline/add_all_prs_v5.py refminer_v5_all.db
  (defaults: data/aidev_v5 and data/classify_out, the same as pipeline/prep_v5.py)
Run it again after every rebuild of the v5 database (4_build_db.py writes only the Agent PRs).
"""
import glob, os, re, sqlite3, sys, time
import pandas as pd
import pyarrow.parquet as pq

db = sys.argv[1]
t0 = time.time()
H = os.path.join(os.environ.get("AIDEV_V5_RAW", "data/aidev_v5"), "")            # the same folders as pipeline/prep_v5.py
ns = {"H": H, "C": os.path.join(os.environ.get("AIDEV_V5_LABELS", "data/classify_out"), "")}

con = sqlite3.connect(db)
cols = [r[1] for r in con.execute("PRAGMA table_info(pull_requests)")]
have = set(r[0] for r in con.execute("SELECT pr_id FROM pull_requests"))
n_before = len(have)
refs_before = con.execute("SELECT COUNT(*) FROM refactorings").fetchone()[0]
print(f"database: {n_before:,} PRs, {refs_before:,} refactorings", flush=True)

lab = pd.concat(ch for f in sorted(glob.glob(ns["C"] + "g*_classified.csv"))
                for ch in pd.read_csv(f, usecols=["pr_id", "category", "subtype", "reason"], dtype=str, chunksize=1000000)).drop_duplicates("pr_id")
lab["pr_id"] = lab["pr_id"].astype("int64")
repo = pq.read_table(H + "all_repository.parquet", columns=["id", "full_name", "language"]).to_pandas().rename(columns={"id": "repo_id"})
pr = pq.read_table(H + "all_pull_request.parquet", columns=["id", "number", "title", "agent", "state", "created_at", "merged_at", "repo_id"]).to_pandas()
pr = pr.rename(columns={"id": "pr_id"})
pr = pr[~pr["pr_id"].isin(have)]
print(f"AIDev v5 PRs not yet in the database: {len(pr):,}", flush=True)
pr = pr.merge(repo, on="repo_id", how="left").merge(lab, on="pr_id", how="left")
pr["category"] = pr["category"].fillna("unclassified")
label = pr["category"].map({"agent": "pure_agent", "human": "pure_human", "hybrid": "hybrid"}).fillna("unclassified")
merged = pr["merged_at"].notna()
full = pr["full_name"].fillna("")
row = pd.DataFrame({
    "pr_id": pr["pr_id"].astype("int64"), "version": "v5", "label": label,
    "author_type": label.map({"pure_agent": "agent", "pure_human": "human"}).fillna("other"),
    "agent": pr["agent"], "repo": full, "pr_number": pr["number"].astype("int64"),
    "pr_url": "https://github.com/" + full + "/pull/" + pr["number"].astype("int64").astype(str),
    "language": pr["language"], "title": pr["title"], "state": pr["state"],
    "created_at": pr["created_at"].astype(str), "merged_at": pr["merged_at"].astype(str).where(merged, None),
    "merge_status": merged.map({True: "merged", False: "unmerged"}), "merge_source": "aidev",
    "selected": 0, "status": "not analysed", "n_commits": 0, "n_ref": 0,
    "subtype": pr["subtype"], "reason": pr["reason"], "analysed": 0,
})
row = row[[c for c in row.columns if c in cols]]            # only the columns this database has
print("label of the added PRs:", row["label"].value_counts().to_dict(), flush=True)

sql = "INSERT OR IGNORE INTO pull_requests (%s) VALUES (%s)" % (",".join(row.columns), ",".join("?" * len(row.columns)))
con.execute("PRAGMA journal_mode=OFF"); con.execute("PRAGMA synchronous=OFF")
step = 200000
for i in range(0, len(row), step):
    part = row.iloc[i:i + step].astype(object).where(row.iloc[i:i + step].notna(), None)
    con.executemany(sql, part.itertuples(index=False, name=None))
    con.commit()
    print(f"  inserted {min(i + step, len(row)):,} / {len(row):,}", flush=True)

n_after = con.execute("SELECT COUNT(*) FROM pull_requests").fetchone()[0]
refs_after = con.execute("SELECT COUNT(*) FROM refactorings").fetchone()[0]
agent = con.execute("SELECT COUNT(*), SUM(selected), SUM(n_ref) FROM pull_requests WHERE label='pure_agent'").fetchone()
print(f"database now: {n_after:,} PRs ({n_after - n_before:,} added), refactorings {refs_after:,} (before {refs_before:,})")
print(f"Agent PRs: {agent[0]:,}, selected {agent[1]:,}, refactorings counted {agent[2]:,}")
print(dict(con.execute("SELECT label, COUNT(*) FROM pull_requests GROUP BY label").fetchall()))
con.execute("ANALYZE"); con.commit(); con.close()
print(f"done in {time.time() - t0:.0f} s")
