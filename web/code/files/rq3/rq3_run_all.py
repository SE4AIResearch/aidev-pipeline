#!/usr/bin/env python3
"""
RQ3: do Agent and Human PRs differ in how many refactorings they contain?

Population
  PRs with at least one refactoring detected by RefactoringMiner 3.1.6 (n_ref > 0, status ok or partial), in seven languages:
  Java, Kotlin, Python, TypeScript, JavaScript, C, C++.
  Agent group: all pure_agent PRs (10,207). Human group: the pure_human PRs listed in --human-ids (1,141 that pass the authorship check).

Counting unit
  One row per PR. R = refactoring detections in the PR (every detected instance counts). D = number of distinct refactoring types in the PR.
  Rates per commit use the PR's contributed commits. Comparisons are Agent minus Human, by language and over all languages.

Output files (written to --out)
  rq3_pr_counts.csv           one row per PR: group, language, R, D, commits, year, fetched PR size and changed files
  A  rq3_A_top10.csv          the ten most frequent refactoring operations per language and group
  B  rq3_B_table.csv          refactorings per PR (mean, median, quartiles, IQR) and per commit, by language and group
     rq3_B3_adjusted.csv      comparison inside repositories that have both groups: log(1+R) on Agent, repository fixed effects,
                              standard errors clustered by repository; second model adds PR size and commits
  C  rq3_C_table.csv          uncertainty and outliers: repository bootstrap interval of the difference, after outlier removal,
                              leave-one-PR-out range, winsorised difference, whether the direction changes
  D  rq3_D_table.csv          volume and diversity: mean and median R and D per group, and the Agent minus Human differences with intervals
  E  rq3_E1_repo_overlap.csv  repositories with Agent PRs only, Human PRs only, or both; share of PRs in shared repositories
     rq3_E2_size.csv          PR size (lines added + deleted) and changed files; Spearman correlation of R with size and with commits
     rq3_E3_size_strata.csv   mean R of both groups within PR-size quartiles of each language
  F  rq3_F_balanced.csv       stratified comparison: language x PR-size quartile, equal numbers of Agent and Human PRs drawn in every stratum
  G  rq3_G_matched.csv        matched comparison: repository x PR-size quartile x commit bin, equal numbers per cell
     rq3_G_balance.csv        balance of size and commits before and after matching (standardised mean differences)
  rq3_sensitivity_no_partial.csv   the difference with and without 'partial' PRs (some of their commits failed)
  rq3_tables.html             all tables on one page

Run (the 1,141 Human PR ids, the 326 excluded PRs with reasons and the script that writes both are in this folder: human_1141_ids.csv, excluded_326.csv, authorship_check.py)
  python3 rq3_run_all.py --human-ids human_1141_ids.csv --out <output folder>
  Without --human-ids every pure_human PR in the refactoring set (1,467) is used.
"""

import argparse, csv, html, math, os, sqlite3, sys
import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--db", default="pipeline/data/refminer_v3.db")
ap.add_argument("--v3", default=os.environ.get("AIDEV_V3", "/home/vsanghra/aidev/v3/"))
ap.add_argument("--out", default=".")
ap.add_argument("--size-dirs", default="~/aidev-v6/rq4/rq4_fetch,~/aidev-v6/rq3/rq3_size", help="folders with fetched PR size (additions, deletions, changed_files, commits)")
ap.add_argument("--human-ids", default="", help="CSV with a pr_id column; if given, the Human group is limited to these PRs")
ap.add_argument("--boot", type=int, default=5000)
ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--strata-draws", type=int, default=1000, help="random draws for the stratified comparison F and the matched comparison G")
ap.add_argument("--min-matched", type=int, default=20, help="minimum matched PRs per group for the matched comparison G to count as enough")
ap.add_argument("--min-repos", type=int, default=5, help="minimum number of repositories contributing PRs for a bootstrap interval to be reported")
ap.add_argument("--min-valid-share", type=float, default=0.9, help="minimum share of bootstrap replicates that must be valid (both groups present) for an interval to be reported")
ap.add_argument("--min-unique", type=int, default=20, help="minimum number of distinct bootstrap values; fewer means the distribution is degenerate and no interval is reported")
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
P = lambda n: os.path.join(A.out, n)
LANGS = ["Java", "Kotlin", "Python", "TypeScript", "JavaScript", "C", "C++"]
GROUP = {"pure_agent": "Agent", "pure_human": "Human"}
RNG = np.random.default_rng(A.seed)

# ---------------------------------------------------------------- population and per-PR counts
con = sqlite3.connect(A.db)
pr = pd.read_sql_query("""SELECT pr_id,label,agent,repo,pr_number,language,created_at,status,n_commits,n_ref FROM pull_requests
    WHERE selected=1 AND analysed=1 AND status IN ('ok','partial') AND label IN ('pure_agent','pure_human') AND n_ref > 0 ORDER BY pr_id""", con)
if A.human_ids: pr = pr[(pr.label == "pure_agent") | pr.pr_id.isin(pd.read_csv(A.human_ids).pr_id)]
print("analysed PRs:", len(pr), pr.label.value_counts().to_dict(), flush=True)
pr["_key"] = pr["repo"].str.lower() + "#" + pr["pr_number"].astype(str)
print("rows:", len(pr), "| unique pr_id:", pr.pr_id.nunique(), "| unique repo+PR number:", pr["_key"].nunique(), flush=True)
dup = pr[pr.duplicated("pr_id", keep=False) | pr.duplicated("_key", keep=False)]
if len(dup):
    bad = dup.groupby("_key").label.nunique()
    print("DUPLICATES:", len(dup), "rows;", int((bad > 1).sum()), "with conflicting label", flush=True)
    if (bad > 1).any(): sys.exit("duplicate PRs with conflicting labels: resolve first")
    pr = pr.sort_values("pr_id").drop_duplicates("_key", keep="first")
else:
    print("no duplicate PRs", flush=True)
pr = pr.drop(columns="_key")
other = pr[~pr.language.isin(LANGS)]
if len(other): print("not in the seven languages (excluded):", other.language.value_counts().to_dict(), flush=True)
pr = pr[pr.language.isin(LANGS)].copy()
pr["group"] = pr.label.map(GROUP)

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

# PR size (lines added + deleted, changed files): fetched with GitHub GraphQL (rq4_fetch.py / rq3_size_fetch.py); the AIDev PR files do not carry it
import glob, json
sz = {}
for d_ in [x.strip() for x in A.size_dirs.split(",") if x.strip()]:
    for fn in glob.glob(os.path.join(os.path.expanduser(d_), "*.jsonl")):
        for line in open(fn):
            try: j = json.loads(line)
            except Exception: continue
            if j.get("status") == "ok" and j.get("additions") is not None: sz[j["pr_id"]] = (j["additions"] + j["deletions"], j.get("changed_files"))
pr["size"] = pr.pr_id.map(lambda i: sz.get(i, (np.nan, np.nan))[0])
pr["files"] = pr.pr_id.map(lambda i: sz.get(i, (np.nan, np.nan))[1])
SIZE_OK = pr["size"].notna().mean() >= 0.9
print("PR size found for", int(pr["size"].notna().sum()), "of", len(pr), "PRs;",
      "size is used in the adjusted comparison" if SIZE_OK else "coverage under 90%: size is left out of the adjusted comparison (run rq3_size_fetch.py)", flush=True)
pr.drop(columns=["label", "pr_number", "n_commits", "n_ref"]).to_csv(P("rq3_pr_counts.csv"), index=False)


def sel(df, lang, grp): return df[(df.language == lang) & (df.group == grp)]


def iqr(x): return float(np.percentile(x, 75) - np.percentile(x, 25)) if len(x) else float("nan")


# ---------------------------------------------------------------- A: top 10 operations
rows, A_tab = [], {}
ref2 = ref.merge(pr[["pr_id", "language", "group"]], on="pr_id")
for lang in LANGS:
    for grp in ("Human", "Agent"):
        c = ref2[(ref2.language == lang) & (ref2.group == grp)].type.value_counts()
        top = c.head(10)
        items = [(k, int(v)) for k, v in top.items()]
        others = int(c.iloc[10:].sum())
        A_tab[(lang, grp)] = (items, others, int(c.sum()))
        for i, (k, v) in enumerate(items, 1): rows.append([lang, grp, i, k, v])
        rows.append([lang, grp, "Others", "Others", others])
pd.DataFrame(rows, columns=["language", "group", "rank", "operation", "count"]).to_csv(P("rq3_A_top10.csv"), index=False)

# ---------------------------------------------------------------- B1 / B2: per PR and per commit
B = []
for lang in LANGS + ["All languages"]:
    for grp in ("Agent", "Human"):
        d = pr[pr.group == grp] if lang == "All languages" else sel(pr, lang, grp)
        R = d.R.to_numpy()
        B.append(dict(language=lang, group=grp, PRs=len(d), mean_per_PR=round(R.mean(), 2) if len(d) else None, median_per_PR=float(np.median(R)) if len(d) else None,
                      Q1=float(np.percentile(R, 25)) if len(d) else None, Q3=float(np.percentile(R, 75)) if len(d) else None, IQR=iqr(R),
                      refactorings=int(R.sum()), commits=int(d.commits.sum()),
                      refactorings_per_commit=round(R.sum() / d.commits.sum(), 3) if d.commits.sum() else None))
Bt = pd.DataFrame(B); Bt.to_csv(P("rq3_B_table.csv"), index=False)


# ---------------------------------------------------------------- bootstrap (repositories resampled within each group)
def cluster_stats(d, col):
    s = d.groupby("repo")[col].agg(["sum", "count"])
    return s["sum"].to_numpy(float), s["count"].to_numpy(float)


def boot_means(sums, cnts, B_, chunk=250):
    k = len(sums); out = np.empty(B_)
    for i in range(0, B_, chunk):
        n = min(chunk, B_ - i)
        idx = RNG.integers(0, k, size=(n, k))
        out[i:i + n] = sums[idx].sum(1) / cnts[idx].sum(1)
    return out


def boot_diff(da, dh, col):
    sa, ca = cluster_stats(da, col); sh, ch = cluster_stats(dh, col)
    d = boot_means(sa, ca, A.boot) - boot_means(sh, ch, A.boot)
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def diff(da, dh, col="R"): return float(da[col].mean() - dh[col].mean())


def top1_removed(d, col="R"):
    k = int(math.ceil(0.01 * len(d)))
    return d.sort_values([col, "pr_id"], ascending=[False, True]).iloc[k:]


def winsor(d, col="R"):
    cap = np.percentile(d[col], 99)
    return d.assign(**{col: d[col].clip(upper=cap)})


def loo_range(d, other_mean, agent_is_d):
    x = d.R.to_numpy(float); n = len(x)
    m = (x.sum() - x) / (n - 1)
    v = m - other_mean if agent_is_d else other_mean - m
    return float(v.min()), float(v.max())


# ---------------------------------------------------------------- C: uncertainty and outliers
C = []
for lang in LANGS:
    da, dh = sel(pr, lang, "Agent"), sel(pr, lang, "Human")
    if len(da) < 2 or len(dh) < 2:
        C.append(dict(language=lang, original_difference=None)); continue
    orig = diff(da, dh)
    lo, hi = boot_diff(da, dh, "R")
    small = min(len(da), len(dh)) < 100
    if small:
        # leave-one-out over the small group(s): range of the difference when each single PR is dropped
        rng_ = []
        if len(dh) < 100: rng_.append(loo_range(dh, da.R.mean(), False))
        if len(da) < 100: rng_.append(loo_range(da, dh.R.mean(), True))
        loo = (min(r[0] for r in rng_), max(r[1] for r in rng_))
        no_out = None
    else:
        loo = (None, None)
        no_out = diff(top1_removed(da), top1_removed(dh))
    wz = diff(winsor(da), winsor(dh))
    flips = [x for x in (no_out, wz) if x is not None and np.sign(x) != np.sign(orig)]
    if small and loo[0] is not None and loo[0] < 0 < loo[1]: flips.append(0)      # leave-one-out range crosses zero
    C.append(dict(language=lang, PRs_agent=len(da), PRs_human=len(dh), original_difference=round(orig, 3), CI_low=round(lo, 3), CI_high=round(hi, 3),
                  after_outlier_removal=None if no_out is None else round(no_out, 3),
                  leave_one_out_min=None if loo[0] is None else round(loo[0], 3), leave_one_out_max=None if loo[1] is None else round(loo[1], 3),
                  after_winsorization=round(wz, 3), direction_changes=bool(flips)))
    print("C", lang, "diff", round(orig, 2), "CI", (round(lo, 2), round(hi, 2)), flush=True)
Ct = pd.DataFrame(C); Ct.to_csv(P("rq3_C_table.csv"), index=False)

# ---------------------------------------------------------------- D: volume and diversity
D = []
for lang in LANGS + ["All languages"]:
    row = dict(language=lang)
    das = pr[pr.group == "Agent"] if lang == "All languages" else sel(pr, lang, "Agent")
    dhs = pr[pr.group == "Human"] if lang == "All languages" else sel(pr, lang, "Human")
    for grp, d in (("Agent", das), ("Human", dhs)):
        row[grp + "_PRs"] = len(d)
        row[grp + "_mean_R"] = round(d.R.mean(), 2) if len(d) else None
        row[grp + "_median_R"] = float(d.R.median()) if len(d) else None
        row[grp + "_mean_D"] = round(d.D.mean(), 2) if len(d) else None
        row[grp + "_median_D"] = float(d.D.median()) if len(d) else None
        row[grp + "_IQR_D"] = iqr(d.D.to_numpy()) if len(d) else None
        w = d[d.R > 0]
    if len(das) >= 2 and len(dhs) >= 2:
        for col in ("R", "D"):
            lo, hi = boot_diff(das, dhs, col)
            row[f"diff_{col}_agent_minus_human"] = round(diff(das, dhs, col), 3)
            row[f"diff_{col}_CI_low"], row[f"diff_{col}_CI_high"] = round(lo, 3), round(hi, 3)
    D.append(row)
Dt = pd.DataFrame(D); Dt.to_csv(P("rq3_D_table.csv"), index=False)


# ---------------------------------------------------------------- B3: matched / adjusted comparison
def ols_cluster(X, y, cl):
    XtX = np.linalg.pinv(X.T @ X); beta = XtX @ X.T @ y; e = y - X @ beta
    meat = np.zeros((X.shape[1], X.shape[1])); G = 0
    for c in np.unique(cl):
        m = cl == c; s = X[m].T @ e[m]; meat += np.outer(s, s); G += 1
    n, k = X.shape
    V = XtX @ meat @ XtX * (G / max(G - 1, 1)) * ((n - 1) / max(n - k, 1))
    return beta, np.sqrt(np.diag(V)), G


def fe_model(ds, use_size):
    """log(1+R) on Agent (+ log commits, + log size, + year dummies), repository fixed effects, SE clustered by repository."""
    if use_size: ds = ds[ds["size"].notna()]
    if ds.repo.nunique() < 5 or ds.group.nunique() < 2: return None
    y = np.log1p(ds.R.to_numpy(float))
    cols = [(ds.group == "Agent").to_numpy(float), np.log1p(ds.commits.to_numpy(float))]
    names = ["agent", "log_commits"]
    if use_size: cols.append(np.log1p(ds["size"].to_numpy(float))); names.append("log_size")
    for yr in sorted(ds.year.unique())[1:]: cols.append((ds.year == yr).to_numpy(float)); names.append("year_" + yr)
    X = np.column_stack(cols); rep = ds.repo.to_numpy()
    dfm = pd.DataFrame(X); dfm["y"] = y; dfm["rep"] = rep
    means = dfm.groupby("rep").transform("mean")          # within-repository transformation = repository fixed effects
    Xw = (dfm.drop(columns=["y", "rep"]) - means.drop(columns="y")).to_numpy(); yw = (dfm["y"] - means["y"]).to_numpy()
    keep = [j for j in range(Xw.shape[1]) if Xw[:, j].std() > 1e-12]
    if 0 not in keep: return None
    b, se, G = ols_cluster(Xw[:, keep], yw, rep)
    j = keep.index(0)
    return dict(coef=b[j], se=se[j], G=G, n=len(ds), adj="repository, " + ", ".join(n.replace("_", " ") for n in names[1:]))


B3 = []
for lang in LANGS:
    d = pr[pr.language == lang]
    both = d.groupby("repo").group.nunique()
    shared = both[both == 2].index
    ds = d[d.repo.isin(shared)]
    da, dh = ds[ds.group == "Agent"], ds[ds.group == "Human"]
    row = dict(language=lang, shared_repos=len(shared), PRs_agent_in_shared=len(da), PRs_human_in_shared=len(dh),
               mean_R_agent_shared=round(da.R.mean(), 2) if len(da) else None, mean_R_human_shared=round(dh.R.mean(), 2) if len(dh) else None,
               diff_shared_repos=round(diff(da, dh), 3) if len(da) and len(dh) else None)
    if len(shared) >= 5 and len(da) and len(dh):
        m0 = fe_model(ds, False)
        if m0:
            row.update(coef_agent_log1p=round(m0["coef"], 3), se=round(m0["se"], 3), CI_low=round(m0["coef"] - 1.96 * m0["se"], 3),
                       CI_high=round(m0["coef"] + 1.96 * m0["se"], 3), approx_ratio_agent_vs_human=round(math.exp(m0["coef"]), 2),
                       clusters=m0["G"], adjusted_for=m0["adj"])
        m1 = fe_model(ds, True) if SIZE_OK else None
        if m1:
            row.update(size_model_PRs=m1["n"], coef_agent_with_size=round(m1["coef"], 3), se_with_size=round(m1["se"], 3),
                       CI_low_with_size=round(m1["coef"] - 1.96 * m1["se"], 3), CI_high_with_size=round(m1["coef"] + 1.96 * m1["se"], 3),
                       ratio_with_size=round(math.exp(m1["coef"]), 2), adjusted_for_with_size=m1["adj"])
    B3.append(row)
B3t = pd.DataFrame(B3); B3t.to_csv(P("rq3_B3_adjusted.csv"), index=False)

# ---------------------------------------------------------------- E: repository overlap and PR size
def spearman(x, y):
    m = x.notna() & y.notna()
    return round(float(x[m].rank().corr(y[m].rank())), 3) if m.sum() > 2 else None


E1, E2, E3 = [], [], []
for lang in LANGS + ["All languages"]:
    d = pr if lang == "All languages" else pr[pr.language == lang]
    ng = d.groupby("repo").group.nunique(); gset = d.groupby("repo").group.agg(lambda x: set(x))
    both_r = set(ng[ng == 2].index); a_only = set(gset[gset.map(lambda x: x == {"Agent"})].index); h_only = set(gset[gset.map(lambda x: x == {"Human"})].index)
    da, dh = d[d.group == "Agent"], d[d.group == "Human"]
    E1.append(dict(language=lang, repos=d.repo.nunique(), repos_agent_only=len(a_only), repos_human_only=len(h_only), repos_both=len(both_r),
                   PRs_agent=len(da), PRs_human=len(dh),
                   pct_agent_PRs_in_shared_repos=round(100 * da.repo.isin(both_r).mean(), 1) if len(da) else None,
                   pct_human_PRs_in_shared_repos=round(100 * dh.repo.isin(both_r).mean(), 1) if len(dh) else None))
    for grp, dg in (("Agent", da), ("Human", dh)):
        s_ = dg["size"].dropna()
        E2.append(dict(language=lang, group=grp, PRs=len(dg), PRs_with_size=len(s_),
                       size_median=float(s_.median()) if len(s_) else None, size_mean=round(float(s_.mean()), 1) if len(s_) else None,
                       size_Q1=float(s_.quantile(.25)) if len(s_) else None, size_Q3=float(s_.quantile(.75)) if len(s_) else None,
                       changed_files_median=float(dg["files"].median()) if dg["files"].notna().any() else None,
                       spearman_R_vs_size=spearman(dg.R, dg["size"]), spearman_R_vs_commits=spearman(dg.R, dg.commits)))
    if SIZE_OK:
        w = d[d["size"].notna()].copy()
        if len(w) >= 40 and w.group.nunique() == 2:
            w["bin"] = pd.qcut(w["size"].rank(method="first"), 4, labels=["Q1 smallest", "Q2", "Q3", "Q4 largest"])
            for bn, x in w.groupby("bin", observed=True):
                xa, xh = x[x.group == "Agent"], x[x.group == "Human"]
                E3.append(dict(language=lang, size_quartile=str(bn), size_range=f"{int(x['size'].min()):,} to {int(x['size'].max()):,}",
                               PRs_agent=len(xa), PRs_human=len(xh), mean_R_agent=round(xa.R.mean(), 2) if len(xa) else None,
                               mean_R_human=round(xh.R.mean(), 2) if len(xh) else None,
                               diff_agent_minus_human=round(diff(xa, xh), 3) if len(xa) and len(xh) else None,
                               pct_of_agent_PRs=round(100 * len(xa) / max((w.group == "Agent").sum(), 1), 1),
                               pct_of_human_PRs=round(100 * len(xh) / max((w.group == "Human").sum(), 1), 1)))
E1t, E2t, E3t = pd.DataFrame(E1), pd.DataFrame(E2), pd.DataFrame(E3)
E1t.to_csv(P("rq3_E1_repo_overlap.csv"), index=False); E2t.to_csv(P("rq3_E2_size.csv"), index=False); E3t.to_csv(P("rq3_E3_size_strata.csv"), index=False)

# ---------------------------------------------------------------- F: stratified comparison by language and PR size
# The two groups differ a lot in size (Agent PRs far outnumber Human PRs, and they differ in PR size). Strata = language x PR-size quartile
# (quartiles within each language). In every stratum the same number of Agent PRs as Human PRs is drawn at random, so both groups have
# the same language and size mix; the interval resamples whole repositories and repeats the balanced draw in every resample.
rngF = np.random.default_rng(A.seed + 1)
rngFb = np.random.default_rng(A.seed + 3)


def interval(vals, total, repos):
    v = np.asarray(vals, float)
    if repos < A.min_repos: return None, None, "no interval: fewer than %d repositories" % A.min_repos
    if len(v) < A.min_valid_share * total: return None, None, "no interval: fewer than %d%% valid bootstrap replicates" % round(100 * A.min_valid_share)
    if len(v) == 0 or v.std() < 1e-9 or np.unique(np.round(v, 9)).size < A.min_unique: return None, None, "no interval: bootstrap distribution degenerate"
    return round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3), "reported"


def f_repo_boot(w):
    w = w.reset_index(drop=True)
    cid = pd.factorize(w.language.astype(str) + "|" + w["bin"].astype(str))[0]; nc = int(cid.max()) + 1
    ag = (w.group == "Agent").to_numpy(); R_ = w.R.to_numpy(float)
    groups = list(w.groupby(pd.factorize(w.repo)[0]).indices.values()); nr = len(groups)
    out = []
    for _ in range(A.boot):
        idx = np.concatenate([groups[i] for i in rngFb.integers(0, nr, nr)])
        a_, c_, r_ = ag[idx], cid[idx], R_[idx]
        kH = np.bincount(c_[~a_], minlength=nc); nA = np.bincount(c_[a_], minlength=nc)
        valid = (kH > 0) & (nA >= kH); nH = int(kH[valid].sum())
        if nH == 0: continue
        ia = np.flatnonzero(a_); ca = c_[ia]
        o = np.lexsort((rngFb.random(len(ia)), ca)); ia, ca = ia[o], ca[o]
        start = np.concatenate(([0], np.cumsum(nA)))[:-1]
        keep = ((np.arange(len(ia)) - start[ca]) < kH[ca]) & valid[ca]
        out.append((r_[ia[keep]].sum() - r_[(~a_) & valid[c_]].sum()) / nH)
    return out


def balanced(w):
    cells = []; keep_ids = []
    for _, x in w.groupby(["language", "bin"], observed=True):
        ra, rh = x.loc[x.group == "Agent", "R"].to_numpy(), x.loc[x.group == "Human", "R"].to_numpy()
        if len(rh) and len(ra) >= len(rh): cells.append((ra, rh)); keep_ids.append(x)
    nH = sum(len(rh) for _, rh in cells)
    if not nH: return None
    out = np.zeros((A.strata_draws, 5))
    for t in range(A.strata_draws):
        sa = sh = ca = ch = 0.0
        for ra, rh in cells:
            k = len(rh); a_ = ra[rngF.choice(len(ra), k, replace=False)]; h_ = rh[rngF.integers(0, k, k)]
            sa += a_.sum(); sh += h_.sum(); ca += (a_ > 0).sum(); ch += (h_ > 0).sum()
        out[t] = (sa / nH, sh / nH, sa / nH - sh / nH, 100 * ca / nH, 100 * ch / nH)
    used = pd.concat(keep_ids)
    repos = int(used.repo.nunique())
    reps = f_repo_boot(used); lo, hi, status = interval(reps, A.boot, repos)
    return dict(strata_used=len(cells), human_PRs_used=nH, agent_PRs_available=sum(len(ra) for ra, _ in cells), repos_contributing=repos, draws=A.strata_draws,
                mean_R_agent=round(out[:, 0].mean(), 2), mean_R_human=round(out[:, 1].mean(), 2),
                diff_agent_minus_human=round(out[:, 2].mean(), 3), CI_low=lo, CI_high=hi,
                draw_range_low=round(np.percentile(out[:, 2], 2.5), 3), draw_range_high=round(np.percentile(out[:, 2], 97.5), 3),
                valid_replicates=len(reps), bootstrap_replicates=A.boot, ci_status=status)


F = []
if SIZE_OK:
    wF = pr[pr["size"].notna()].copy()
    wF["bin"] = wF.groupby("language")["size"].transform(lambda s: pd.qcut(s.rank(method="first"), 4, labels=False))
    for lang in LANGS + ["All languages"]:
        d = wF if lang == "All languages" else wF[wF.language == lang]
        r_ = balanced(d)
        nh = int((d.group == "Human").sum())
        if r_: F.append(dict(language=lang, human_PRs_with_size=nh, human_PRs_dropped=nh - r_["human_PRs_used"], **r_))
Ft = pd.DataFrame(F)
for c_ in ("valid_replicates", "bootstrap_replicates"):
    if c_ in Ft: Ft[c_] = Ft[c_].astype("Int64")
Ft.to_csv(P("rq3_F_balanced.csv"), index=False)


# ---------------------------------------------------------------- G: matched comparison (rule 14): repository x PR-size quartile x commit bin
rngG = np.random.default_rng(A.seed + 2)


def smd_(x, y):
    if len(x) < 2 or len(y) < 2: return np.nan
    s_ = np.sqrt((np.var(x, ddof=1) + np.var(y, ddof=1)) / 2)
    return (np.mean(x) - np.mean(y)) / s_ if s_ > 0 else 0.0


def keep_(key, agent):
    t_ = pd.DataFrame({"key": key, "agent": agent, "u": rngG.random(len(key))})
    rk_ = t_.groupby(["key", "agent"])["u"].rank(method="first").to_numpy() - 1
    cnt_ = t_.groupby(["key", "agent"]).size().unstack(fill_value=0)
    if True not in cnt_.columns or False not in cnt_.columns: return np.zeros(len(key), bool), 0
    m_ = np.minimum(cnt_[True], cnt_[False])
    return rk_ < t_["key"].map(m_).fillna(0).to_numpy(), int(m_.sum())


def matched(sub, lang_):
    both_ = sub.groupby("repo")["agent"].agg(lambda s: bool(s.any() and (~s).any()))
    s = sub[sub.repo.isin(both_[both_].index)].reset_index(drop=True)
    row = dict(language=lang_, shared_repos=int(both_.sum()), agent_PRs_in_shared=int(s.agent.sum()), human_PRs_in_shared=int((~s.agent).sum()),
               repos_contributing=0, matched_PRs_per_group=0, mean_R_agent=None, mean_R_human=None, diff_agent_minus_human=None, CI_low=None, CI_high=None,
               draw_range_low=None, draw_range_high=None, valid_replicates=None, bootstrap_replicates=None, enough_matched="no",
               ci_status="not estimated: fewer than %d matched PRs per group" % A.min_matched)
    if len(s) == 0: return row, []
    s["rc"] = pd.factorize(s.repo)[0]
    ag = s.agent.to_numpy(); R_ = s.R.to_numpy(float); ls_ = s.ls.to_numpy(); lc_ = s.lc.to_numpy()
    size_ = s["size"].to_numpy(float); cm_ = s.commits.to_numpy(float); sq = s.sq.to_numpy(); cb = s.cb.to_numpy()
    key0 = s.rc.to_numpy() * 16 + sq * 4 + cb
    cc_ = pd.DataFrame({"rc": s.rc.to_numpy(), "key": key0, "agent": ag}).groupby(["rc", "key", "agent"]).size().unstack(fill_value=0)
    if True in cc_.columns and False in cc_.columns:
        row["repos_contributing"] = int(cc_[(cc_[True] > 0) & (cc_[False] > 0)].index.get_level_values(0).nunique())
    bal = [dict(language=lang_, stage="before matching", agent_PRs=int(ag.sum()), human_PRs=int((~ag).sum()),
                agent_median_size=float(np.median(size_[ag])), human_median_size=float(np.median(size_[~ag])),
                agent_median_commits=float(np.median(cm_[ag])), human_median_commits=float(np.median(cm_[~ag])),
                SMD_log_size=round(float(smd_(ls_[ag], ls_[~ag])), 3), SMD_log_commits=round(float(smd_(lc_[ag], lc_[~ag])), 3))]
    ra, rh, ss, sc, msa, msh, mca, mch = [], [], [], [], [], [], [], []
    m = 0
    for _ in range(A.strata_draws):
        km, m = keep_(key0, ag)
        if m == 0: break
        ka, kh = km & ag, km & ~ag
        ra.append(R_[ka].mean()); rh.append(R_[kh].mean())
        ss.append(smd_(ls_[ka], ls_[kh])); sc.append(smd_(lc_[ka], lc_[kh]))
        msa.append(np.median(size_[ka])); msh.append(np.median(size_[kh])); mca.append(np.median(cm_[ka])); mch.append(np.median(cm_[kh]))
    row["matched_PRs_per_group"] = m
    if m == 0: return row, bal
    ind = s.groupby("rc").indices
    nr = len(ind); diffs = []
    for _ in range(A.boot):
        r = rngG.integers(0, nr, nr)
        parts = [ind[i] for i in r]
        idx = np.concatenate(parts)
        copy = np.repeat(np.arange(nr), [len(p) for p in parts])
        km, mm = keep_(copy * 16 + sq[idx] * 4 + cb[idx], ag[idx])
        if mm == 0: continue
        ka, kh = km & ag[idx], km & ~ag[idx]
        diffs.append(R_[idx][ka].mean() - R_[idx][kh].mean())
    if m >= A.min_matched:
        lo, hi, status = interval(diffs, A.boot, row["repos_contributing"])
        dd_ = np.array(ra) - np.array(rh)
        row.update(mean_R_agent=round(float(np.mean(ra)), 2), mean_R_human=round(float(np.mean(rh)), 2),
                   diff_agent_minus_human=round(float(np.mean(ra) - np.mean(rh)), 3), CI_low=lo, CI_high=hi,
                   draw_range_low=round(float(np.percentile(dd_, 2.5)), 3), draw_range_high=round(float(np.percentile(dd_, 97.5)), 3),
                   valid_replicates=len(diffs), bootstrap_replicates=A.boot, enough_matched="yes", ci_status=status)
    bal.append(dict(language=lang_, stage="after matching", agent_PRs=m, human_PRs=m,
                    agent_median_size=round(float(np.mean(msa)), 1), human_median_size=round(float(np.mean(msh)), 1),
                    agent_median_commits=round(float(np.mean(mca)), 1), human_median_commits=round(float(np.mean(mch)), 1),
                    SMD_log_size=round(float(np.mean(ss)), 3), SMD_log_commits=round(float(np.mean(sc)), 3),
                    mean_abs_SMD_log_size=round(float(np.nanmean(np.abs(ss))), 3), p95_abs_SMD_log_size=round(float(np.nanpercentile(np.abs(ss), 95)), 3),
                    mean_abs_SMD_log_commits=round(float(np.nanmean(np.abs(sc))), 3), p95_abs_SMD_log_commits=round(float(np.nanpercentile(np.abs(sc), 95)), 3)))
    return row, bal


MG, BG = [], []
if SIZE_OK:
    wG = pr[pr["size"].notna()].copy()
    wG["agent"] = wG["group"].eq("Agent")
    wG["sq"] = wG.groupby("language")["size"].transform(lambda s: pd.qcut(s.rank(method="first"), 4, labels=False)).astype(int)
    wG["cb"] = np.select([wG.commits <= 1, wG.commits == 2, wG.commits <= 4], [0, 1, 2], 3)
    wG["ls"] = np.log1p(wG["size"]); wG["lc"] = np.log(wG.commits.clip(lower=1))
    print("matched comparison G: PRs with size", len(wG), "of", len(pr), flush=True)
    for lang_ in LANGS + ["All languages"]:
        sub_ = wG if lang_ == "All languages" else wG[wG.language == lang_]
        r_, b_ = matched(sub_, lang_)
        MG.append(r_)
        if b_: BG.append(pd.DataFrame(b_))
Gt = pd.DataFrame(MG)
for c_ in ("valid_replicates", "bootstrap_replicates"):
    if c_ in Gt: Gt[c_] = Gt[c_].astype("Int64")
Gbt = pd.concat(BG, ignore_index=True) if BG else pd.DataFrame()
Gt.to_csv(P("rq3_G_matched.csv"), index=False); Gbt.to_csv(P("rq3_G_balance.csv"), index=False)


# ---------------------------------------------------------------- sensitivity: leave out 'partial' PRs (some of their commits failed)
S = []
for lang in LANGS:
    da, dh = sel(pr, lang, "Agent"), sel(pr, lang, "Human")
    if len(da) < 2 or len(dh) < 2: continue
    fa, fh = da[da.status == "ok"], dh[dh.status == "ok"]
    S.append(dict(language=lang, PRs_agent=len(da), PRs_human=len(dh), partial_agent=int((da.status == "partial").sum()), partial_human=int((dh.status == "partial").sum()),
                  difference_all=round(diff(da, dh), 3), difference_ok_only=round(diff(fa, fh), 3) if len(fa) and len(fh) else None))
pd.DataFrame(S).to_csv(P("rq3_sensitivity_no_partial.csv"), index=False)

# ---------------------------------------------------------------- HTML page with all tables
CSS = ("body{font-family:Georgia,serif;margin:24px;color:#111}h2{margin-top:32px}table{border-collapse:collapse;font-size:13px;margin-bottom:12px}"
       "th{background:#000;color:#fff;padding:5px 10px}td{padding:2px 10px}tr:nth-child(even) td{background:#eee}td.n,th.n{text-align:right}td.d{border-left:2px solid #888}")
h = ['<!doctype html><meta charset="utf-8"><title>RQ3 refactoring operations</title><style>' + CSS + "</style>"]
h.append("<h2>Analysis A: top 10 refactoring operations</h2>")
for lang in LANGS:
    hu, ag = A_tab[(lang, "Human")], A_tab[(lang, "Agent")]
    h.append(f"<h3>{html.escape(lang)}</h3><table><tr><th></th><th colspan=2>Human PRs ({len(sel(pr, lang, 'Human')):,})</th><th colspan=2>Agent PRs ({len(sel(pr, lang, 'Agent')):,})</th></tr>"
             "<tr><th>Rank</th><th>Operation</th><th class=n>Count</th><th>Operation</th><th class=n>Count</th></tr>")
    for i in range(10):
        l = hu[0][i] if i < len(hu[0]) else ("", ""); r = ag[0][i] if i < len(ag[0]) else ("", "")
        f = lambda v: f"{v:,}" if v != "" else ""
        h.append(f"<tr><td>{i + 1}</td><td>{html.escape(l[0])}</td><td class=n>{f(l[1])}</td><td class=d>{html.escape(r[0])}</td><td class=n>{f(r[1])}</td></tr>")
    h.append(f"<tr><td></td><td>Others</td><td class=n>{hu[1]:,}</td><td class=d>Others</td><td class=n>{ag[1]:,}</td></tr></table>")


def table(df, title, note=""):
    t = [f"<h2>{title}</h2>" + (f"<p>{note}</p>" if note else "") + "<table><tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in df.columns) + "</tr>"]
    for r in df.itertuples(index=False):
        t.append("<tr>" + "".join(f"<td class=n>{'' if (v is None or (isinstance(v, float) and v != v)) else (f'{v:,}' if isinstance(v, (int, np.integer)) else v)}</td>" for v in r) + "</tr>")
    return "".join(t) + "</table>"


h.append(table(Bt, "Analysis B: refactorings per PR and per commit", "Includes only PRs with at least one detected refactoring (n_ref > 0)."))
h.append(table(B3t, "Analysis B3: shared repositories and adjusted comparison", "Difference = Agent minus Human, refactorings per PR. Regression: log(1+R) on Agent with repository fixed effects; ratio = exp(coefficient)."))
h.append(table(Ct, "Analysis C: uncertainty and outlier sensitivity", "Differences are refactorings per PR, Agent minus Human. Groups under 100 PRs use leave-one-out instead of the top-1% cut."))
h.append(table(Dt, "Analysis D: volume (R) and refactoring-type diversity (D = number of distinct refactoring types) per PR", "Diversity partly reflects volume: a PR cannot contain more distinct types than refactorings."))
h.append(table(E1t, "Analysis E1: repository overlap", "Repositories that contain only Agent PRs, only Human PRs, or both, per language."))
h.append(table(E2t, "Analysis E2: PR size by group", "Size = lines added + deleted (GitHub). Spearman = rank correlation of refactorings per PR with size / with commits."))
if len(E3t): h.append(table(E3t, "Analysis E3: refactorings per PR within PR-size quartiles", "Quartiles of PR size within each language; difference = mean R Agent minus Human inside each quartile."))
if len(Ft): h.append(table(Ft, "Analysis F: stratified comparison by language and PR size (supplementary)", "Strata = language x PR-size quartile; in each stratum as many Agent PRs as Human PRs are drawn at random (1,000 draws). Difference = mean refactorings per PR, Agent minus Human. CI_low / CI_high: 95% interval from a bootstrap that resamples repositories; draw_range_*: spread over the balanced draws only (sensitivity to which Agent PRs are drawn)."))
if len(Gt): h.append(table(Gt, "Analysis G: matched comparison (rule 14)", "Repositories that contain both groups; PRs matched on repository x PR-size quartile x commit bin (1, 2, 3-4, 5+); equal numbers of Agent and Human PRs drawn at random (1,000 draws); interval from 5,000 repository bootstrap resamples. enough_matched = yes when there are at least 20 matched PRs per group; rows marked no show only counts (no means, difference or interval). CI_low / CI_high: repository bootstrap (matching repeated inside every resample); draw_range_*: spread over the balanced draws only. An interval is withheld when fewer than 5 repositories contribute, fewer than 90% of the replicates are valid, or the bootstrap distribution is degenerate (ci_status says which)."))
if len(Gbt): h.append(table(Gbt, "Analysis G: balance before and after matching", "SMD = standardized mean difference of log PR size and log commits (Agent minus Human); values near 0 mean balanced; after matching, SMD_* and the medians are averaged over the 1,000 draws. mean_abs_SMD_* = mean of the absolute SMD over the draws; p95_abs_SMD_* = 95th percentile of the absolute SMD over the draws (absolute SMD below 0.10 indicates good balance)."))
open(P("rq3_tables.html"), "w", encoding="utf-8").write("\n".join(h))

print("\nB table:\n" + Bt.to_string(index=False))
print("\nC table:\n" + Ct.to_string(index=False))
print("\nD table:\n" + Dt[["language", "Agent_mean_R", "Human_mean_R", "Agent_mean_D", "Human_mean_D", "diff_R_agent_minus_human", "diff_D_agent_minus_human"]].to_string(index=False))
print("\nB3:\n" + B3t[["language", "shared_repos", "PRs_agent_in_shared", "PRs_human_in_shared", "diff_shared_repos"]].to_string(index=False))
print("\nE1 repository overlap:\n" + E1t.to_string(index=False))
print("\nE2 PR size:\n" + E2t.to_string(index=False))
if len(E3t): print("\nE3 size strata:\n" + E3t.to_string(index=False))
if len(Ft): print("\nF balanced comparison:\n" + Ft.to_string(index=False))
print("\nwritten to", os.path.abspath(A.out), ": rq3_pr_counts.csv rq3_A_top10.csv rq3_B_table.csv rq3_B3_adjusted.csv rq3_C_table.csv rq3_D_table.csv rq3_E1_repo_overlap.csv rq3_E2_size.csv rq3_E3_size_strata.csv rq3_F_balanced.csv rq3_sensitivity_no_partial.csv rq3_tables.html")
