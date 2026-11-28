"""Per-language refactoring report from the snapshot database: for every language and group (Agent / Human / All), the analysed PRs, their commits and refactorings,
and the 10 most frequent refactoring types. Only analysed PRs (status ok, every measurement commit loaded) are used.
  python3 lang_report.py --db pipeline/data/refminer_v3.db --out lang_report.csv"""
import argparse, csv, sqlite3
ap = argparse.ArgumentParser(); ap.add_argument('--db', required=True); ap.add_argument('--out', required=True); ap.add_argument('--top', type=int, default=10); a = ap.parse_args()
con = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
GROUPS = {'Agent': "p.label = 'pure_agent'", 'Human': "p.label = 'pure_human'", 'All': "p.label IN ('pure_agent','pure_human')"}
langs = [r[0] for r in con.execute("SELECT language FROM pull_requests WHERE selected=1 AND analysed=1 GROUP BY language ORDER BY COUNT(*) DESC")]
rows = []
for lang in langs + ['ALL LANGUAGES']:
    for g, cond in GROUPS.items():
        lc = '' if lang == 'ALL LANGUAGES' else ' AND p.language = ?'
        par = () if lang == 'ALL LANGUAGES' else (lang,)
        base = f"FROM pull_requests p WHERE p.selected=1 AND p.analysed=1 AND {cond}{lc}"
        n_pr = con.execute(f"SELECT COUNT(*) {base}", par).fetchone()[0]
        if not n_pr: continue
        n_c = con.execute(f"SELECT COUNT(*) FROM commits c JOIN pull_requests p USING(pr_id) WHERE p.selected=1 AND p.analysed=1 AND {cond}{lc}", par).fetchone()[0]
        n_r = con.execute(f"SELECT COUNT(*) FROM refactorings r JOIN pull_requests p USING(pr_id) WHERE p.selected=1 AND p.analysed=1 AND {cond}{lc}", par).fetchone()[0]
        n_pr_ref = con.execute(f"SELECT COUNT(DISTINCT r.pr_id) FROM refactorings r JOIN pull_requests p USING(pr_id) WHERE p.selected=1 AND p.analysed=1 AND {cond}{lc}", par).fetchone()[0]
        top = con.execute(f"SELECT r.type, COUNT(*) n, COUNT(DISTINCT r.pr_id) FROM refactorings r JOIN pull_requests p USING(pr_id) WHERE p.selected=1 AND p.analysed=1 AND {cond}{lc} GROUP BY r.type ORDER BY n DESC, r.type LIMIT {a.top}", par).fetchall()
        for i, (t, n, prs) in enumerate(top or [(None, 0, 0)], 1):
            rows.append([lang, g, n_pr, n_c, n_r, n_pr_ref, i, t, n, prs, round(100.0 * n / n_r, 1) if n_r else 0])
head = ['language', 'group', 'analysed_prs', 'analysed_commits', 'total_refactorings', 'prs_with_refactoring', 'rank', 'refactoring_type', 'count', 'prs_with_type', 'pct_of_refactorings']
with open(a.out, 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(head); w.writerows(rows)
print(f'{len(rows)} rows -> {a.out}')
last = None
for r in rows:
    if r[1] != 'All': continue
    if r[0] != last:
        print(f'\n== {r[0]}: {r[2]:,} PRs | {r[3]:,} commits | {r[4]:,} refactorings'); last = r[0]
    print(f'  {r[6]:>2}. {r[7]}: {r[8]:,} ({r[10]}%)')
