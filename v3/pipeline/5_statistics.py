"""Step 5: summary statistics and tests for v3 (pure agent versus pure human). CSV files go to data/stats/.

Unit of analysis: one pull request that RefactoringMiner analysed (status ok).
Tests: Mann-Whitney U on refactorings per PR (two-sided), Cliff's delta as effect size, and a chi-square test on the share of
PRs with at least one refactoring.  Needs scipy for the tests (pip install scipy); tables work without it.
"""
import csv
import statistics
from common import DATA, connect

try:
    from scipy import stats as sp
except Exception:                    # scipy missing: tables only
    sp = None

OUTLIER = 500   # a single PR with more refactorings than this is also reported without it


def med(xs): return round(statistics.median(xs), 2) if xs else None
def avg(xs): return round(sum(xs) / len(xs), 2) if xs else None


def cliffs_delta(a, b):
    """P(a > b) - P(a < b) via ranks, O(n log n)."""
    if not a or not b:
        return None
    r = sp.rankdata(list(a) + list(b))
    u = sum(r[:len(a)]) - len(a) * (len(a) + 1) / 2
    return round(2 * u / (len(a) * len(b)) - 1, 3)


def p_str(p): return "<0.001" if p < 0.001 else f"{p:.3f}"


def write(out, key, title, cols, rows):
    with open(out / f"{key}.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(cols); w.writerows(rows)
    print(f"\n== {title} ==")
    print("  ".join(f"{c:>14s}" for c in cols))
    for r in rows:
        print("  ".join(f"{str(v):>14s}" for v in r))


def compare(xs, ys):
    """Return (mw_p, delta, chi_p) for agent xs vs human ys."""
    if sp is None or len(xs) < 5 or len(ys) < 5:
        return None, None, None
    p = sp.mannwhitneyu(xs, ys, alternative="two-sided").pvalue
    tab = [[sum(v > 0 for v in xs), sum(v == 0 for v in xs)], [sum(v > 0 for v in ys), sum(v == 0 for v in ys)]]
    chi = sp.chi2_contingency(tab)[1] if min(map(min, tab)) >= 0 and all(sum(r) for r in tab) and all(sum(c) for c in zip(*tab)) else None
    return p_str(p), cliffs_delta(xs, ys), p_str(chi) if chi is not None else None


def main():
    con = connect()
    out = DATA / "stats"; out.mkdir(exist_ok=True)
    prs = [dict(r) for r in con.execute("SELECT * FROM v_pr_summary WHERE status='ok'")]
    if not prs:
        print("No analysed PRs yet. Run steps 3 and 4 first."); return
    n = lambda lab, f=lambda r: True: [r["n_refactorings"] for r in prs if r["label"] == lab and f(r)]

    rows = [tuple(r) for r in con.execute("SELECT label, COALESCE(agent,'(human table)') g, status, COUNT(*) FROM v_pr_summary GROUP BY 1,2,3 ORDER BY 1,2,3")]
    write(out, "01_run_status", "Runs by outcome", ["label", "agent_table", "status", "prs"], rows)

    rows = []
    for lab in ("pure_agent", "pure_human"):
        xs = n(lab); kept = [x for x in xs if x <= OUTLIER]
        rows.append((lab, len(xs), sum(xs), med(xs), avg(xs), avg(kept), len(xs) - len(kept), round(100 * sum(x > 0 for x in xs) / max(1, len(xs)), 1)))
    write(out, "02_by_label", f"Per PR (mean_no_outlier drops PRs above {OUTLIER})",
          ["label", "prs", "refactorings", "median", "mean", "mean_no_outlier", "outliers", "pct_with_ref"], rows)

    humans = n("pure_human")
    rows = []
    for ag in sorted({r["agent"] for r in prs if r["label"] == "pure_agent" and r["agent"]}):
        xs = n("pure_agent", lambda r, ag=ag: r["agent"] == ag)
        mw, d, chi = compare(xs, humans)
        rows.append((ag, len(xs), med(xs), avg(xs), round(100 * sum(x > 0 for x in xs) / len(xs), 1), mw, d, chi))
    mw, d, chi = compare(n("pure_agent"), humans)
    rows.append(("ALL AGENTS", len(n("pure_agent")), med(n("pure_agent")), avg(n("pure_agent")),
                 round(100 * sum(x > 0 for x in n("pure_agent")) / max(1, len(n("pure_agent"))), 1), mw, d, chi))
    write(out, "03_agent_vs_human", "Each agent versus pure human (p = Mann-Whitney, delta = Cliff's delta, chi = share with refactoring)",
          ["agent", "prs", "median", "mean", "pct_with_ref", "mw_p", "cliffs_delta", "chi2_p"], rows)

    rows = []
    for lang in sorted({r["language"] for r in prs if r["language"]}):
        xs, ys = n("pure_agent", lambda r, l=lang: r["language"] == l), n("pure_human", lambda r, l=lang: r["language"] == l)
        mw, d, chi = compare(xs, ys)
        rows.append((lang, len(xs), med(xs), avg(xs), len(ys), med(ys), avg(ys), mw, d, chi))
    write(out, "04_by_language", "Pure agent versus pure human per repository language",
          ["language", "agent_prs", "agent_med", "agent_mean", "human_prs", "human_med", "human_mean", "mw_p", "cliffs_delta", "chi2_p"], rows)

    rows = [tuple(r) for r in con.execute("""SELECT type, SUM(label='pure_agent') agent, SUM(label='pure_human') human, COUNT(*) total
        FROM v_refactorings GROUP BY type ORDER BY total DESC LIMIT 25""")]
    na, nh = max(1, len(n("pure_agent"))), max(1, len(humans))
    rows = [(t, a, h, tot, round(1000 * a / na, 1), round(1000 * h / nh, 1)) for t, a, h, tot in rows]
    write(out, "05_top_types", "Most common refactoring types (per 1000 PRs of each label)",
          ["type", "agent", "human", "total", "agent_per_1000_prs", "human_per_1000_prs"], rows)

    rows = []
    for name, f in (("lenient (all pure agent)", lambda r: True), ("strict (no human co-author trailer)", lambda r: r["human_cotrailer"] == 0)):
        xs = n("pure_agent", f); mw, d, chi = compare(xs, humans)
        rows.append((name, len(xs), med(xs), avg(xs), round(100 * sum(x > 0 for x in xs) / max(1, len(xs)), 1), mw, d, chi))
    write(out, "06_strict_vs_lenient", "Does the co-author trailer rule change the result?",
          ["agent_definition", "prs", "median", "mean", "pct_with_ref", "mw_p", "cliffs_delta", "chi2_p"], rows)
    print(f"\nCSV files written to {out}" + ("" if sp else "   (scipy not installed: tests left blank, pip install scipy)"))


if __name__ == "__main__":
    main()
