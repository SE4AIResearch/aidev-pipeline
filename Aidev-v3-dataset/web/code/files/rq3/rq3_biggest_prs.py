import argparse, sqlite3
import pandas as pd
ap = argparse.ArgumentParser()
ap.add_argument("--db", default="pipeline/data/refminer_v3.db")
ap.add_argument("--counts", default="rq3_pr_counts.csv")
ap.add_argument("--out", default="rq3_biggest_prs.csv")
ap.add_argument("--top", type=int, default=25)
A = ap.parse_args()
pc = pd.read_csv(A.counts)
urls = pd.read_sql("select pr_id, pr_url from pull_requests", sqlite3.connect(A.db))
pc = pc.merge(urls, on="pr_id", how="left").rename(columns={"pr_url": "url"})
cols = ["group", "repo", "language", "R", "D", "commits", "size", "url"]
by_size = pc.dropna(subset=["size"]).sort_values(["size", "R"], ascending=False).head(A.top).assign(list="top_by_size")
by_ref = pc.sort_values(["R", "size"], ascending=False).head(A.top).assign(list="top_by_refactorings")
out = pd.concat([by_size, by_ref])[cols + ["list"]]
out.to_csv(A.out, index=False)
print(len(out), "rows;", out.groupby(["list", "group"]).size().to_dict(), "| missing url:", int(out.url.isna().sum()))
