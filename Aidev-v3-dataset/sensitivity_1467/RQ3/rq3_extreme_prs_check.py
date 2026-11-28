import argparse, os, re
import numpy as np, pandas as pd, sqlite3

ap = argparse.ArgumentParser()
ap.add_argument("--db", default="pipeline/data/refminer_v3.db")
ap.add_argument("--counts", default="rq3_pr_counts.csv")
ap.add_argument("--out", default=".")
ap.add_argument("--top", type=int, default=10)
ap.add_argument("--top-per-language", type=int, default=3)
A = ap.parse_args()
P = lambda n: os.path.join(A.out, n)
os.makedirs(A.out, exist_ok=True)

GEN = re.compile(r"(^|/)(node_modules|vendor|vendors|third_party|dist|build|out|\.next|coverage|__pycache__|site-packages|venv|\.venv|bower_components|Pods)/|\.min\.(js|css)$|(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml)$|\.generated\.|\.pb\.go$|_pb2\.py$", re.I)

pc = pd.read_csv(A.counts)
con = sqlite3.connect(A.db)

parts = [pc.sort_values(["R", "pr_id"], ascending=[False, True]).groupby("group").head(A.top)]
parts.append(pc.sort_values(["R", "pr_id"], ascending=[False, True]).groupby(["language", "group"]).head(A.top_per_language))
chk = pd.concat(parts).drop_duplicates("pr_id").sort_values(["group", "R"], ascending=[True, False]).reset_index(drop=True)

ids = ",".join(str(int(i)) for i in chk.pr_id)
ref = pd.read_sql_query(f"SELECT pr_id,sha,type,description,left_file,left_line,right_file,right_line FROM refactorings WHERE pr_id IN ({ids})", con)
ref[["description", "left_file", "right_file"]] = ref[["description", "left_file", "right_file"]].fillna("")

rows = []
for _, r in chk.iterrows():
    x = ref[ref.pr_id == r.pr_id]
    n = len(x)
    tc = x.type.value_counts()
    cc = x.sha.value_counts()
    k_loc = x.drop_duplicates(["sha", "type", "description", "left_file", "left_line", "right_file", "right_line"])
    k_txt = x.drop_duplicates(["type", "description", "left_file", "right_file"])
    k_desc = x.drop_duplicates(["type", "description"])
    path = np.where(x.right_file != "", x.right_file, x.left_file)
    gen = int(sum(bool(GEN.search(f)) for f in path))
    rows.append(dict(pr_id=int(r.pr_id), group=r.group, repo=r.repo, language=r.language, R_in_counts=int(r.R), refactoring_rows=n, rows_equal_counts=bool(n == r.R),
                     commits=int(r.commits), size=r["size"], distinct_types=int(tc.size), top_type=tc.index[0] if n else "", top_type_share=round(float(tc.iloc[0] / n), 3) if n else None,
                     commits_with_detections=int(cc.size), max_in_one_commit=int(cc.iloc[0]) if n else 0, top_commit_share=round(float(cc.iloc[0] / n), 3) if n else None,
                     duplicate_rows_same_commit=n - len(k_loc), repeated_across_commits=len(k_loc) - len(k_txt), distinct_type_file_description=len(k_txt),
                     distinct_type_description=len(k_desc), repeat_share=round(1 - len(k_txt) / n, 3) if n else None,
                     files_touched=int(pd.Series(path).nunique()), generated_or_vendored_share=round(gen / n, 3) if n else None))
Ct = pd.DataFrame(rows)
Ct.to_csv(P("rq3_extreme_prs_check.csv"), index=False)

con.close()
pd.set_option("display.width", 250, "display.max_columns", 40)
print(Ct.drop(columns=["repo"]).head(12).to_string(index=False))
print("written:", P("rq3_extreme_prs_check.csv"))
