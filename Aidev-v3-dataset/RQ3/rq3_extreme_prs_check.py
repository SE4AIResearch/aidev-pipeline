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

rows, types = [], []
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
    for t, c in tc.head(8).items():
        types.append(dict(pr_id=int(r.pr_id), group=r.group, repo=r.repo, type=t, detections=int(c), share=round(float(c / n), 3)))
Ct = pd.DataFrame(rows)
Ct.to_csv(P("rq3_extreme_prs_check.csv"), index=False)
pd.DataFrame(types).to_csv(P("rq3_extreme_prs_types.csv"), index=False)

agg = pd.read_sql_query("""SELECT pr_id, COUNT(*) AS raw,
    COUNT(DISTINCT type || '|' || COALESCE(description,'') || '|' || COALESCE(left_file,'') || '|' || COALESCE(right_file,'')) AS uniq
    FROM refactorings GROUP BY pr_id""", con)
con.close()
d = pc.merge(agg, on="pr_id", how="left")
d[["raw", "uniq"]] = d[["raw", "uniq"]].fillna(0)

def summ(x):
    hi = x.sort_values(["R", "pr_id"], ascending=[False, True])
    return dict(PRs=len(x), mean_R=round(x.R.mean(), 2), mean_R_distinct=round(x.uniq.mean(), 2), repeated_share=round(1 - x.uniq.sum() / x.raw.sum(), 4) if x.raw.sum() else None,
                mean_R_without_top1=round(hi.R.iloc[1:].mean(), 2) if len(x) > 1 else None, top1_R=int(hi.R.iloc[0]),
                top1_share_of_group_total=round(hi.R.iloc[0] / x.R.sum(), 3) if x.R.sum() else None)

S = []
for lang in ["Java", "Kotlin", "Python", "TypeScript", "JavaScript", "C", "C++", "All languages"]:
    sub = d if lang == "All languages" else d[d.language == lang]
    cell = {}
    for g in ("Agent", "Human"):
        x = sub[sub.group == g]
        if len(x):
            s = summ(x); cell[g] = s
            S.append(dict(language=lang, group=g, **s))
    if "Agent" in cell and "Human" in cell:
        a, h = cell["Agent"], cell["Human"]
        S.append(dict(language=lang, group="Agent minus Human", PRs=None, mean_R=round(a["mean_R"] - h["mean_R"], 2), mean_R_distinct=round(a["mean_R_distinct"] - h["mean_R_distinct"], 2),
                      repeated_share=None, mean_R_without_top1=round(a["mean_R_without_top1"] - h["mean_R_without_top1"], 2), top1_R=None, top1_share_of_group_total=None))
St = pd.DataFrame(S)
St.to_csv(P("rq3_repeat_sensitivity.csv"), index=False)

pd.set_option("display.width", 250, "display.max_columns", 40)
print(Ct.drop(columns=["repo"]).head(12).to_string(index=False))
print(St.to_string(index=False))
print("written:", P("rq3_extreme_prs_check.csv"), P("rq3_extreme_prs_types.csv"), P("rq3_repeat_sensitivity.csv"))
