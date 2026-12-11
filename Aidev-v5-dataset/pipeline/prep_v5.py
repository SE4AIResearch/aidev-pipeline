import argparse, glob, os, sqlite3, sys
import numpy as np, pandas as pd
ap = argparse.ArgumentParser()
ap.add_argument("--mode", choices=["pilot", "full"], required=True)
ap.add_argument("--project", required=True); ap.add_argument("--work", required=True)
ap.add_argument("--repos", type=int, default=1000)
ap.add_argument("--raw", default=os.environ.get("AIDEV_V5_RAW"), help="folder with the AIDev v5 parquet files (all_pull_request.parquet, all_repository.parquet); default <project>/data/aidev_v5")
ap.add_argument("--labels", default=os.environ.get("AIDEV_V5_LABELS"), help="folder with the classification output g*_classified.csv; default <project>/data/classify_out")
a = ap.parse_args()
LANGS = ["Java", "Kotlin", "Python", "TypeScript", "JavaScript", "C", "C++"]
REQUIRED = ["pr_id","github_url","category","subtype","reason","evidence_source","completeness","snapshot_consistent","schema_version","head_oid","base_oid","collected_at",
            "opener_agent","rm_measurement","n_contributed","n_merge_commits","n_rm_eligible","merge_status","classification_version"]
OPTIONAL = ["reason","ai_evidence","merge_source","n_commits"]
proj = os.path.abspath(a.project)
H = os.path.join(a.raw or os.path.join(proj, "data", "aidev_v5"), ""); C = os.path.join(a.labels or os.path.join(proj, "data", "classify_out"), "")
os.environ["V3_DATA"] = os.path.join(proj, "pipeline", "data")
sys.path.insert(0, os.path.join(proj, "pipeline"))
import common
assert str(common.DATA).startswith(proj), "pipeline DATA would point outside the v5 folder: %s" % common.DATA
os.makedirs(a.work, exist_ok=True); dbp = os.path.join(proj, "pipeline", "data", "refminer_v5.db")
if os.path.exists(dbp): sys.exit("refusing to overwrite " + dbp)
files = sorted(glob.glob(C + "g*_classified.csv"))
head = pd.read_csv(files[0], nrows=0).columns
miss = [c for c in REQUIRED if c not in head and c != "merge_status"]
if miss: sys.exit("classify output lacks: " + ", ".join(miss))
need = [c for c in REQUIRED + OPTIONAL if c in head and c != "merge_status"]
parts = []
for f in files:
    for ch in pd.read_csv(f, usecols=need, chunksize=500000, dtype=str): parts.append(ch[ch.category == "agent"])
lab = pd.concat(parts, ignore_index=True); del parts
lab["pr_id"] = lab.pr_id.astype("int64"); print("agent rows:", len(lab), flush=True)
pr = pd.read_parquet(H + "all_pull_request.parquet", columns=["id","number","agent","state","created_at","merged_at","repo_id"])
pr = pr[pr["id"].isin(set(lab.pr_id))].rename(columns={"id": "pr_id"})
rp = pd.read_parquet(H + "all_repository.parquet", columns=["id","full_name","language"]).rename(columns={"id": "repo_id"})
df = lab.merge(pr, on="pr_id", how="left", validate="one_to_one")
if df.number.isna().any(): sys.exit("PRs missing in all_pull_request: %d" % int(df.number.isna().sum()))
df = df.merge(rp, on="repo_id", how="left", validate="many_to_one")
df["merge_status"] = np.where(df.merged_at.notna(), "merged", "unmerged"); df["merge_source"] = "aidev"
ev = (df.evidence_source == "github_graphql") & (df.completeness == "complete") & (df.snapshot_consistent == "1") & (df.schema_version == "2")
cand = ev & (df.rm_measurement == "eligible") & (df.subtype == "agent_primary_authored") & df.language.isin(LANGS)
print("selectable PRs:", int(cand.sum()), "(expected 908,542)", flush=True)
if a.mode == "pilot":
    rng = np.random.default_rng(42); repos = df.loc[cand, "repo_id"].unique()
    pick = rng.choice(repos, size=min(a.repos, len(repos)), replace=False)
    df = df[cand & df.repo_id.isin(pick)].copy()
    print("PILOT: repos", len(pick), "| PRs", len(df)); print(df.language.value_counts().to_string())
v = df.classification_version.dropna().unique()
if len(v) != 1: sys.exit("classification_version values: %s" % list(v))
open(os.path.join(a.work, "expect_version.txt"), "w").write(str(v[0])); print("classification_version:", v[0])
cols = list(dict.fromkeys(need + ["merge_status", "merge_source"]))
df[cols].to_csv(os.path.join(a.work, "labels.csv.gz"), index=False, compression="gzip")
ids = set(df.pr_id); rparts = []
for f in sorted(glob.glob(C + "g*_rm_commits.csv.gz")):
    for ch in pd.read_csv(f, chunksize=1000000, dtype=str):
        if "pr_id" not in ch.columns: sys.exit("rm_commits columns: %s" % list(ch.columns))
        rparts.append(ch[ch.pr_id.astype("int64").isin(ids)])
rm = pd.concat(rparts); rm.to_csv(os.path.join(a.work, "rm_commits.csv.gz"), index=False, compression="gzip")
print("rm_commits rows:", len(rm), "| PRs:", rm.pr_id.nunique(), "| columns:", list(rm.columns), flush=True)
m = df.github_url.str.extract(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)")
if m.isna().any().any(): sys.exit("bad github_url")
base = pd.DataFrame({"pr_id": df.pr_id.values, "version": "v5", "label": "unclassified", "author_type": "other", "agent": df.agent.values,
    "repo": (m[0] + "/" + m[1]).values, "pr_number": m[2].astype("int64").values, "pr_url": df.github_url.values, "language": df.language.values,
    "state": df.state.values, "created_at": df.created_at.astype(str).values, "merged_at": df.merged_at.astype(str).where(df.merged_at.notna(), None).values,
    "merge_status": df.merge_status.values, "merge_source": "aidev", "selected": 0, "status": "not analysed"})
os.makedirs(os.path.dirname(dbp), exist_ok=True)
con = sqlite3.connect(dbp); con.executescript(common.SCHEMA)
have = {r[1] for r in con.execute("PRAGMA table_info(pull_requests)")}
for c, t in common.NEW_COLUMNS.items():
    if c not in have: con.execute("ALTER TABLE pull_requests ADD COLUMN %s %s" % (c, t))
con.executescript(common.SCHEMA2)
base.to_sql("pull_requests", con, if_exists="append", index=False, chunksize=100000); con.commit()
print("base DB rows:", con.execute("select count(*) from pull_requests").fetchone()[0], dbp)
