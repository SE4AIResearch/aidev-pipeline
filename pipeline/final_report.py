import sqlite3, csv, statistics as st, collections
from scipy.stats import mannwhitneyu, chi2_contingency

con = sqlite3.connect("data/refminer_v3.db")
prs = {r[0]: dict(label=r[1], lang=r[2], merge=r[3], agent=r[4], status=r[5]) for r in con.execute(
    "select p.pr_id,p.label,p.language,p.merge_status,p.agent,r.status from pull_requests p join runs r using(pr_id) where p.selected=1")}
refs = {(a, b): c for a, b, c in con.execute("select pr_id, sha, count(*) from refactorings group by 1,2")}
commits = collections.defaultdict(list)
for pid, sha in con.execute("select pr_id, sha from commits"):
    commits[pid].append(refs.get((pid, sha), 0))
ok = [p for p, v in prs.items() if v["status"] == "ok"]
analysed = [p for p in ok if p in commits]
aset = set(analysed)
unreadable = [p for p in ok if p not in aset]
LANGS = ["Java", "Kotlin", "Python", "TypeScript", "JavaScript", "C", "C++"]
AG, HU = "pure_agent", "pure_human"

def bucket(n):
    return "1" if n == 1 else "2-5" if n <= 5 else "6-20" if n <= 20 else "21-50" if n <= 50 else ">50"
def pick(label=None, lang=None, merge=None, bkt=None):
    return [p for p in analysed if (label is None or prs[p]["label"] == label) and (lang is None or prs[p]["lang"] == lang)
            and (merge is None or prs[p]["merge"] == merge) and (bkt is None or bucket(len(commits[p])) == bkt)]
def pv(ps): return [sum(commits[p]) for p in ps]
def cv(ps): return [x for p in ps for x in commits[p]]
def fp(p): return "n/a" if p is None else ("<0.001" if p < 0.001 else f"{p:.3f}")
def pc(v): return round(100 * sum(x > 0 for x in v) / len(v), 1) if v else "-"
def avg(v, d=2): return round(sum(v) / len(v), d) if v else "-"
def med(v): return st.median(v) if v else "-"
def tests(a, b):
    chi = mwp = dl = None
    if a and b:
        t = [[sum(x > 0 for x in a), sum(x == 0 for x in a)], [sum(x > 0 for x in b), sum(x == 0 for x in b)]]
        if all(sum(r) > 0 for r in t) and all(sum(c) > 0 for c in zip(*t)):
            chi = chi2_contingency(t)[1]
        try:
            r = mannwhitneyu(a, b, alternative="two-sided")
            if r.pvalue == r.pvalue:
                mwp = r.pvalue; dl = round(2 * r.statistic / (len(a) * len(b)) - 1, 3)
        except Exception:
            pass
    return fp(chi), fp(mwp), (dl if dl is not None else "n/a")
def row(name, a, b):
    small = " (small n)" if min(len(a), len(b)) < 20 else ""
    return [name + small, len(a), len(b), pc(a), pc(b), med(a), med(b), avg(a), avg(b)] + list(tests(a, b))
def cols(x, y, first="group"):
    return [first, f"{x} n", f"{y} n", f"{x} % with >=1", f"{y} % with >=1", f"{x} median", f"{y} median",
            f"{x} mean", f"{y} mean", "chi2 p", "Mann-Whitney p", f"Cliff delta ({x} vs {y})"]

md, n_tab = [], [0]
def table(title, head, rows, note=""):
    n_tab[0] += 1
    md.append(f"\n### Table {n_tab[0]}. {title}\n")
    if note: md.append(note + "\n")
    md.append("| " + " | ".join(head) + " |"); md.append("|" + "---|" * len(head))
    for r in rows: md.append("| " + " | ".join(str(x) for x in r) + " |")
    with open(f"stats_v3/table_{n_tab[0]:02d}.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(head); w.writerows(rows)

md.append(f"Selected PRs {len(prs)}; RM ok {len(ok)}; analysed {len(analysed)}; ok-but-unreadable result files excluded: {len(unreadable)} {unreadable}")

# 1 selection
rows = []
for lg in LANGS:
    a = sum(1 for v in prs.values() if v["label"] == AG and v["lang"] == lg)
    h = sum(1 for v in prs.values() if v["label"] == HU and v["lang"] == lg)
    rows.append([lg, a, h, a + h])
rows.append(["TOTAL", sum(r[1] for r in rows), sum(r[2] for r in rows), sum(r[3] for r in rows)])
table("Selected PRs (pure agent vs pure human, verified labels, RM languages)", ["language", "pure agent", "pure human", "total"], rows)

# 2 coverage
def cov(name, ps):
    c = collections.Counter(prs[p]["status"] for p in ps)
    an = sum(1 for p in ps if p in aset)
    unr = sum(1 for p in ps if prs[p]["status"] == "ok" and p not in aset)
    return [name, len(ps), an, round(100 * an / len(ps), 1), c["skipped"], round(100 * c["skipped"] / len(ps), 1), c["timeout"], c["error"], unr]
allp = list(prs)
rows = [cov("pure agent", [p for p in allp if prs[p]["label"] == AG]), cov("pure human", [p for p in allp if prs[p]["label"] == HU])]
rows += [cov(lg, [p for p in allp if prs[p]["lang"] == lg]) for lg in LANGS]
rows += [cov("merged", [p for p in allp if prs[p]["merge"] == "merged"]), cov("unmerged", [p for p in allp if prs[p]["merge"] == "unmerged"])]
table("RefactoringMiner coverage", ["group", "selected", "analysed", "% analysed", "skipped (>50 commits)", "% skipped", "timeout", "error", "unreadable file"], rows)

# 3,4 agent vs human overall + merge status
for lvl, fn in (("PR level", pv), ("Commit level", cv)):
    rows = [row("ALL", fn(pick(AG)), fn(pick(HU)))]
    for mg in ("merged", "unmerged"):
        rows.append(row(mg, fn(pick(AG, merge=mg)), fn(pick(HU, merge=mg))))
    note = "Refactorings per PR." if lvl == "PR level" else "Refactorings per commit. Commits are clustered inside PRs, so p-values are optimistic; use the PR-level table for inference."
    table(f"Agent vs human, {lvl}", cols("agent", "human"), rows, note)

# 5,6 per language
for lvl, fn in (("PR level", pv), ("Commit level", cv)):
    rows = [row(lg, fn(pick(AG, lg)), fn(pick(HU, lg))) for lg in LANGS]
    table(f"Agent vs human per language, {lvl}", cols("agent", "human", "language"), rows)

# 7 language x merge
rows = []
for lg in LANGS:
    for mg in ("merged", "unmerged"):
        rows.append(row(f"{lg} / {mg}", pv(pick(AG, lg, mg)), pv(pick(HU, lg, mg))))
table("Agent vs human per language and merge status, PR level", cols("agent", "human", "language / status"), rows)

# 8 merged vs unmerged within label
rows = []
for lab, nm in ((AG, "agent"), (HU, "human")):
    rows.append(row(f"{nm} / ALL", pv(pick(lab, merge="merged")), pv(pick(lab, merge="unmerged"))))
    for lg in LANGS:
        rows.append(row(f"{nm} / {lg}", pv(pick(lab, lg, "merged")), pv(pick(lab, lg, "unmerged"))))
table("Merged vs unmerged within each author type, PR level", cols("merged", "unmerged", "group"), rows)

# 9 size strata
rows = [row(f"{b} commits", pv(pick(AG, bkt=b)), pv(pick(HU, bkt=b))) for b in ("1", "2-5", "6-20", "21-50")]
table("Agent vs human controlling for PR size (number of commits), PR level", cols("agent", "human", "PR size"), rows,
      "Tests whether the agent-human gap is only a PR-size effect.")
rows = []
for lab, nm in ((AG, "agent"), (HU, "human")):
    for mg in ("merged", "unmerged"):
        for b in ("1", "2-5", "6-20", "21-50"):
            ps = pick(lab, merge=mg, bkt=b); v = pv(ps)
            rows.append([nm, mg, b, len(ps), pc(v), med(v), avg(v)])
table("Merge status controlling for PR size", ["author", "status", "PR size (commits)", "PRs", "% with >=1", "median", "mean"], rows)

# 10 per agent
g = collections.defaultdict(list)
for p in pick(AG): g[prs[p]["agent"]].append(p)
rows = []
for ag, ps in sorted(g.items(), key=lambda kv: -len(kv[1])):
    v, c = pv(ps), cv(ps)
    rows.append([ag, len(ps), pc(v), med(v), avg(v), len(c), pc(c), avg(c, 3)])
table("Per AI agent (pure agent PRs)", ["agent", "PRs", "% PRs with >=1", "median/PR", "mean/PR", "commits", "% commits with >=1", "mean/commit"], rows)

# 11 top types
tc = collections.defaultdict(dict)
for t, lab, n in con.execute("select r.type, p.label, count(*) from refactorings r join pull_requests p on p.pr_id=r.pr_id where p.selected=1 group by 1,2"):
    tc[t][lab] = n
ta = sum(d.get(AG, 0) for d in tc.values()); th = sum(d.get(HU, 0) for d in tc.values())
rows = []
for t, d in sorted(tc.items(), key=lambda kv: -(kv[1].get(AG, 0) + kv[1].get(HU, 0)))[:20]:
    rows.append([t, d.get(AG, 0), round(100 * d.get(AG, 0) / ta, 1), d.get(HU, 0), round(100 * d.get(HU, 0) / th, 1)])
table("Top 20 refactoring types", ["type", "agent count", "agent % of its refactorings", "human count", "human % of its refactorings"], rows)

open("stats_v3/final_tables.md", "w").write("\n".join(md))
print("\n".join(md))
