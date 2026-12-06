#!/usr/bin/env python3
"""
RQ3 for AIDev v5 (Agent PRs only): how many refactorings do Agent PRs contain?
Same rules as the v3 RQ3 script (rq3_run_all.py), with only the analyses that do not compare Agent with Human:

Population (same as v3)
  PRs with at least one refactoring (n_ref > 0, status ok or partial), one record per repo + PR number, in the seven languages
  Java, Kotlin, Python, TypeScript, JavaScript, C, C++. All PRs are pure_agent in v5.
Counting unit (same as v3)
  One row per PR. R = refactoring detections in the PR. D = number of distinct refactoring types. Rates per commit use the PR's commits.

Output files (written to --out)
  rq3_pr_counts.csv               one row per PR: agent, language, R, D, commits, year, fetched PR size and changed files
  A  rq3_A_top10.csv              the ten most frequent refactoring operations per language
  B  rq3_B_table.csv              refactorings per PR (mean, median, quartiles, IQR) and per commit, by language
  D  rq3_D_table.csv              volume (R) and diversity (D): mean and median per language
  E  rq3_E2_size.csv              PR size (lines added + deleted) and changed files; Spearman correlation of R with size and with commits
  rq3_sensitivity_no_partial.csv  mean R with and without 'partial' PRs (some of their commits failed)
  rq3_tables.html                 all tables on one page
Left out (they compare Agent with Human, and v5 has no Human group): B3, C, E1, E3, F, G.

Run from ~/aidev-v5-dataset:  python3 RQ3/rq3_v5.py --out RQ3
"""
import argparse, glob, html, json, os, sqlite3, sys
import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--db", default="data/refminer_v5.db")
ap.add_argument("--out", default="RQ3")
ap.add_argument("--size-dirs", default="RQ3/rq3_size", help="folders with fetched PR size (rq3_size_fetch_v5.py output)")
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
P = lambda n: os.path.join(A.out, n)
LANGS = ["Java", "Kotlin", "Python", "TypeScript", "JavaScript", "C", "C++"]

# ---------------------------------------------------------------- population and per-PR counts (same as v3)
con = sqlite3.connect(A.db)
pr = pd.read_sql_query("""SELECT pr_id,label,agent,repo,pr_number,language,created_at,status,n_commits,n_ref FROM pull_requests
    WHERE selected=1 AND analysed=1 AND status IN ('ok','partial') AND label = 'pure_agent' AND n_ref > 0 ORDER BY pr_id""", con)
print("analysed PRs:", len(pr), pr.label.value_counts().to_dict(), flush=True)
pr["_key"] = pr["repo"].str.lower() + "#" + pr["pr_number"].astype(str)
print("rows:", len(pr), "| unique pr_id:", pr.pr_id.nunique(), "| unique repo+PR number:", pr["_key"].nunique(), flush=True)
dup = pr[pr.duplicated("pr_id", keep=False) | pr.duplicated("_key", keep=False)]
if len(dup):
    print("DUPLICATES:", len(dup), "rows", flush=True)
    pr = pr.sort_values("pr_id").drop_duplicates("_key", keep="first")
else:
    print("no duplicate PRs", flush=True)
pr = pr.drop(columns="_key")
other = pr[~pr.language.isin(LANGS)]
if len(other): print("not in the seven languages (excluded):", other.language.value_counts().to_dict(), flush=True)
pr = pr[pr.language.isin(LANGS)].copy()
pr["group"] = "Agent"
print("RQ3 PRs (seven languages):", len(pr), pr.language.value_counts().to_dict(), flush=True)

ref = pd.read_sql_query("SELECT pr_id,type FROM refactorings", con)
ref = ref[ref.pr_id.isin(pr.pr_id)]
cm = pd.read_sql_query("SELECT pr_id,COUNT(*) AS commits FROM commits GROUP BY pr_id", con)
con.close()
g = ref.groupby("pr_id").type.agg(R="size", D="nunique")
pr = pr.merge(g, left_on="pr_id", right_index=True, how="left").merge(cm, on="pr_id", how="left")
pr[["R", "D", "commits"]] = pr[["R", "D", "commits"]].fillna(0).astype(int)
print("check: PRs where refactoring rows differ from n_ref:", int((pr.R != pr.n_ref).sum()),
      "| commits rows differ from n_commits:", int((pr.commits != pr.n_commits).sum()), flush=True)
pr["year"] = pr.created_at.astype(str).str[:4]

# PR size (lines added + deleted, changed files), fetched from GitHub GraphQL as in v3 (rq3_size_fetch_v5.py)
sz = {}
for d_ in [x.strip() for x in A.size_dirs.split(",") if x.strip()]:
    for fn in glob.glob(os.path.join(os.path.expanduser(d_), "*.jsonl")):
        for line in open(fn):
            try: j = json.loads(line)
            except Exception: continue
            if j.get("status") == "ok" and j.get("additions") is not None: sz[j["pr_id"]] = (j["additions"] + j["deletions"], j.get("changed_files"))
pr["size"] = pr.pr_id.map(lambda i: sz.get(i, (np.nan, np.nan))[0])
pr["files"] = pr.pr_id.map(lambda i: sz.get(i, (np.nan, np.nan))[1])
print("PR size found for", int(pr["size"].notna().sum()), "of", len(pr), "PRs", flush=True)
pr.drop(columns=["label", "pr_number", "n_commits", "n_ref"]).to_csv(P("rq3_pr_counts.csv"), index=False)

sel = lambda df, lang: df[df.language == lang]
iqr = lambda x: float(np.percentile(x, 75) - np.percentile(x, 25)) if len(x) else float("nan")

# ---------------------------------------------------------------- A: top 10 operations
rows, A_tab = [], {}
ref2 = ref.merge(pr[["pr_id", "language"]], on="pr_id")
for lang in LANGS:
    c = ref2[ref2.language == lang].type.value_counts()
    items = [(k, int(v)) for k, v in c.head(10).items()]
    others = int(c.iloc[10:].sum())
    A_tab[lang] = (items, others, int(c.sum()))
    for i, (k, v) in enumerate(items, 1): rows.append([lang, "Agent", i, k, v])
    rows.append([lang, "Agent", "Others", "Others", others])
pd.DataFrame(rows, columns=["language", "group", "rank", "operation", "count"]).to_csv(P("rq3_A_top10.csv"), index=False)

# ---------------------------------------------------------------- B: per PR and per commit
B = []
for lang in LANGS + ["All languages"]:
    d = pr if lang == "All languages" else sel(pr, lang)
    R = d.R.to_numpy()
    B.append(dict(language=lang, group="Agent", PRs=len(d), mean_per_PR=round(R.mean(), 2) if len(d) else None, median_per_PR=float(np.median(R)) if len(d) else None,
                  Q1=float(np.percentile(R, 25)) if len(d) else None, Q3=float(np.percentile(R, 75)) if len(d) else None, IQR=iqr(R),
                  refactorings=int(R.sum()), commits=int(d.commits.sum()),
                  refactorings_per_commit=round(R.sum() / d.commits.sum(), 3) if d.commits.sum() else None))
Bt = pd.DataFrame(B); Bt.to_csv(P("rq3_B_table.csv"), index=False)

# ---------------------------------------------------------------- D: volume and diversity
D = []
for lang in LANGS + ["All languages"]:
    d = pr if lang == "All languages" else sel(pr, lang)
    D.append(dict(language=lang, Agent_PRs=len(d), Agent_mean_R=round(d.R.mean(), 2) if len(d) else None, Agent_median_R=float(d.R.median()) if len(d) else None,
                  Agent_mean_D=round(d.D.mean(), 2) if len(d) else None, Agent_median_D=float(d.D.median()) if len(d) else None,
                  Agent_IQR_D=iqr(d.D.to_numpy()) if len(d) else None))
Dt = pd.DataFrame(D); Dt.to_csv(P("rq3_D_table.csv"), index=False)

# ---------------------------------------------------------------- E2: PR size
def spearman(x, y):
    m = x.notna() & y.notna()
    return round(float(x[m].rank().corr(y[m].rank())), 3) if m.sum() > 2 else None
E2 = []
for lang in LANGS + ["All languages"]:
    dg = pr if lang == "All languages" else sel(pr, lang)
    s_ = dg["size"].dropna()
    E2.append(dict(language=lang, group="Agent", PRs=len(dg), PRs_with_size=len(s_),
                   size_median=float(s_.median()) if len(s_) else None, size_mean=round(float(s_.mean()), 1) if len(s_) else None,
                   size_Q1=float(s_.quantile(.25)) if len(s_) else None, size_Q3=float(s_.quantile(.75)) if len(s_) else None,
                   changed_files_median=float(dg["files"].median()) if dg["files"].notna().any() else None,
                   spearman_R_vs_size=spearman(dg.R, dg["size"]), spearman_R_vs_commits=spearman(dg.R, dg.commits)))
E2t = pd.DataFrame(E2); E2t.to_csv(P("rq3_E2_size.csv"), index=False)

# ---------------------------------------------------------------- sensitivity: leave out 'partial' PRs
S = []
for lang in LANGS + ["All languages"]:
    d = pr if lang == "All languages" else sel(pr, lang)
    f = d[d.status == "ok"]
    S.append(dict(language=lang, PRs_agent=len(d), partial_agent=int((d.status == "partial").sum()),
                  mean_R_all=round(d.R.mean(), 3) if len(d) else None, mean_R_ok_only=round(f.R.mean(), 3) if len(f) else None))
St = pd.DataFrame(S); St.to_csv(P("rq3_sensitivity_no_partial.csv"), index=False)

# ---------------------------------------------------------------- HTML page with all tables
CSS = ("body{font-family:Georgia,serif;margin:24px;color:#111}h2{margin-top:32px}table{border-collapse:collapse;font-size:13px;margin-bottom:12px}"
       "th{background:#000;color:#fff;padding:5px 10px}td{padding:2px 10px}tr:nth-child(even) td{background:#eee}td.n,th.n{text-align:right}")
h = ['<!doctype html><meta charset="utf-8"><title>RQ3 refactoring operations (v5, Agent PRs)</title><style>' + CSS + "</style>"]
h.append("<h2>Analysis A: top 10 refactoring operations</h2>")
for lang in LANGS:
    ag = A_tab[lang]
    h.append(f"<h3>{html.escape(lang)}</h3><table><tr><th></th><th colspan=2>Agent PRs ({len(sel(pr, lang)):,})</th></tr><tr><th>Rank</th><th>Operation</th><th class=n>Count</th></tr>")
    for i, (k, v) in enumerate(ag[0], 1): h.append(f"<tr><td>{i}</td><td>{html.escape(k)}</td><td class=n>{v:,}</td></tr>")
    h.append(f"<tr><td></td><td>Others</td><td class=n>{ag[1]:,}</td></tr></table>")
def table(df, title, note=""):
    t = [f"<h2>{title}</h2>" + (f"<p>{note}</p>" if note else "") + "<table><tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in df.columns) + "</tr>"]
    for r in df.itertuples(index=False):
        t.append("<tr>" + "".join(f"<td class=n>{'' if (v is None or (isinstance(v, float) and v != v)) else (f'{v:,}' if isinstance(v, (int, np.integer)) else v)}</td>" for v in r) + "</tr>")
    return "".join(t) + "</table>"
h.append(table(Bt, "Analysis B: refactorings per PR and per commit", "Includes only PRs with at least one detected refactoring (n_ref > 0)."))
h.append(table(Dt, "Analysis D: volume (R) and refactoring-type diversity (D = number of distinct refactoring types) per PR", "Diversity partly reflects volume: a PR cannot contain more distinct types than refactorings."))
h.append(table(E2t, "Analysis E2: PR size", "Size = lines added + deleted (GitHub). Spearman = rank correlation of refactorings per PR with size / with commits."))
h.append(table(St, "Sensitivity: without 'partial' PRs", "Partial = some of the PR's commits could not be analysed; mean R with and without them."))
open(P("rq3_tables.html"), "w", encoding="utf-8").write("\n".join(h))

print("\nB table:\n" + Bt.to_string(index=False))
print("\nD table:\n" + Dt.to_string(index=False))
print("\nE2 PR size:\n" + E2t.to_string(index=False))
print("\nsensitivity (no partial):\n" + St.to_string(index=False))
for lang in LANGS: print(f"A {lang:10s} top 5:", ", ".join(f"{k} {v:,}" for k, v in A_tab[lang][0][:5]))
print("\nwritten to", os.path.abspath(A.out), ": rq3_pr_counts.csv rq3_A_top10.csv rq3_B_table.csv rq3_D_table.csv rq3_E2_size.csv rq3_sensitivity_no_partial.csv rq3_tables.html")
