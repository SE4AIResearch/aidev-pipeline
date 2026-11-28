import argparse, os, sqlite3
import pyarrow.parquet as pq

ap = argparse.ArgumentParser()
ap.add_argument("--db", default="pipeline/data/refminer_v3.db")
ap.add_argument("--v3", default=os.environ.get("AIDEV_V3", os.path.expanduser("~/aidev/v3")))
A = ap.parse_args()

ids = pq.ParquetFile(os.path.join(A.v3, "all_pull_request.parquet")).read(columns=["repo_id"]).to_pandas().repo_id.nunique()
con = sqlite3.connect(A.db)
human_only = con.execute("select count(distinct lower(repo)) from pull_requests where label='pure_human' and lower(repo) not in (select lower(repo) from pull_requests where label<>'pure_human')").fetchone()[0]

print("repositories by repo_id (authors' all_pull_request table):", ids)
print("repositories only in the human table (by name):", human_only)
print("total repositories:", ids + human_only)
