#!/usr/bin/env python3
"""RQ3 - how do the refactoring operations of AI coding agents differ from those of humans? One script, analyses A-F.

Population: PRs analysed by RefactoringMiner (status ok/partial), Agent (pure_agent) or Human (pure_human), in seven languages
(Java, Kotlin, Python, TypeScript, JavaScript, C, C++; the PR's repository language). PRs with zero detected refactorings are
included; PRs whose RefactoringMiner analysis failed (errors, pending) are not in the database as analysed and are never counted as zero.
Per PR:  R_i = number of detected refactoring operations (rows of table refactorings);  D_i = number of distinct refactoring types;
         commits_i = successfully analysed commits (rows of table commits).

  A  top 10 refactoring operations per language and group (+ 'Others'), Human PRs | Agent PRs
  B1 refactorings per PR: mean, median, IQR, % of PRs with at least one refactoring
  B2 refactorings per commit = total detected refactorings / total successfully analysed commits (pooled, per group and language)
  B3 matched/adjusted comparison: (a) only repositories that contain both Agent and Human PRs; (b) regression of log(1+R_i) on
     Agent (repository fixed effects, commits per PR, PR size and creation year when available), standard errors clustered by repository
  C  uncertainty and outliers, difference = mean R_i Agent minus Human:
     C1 95% bootstrap CI (5,000 resamples, repositories resampled with replacement independently within each author group)
     C2 top 1% of PRs by refactoring count removed within each language and group (groups under 100 PRs: leave-one-out range instead)
     C3 counts capped at the 99th percentile (winsorization)
  E  repository overlap and PR size (confounding): E1 repositories with Agent-only / Human-only / both groups; E2 PR size (lines added+deleted,
     changed files) by group and its rank correlation with R; E3 Agent-Human difference in R within PR-size quartiles
  F  balanced comparison (stratified sampling): strata = language x PR-size quartile; in every stratum as many Agent PRs as there are Human PRs
     are drawn at random (without replacement) and the Human PRs are resampled with replacement, 1,000 times; reports mean R per group, the
     difference (Agent minus Human) with a 95% interval over the draws, and the share of PRs with a refactoring
  D  bundling claim: D1 volume = R_i; D2 diversity = D_i (distinct types per PR); both by language and group, with bootstrap CI of the difference

Run (from ~/aidev-v6):   python3 rq3_run_all.py
Options: --db pipeline/data/refminer_v3.db   --v3 /home/vsanghra/aidev/v3/   --out .   --boot 5000   --seed 42
Outputs (in --out): rq3_pr_counts.csv, rq3_A_top10.csv, rq3_B_table.csv, rq3_B3_adjusted.csv, rq3_C_table.csv, rq3_D_table.csv, rq3_E1_repo_overlap.csv, rq3_E2_size.csv, rq3_E3_size_strata.csv, rq3_F_balanced.csv,
                    rq3_sensitivity_no_partial.csv, rq3_tables.html (all tables on one page)
"""
import argparse, csv, html, math, os, sqlite3, sys
import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--db", default="pipeline/data/refminer_v3.db")
ap.add_argument("--v3", default=os.environ.get("AIDEV_V3", "/home/vsanghra/aidev/v3/"))
ap.add_argument("--out", default=".")
ap.add_argument("--size-dirs", default="~/aidev-v6/rq4/rq4_fetch,~/aidev-v6/rq3/rq3_size", help="folders with fetched PR size (additions, deletions, changed_files, commits)")
ap.add_argument("--boot", type=int, default=5000)
ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--strata-draws", type=int, default=1000, help="random draws for the balanced (stratified) comparison F")
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
P = lambda n: os.path.join(A.out, n)
LANGS = ["Java", "Kotlin", "Python", "TypeScript", "JavaScript", "C", "C++"]
GROUP = {"pure_agent": "Agent", "pure_human": "Human"}
RNG = np.random.default_rng(A.seed)

# ---------------------------------------------------------------- population and per-PR counts
con = sqlite3.connect(A.db)
pr = pd.read_sql_query("""SELECT pr_id,label,agent,repo,pr_number,language,created_at,status,n_commits,n_ref FROM pull_requests
    WHERE selected=1 AND analysed=1 AND status IN ('ok','partial') AND label IN ('pure_agent','pure_human') ORDER BY pr_id""", con)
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
                      pct_PRs_with_refactoring=round(100 * (R > 0).mean(), 1) if len(d) else None, refactorings=int(R.sum()), commits=int(d.commits.sum()),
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
        row[grp + "_mean_D_among_PRs_with_refactoring"] = round(w.D.mean(), 2) if len(w) else None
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

# ---------------------------------------------------------------- F: balanced comparison by stratified sampling
# The two groups differ a lot in size (Agent PRs far outnumber Human PRs, and they differ in PR size). Strata = language x PR-size quartile
# (quartiles within each language). In every stratum the same number of Agent PRs as Human PRs is drawn at random, so both groups have
# the same language and size mix; the Human PRs are resampled with replacement, so the interval covers the uncertainty of both groups.
rngF = np.random.default_rng(A.seed + 1)


def balanced(w):
    cells = []
    for _, x in w.groupby(["language", "bin"], observed=True):
        ra, rh = x.loc[x.group == "Agent", "R"].to_numpy(), x.loc[x.group == "Human", "R"].to_numpy()
        if len(rh) and len(ra) >= len(rh): cells.append((ra, rh))
    nH = sum(len(rh) for _, rh in cells)
    if not nH: return None
    out = np.zeros((A.strata_draws, 5))
    for t in range(A.strata_draws):
        sa = sh = ca = ch = 0.0
        for ra, rh in cells:
            k = len(rh); a_ = ra[rngF.choice(len(ra), k, replace=False)]; h_ = rh[rngF.integers(0, k, k)]
            sa += a_.sum(); sh += h_.sum(); ca += (a_ > 0).sum(); ch += (h_ > 0).sum()
        out[t] = (sa / nH, sh / nH, sa / nH - sh / nH, 100 * ca / nH, 100 * ch / nH)
    return dict(strata_used=len(cells), human_PRs_used=nH, agent_PRs_available=sum(len(ra) for ra, _ in cells), draws=A.strata_draws,
                mean_R_agent=round(out[:, 0].mean(), 2), mean_R_human=round(out[:, 1].mean(), 2),
                diff_agent_minus_human=round(out[:, 2].mean(), 3), CI_low=round(np.percentile(out[:, 2], 2.5), 3), CI_high=round(np.percentile(out[:, 2], 97.5), 3),
                pct_PRs_with_refactoring_agent=round(out[:, 3].mean(), 1), pct_PRs_with_refactoring_human=round(out[:, 4].mean(), 1))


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
Ft.to_csv(P("rq3_F_balanced.csv"), index=False)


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


h.append(table(Bt, "Analysis B: refactorings per PR and per commit", "Includes all successfully analysed PRs, also those with zero detected refactorings."))
h.append(table(B3t, "Analysis B3: shared repositories and adjusted comparison", "Difference = Agent minus Human, refactorings per PR. Regression: log(1+R) on Agent with repository fixed effects; ratio = exp(coefficient)."))
h.append(table(Ct, "Analysis C: uncertainty and outlier sensitivity", "Differences are refactorings per PR, Agent minus Human. Groups under 100 PRs use leave-one-out instead of the top-1% cut."))
h.append(table(Dt, "Analysis D: volume (R) and diversity (D = distinct types) per PR"))
h.append(table(E1t, "Analysis E1: repository overlap", "Repositories that contain only Agent PRs, only Human PRs, or both, per language."))
h.append(table(E2t, "Analysis E2: PR size by group", "Size = lines added + deleted (GitHub). Spearman = rank correlation of refactorings per PR with size / with commits."))
if len(E3t): h.append(table(E3t, "Analysis E3: refactorings per PR within PR-size quartiles", "Quartiles of PR size within each language; difference = mean R Agent minus Human inside each quartile."))
if len(Ft): h.append(table(Ft, "Analysis F: balanced comparison (stratified sampling)", "Strata = language x PR-size quartile; in each stratum as many Agent PRs as Human PRs are drawn at random (1,000 draws). Difference = mean refactorings per PR, Agent minus Human, with a 95% interval over the draws."))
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
