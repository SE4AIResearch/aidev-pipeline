"""Independent check of Tables 9-12: recomputes every cell with pandas from the classification file, runs/commits of the
database (read-only) and the selection rule, then compares with the CSVs written by build_tables_v5.py.
  python3 verify_tables_9_12.py --labels ~/labels_v4_work/v3_classified_merge.csv --db ~/aidev-v3-pipeline/data/refminer_v3.db --tables-dir ~/labels_v4_work/tables_v5_final
"""
import argparse, csv, glob, sqlite3, sys
import pandas as pd

LANGS = ['Java', 'Kotlin', 'Python', 'TypeScript', 'JavaScript', 'C', 'C++']
ap = argparse.ArgumentParser()
ap.add_argument('--labels', required=True); ap.add_argument('--db', required=True); ap.add_argument('--tables-dir', required=True)
a = ap.parse_args()
FAILS = []; CELLS = [0]

lab = pd.read_csv(a.labels, encoding='utf-8-sig', dtype={'pr_id': 'int64'},
                  usecols=lambda c: c in ('pr_id', 'github_url', 'category', 'merge_status', 'evidence_source', 'completeness'))
con = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
pr = pd.read_sql_query('SELECT pr_id, language, selected AS sel_db FROM pull_requests', con)
runs = pd.read_sql_query('SELECT pr_id, status FROM runs', con)
com = pd.read_sql_query('SELECT pr_id, COUNT(*) AS nc, SUM(n_refactorings) AS nref, SUM(n_refactorings > 0) AS cw FROM commits GROUP BY pr_id', con)
con.close()
df = lab.merge(pr, on='pr_id', how='left').merge(runs.drop_duplicates('pr_id'), on='pr_id', how='left').merge(com, on='pr_id', how='left')
df['repo'] = df.github_url.str.extract(r'github\.com/([^/]+/[^/]+)/pull/')[0]
df['merged'] = df.merge_status.astype(str).str.lower().eq('merged')
agent_ok = (df.category == 'agent') & (df.evidence_source == 'github_graphql') & (df.completeness == 'complete')
df['grp'] = None; df.loc[agent_ok, 'grp'] = 'agent'; df.loc[df.category == 'human', 'grp'] = 'human'
df['selected'] = df.grp.notna() & df.language.isin(LANGS)

print('SANITY')
print(f'  selected recomputed {int(df.selected.sum()):,} | selected=1 flags in database {int((df.sel_db == 1).sum()):,} | '
      f'{"IDENTICAL" if set(df[df.selected].pr_id) == set(df[df.sel_db == 1].pr_id) else "DIFFERENT"}')
if set(df[df.selected].pr_id) != set(df[df.sel_db == 1].pr_id): FAILS.append('selection differs from the selected=1 flags')
ok_no_commits = df[df.selected & (df.status == 'ok') & df.nc.isna()]
print(f'  selected PRs with status ok but no commit rows (unreadable result file etc.): {len(ok_no_commits)}  ids: {list(ok_no_commits.pr_id)[:10]}')
print(f'  commit rows belonging to PRs that are not selected (should not be counted): {int(df[~df.selected].nc.sum() or 0):,} commits')

an = df[df.selected & (df.status == 'ok') & df.nc.notna()].copy()    # analysed = selected, ok, has commit rows

def load(n):
    f = glob.glob(f'{a.tables_dir}/table_{n:02d}_*.csv')
    if len(f) != 1: FAILS.append(f'table {n}: file not found'); return None
    return list(csv.reader(open(f[0], encoding='utf-8')))[1:]

def num(x):
    try: return float(x)
    except Exception: return None

def compare(n, exp, tols, ordered=True):
    """exp rows: [label, v1, ...]; tols[j] = tolerance for column j (1-based); None value = not compared."""
    act = load(n)
    if act is None: return
    bad = 0
    if ordered and [r[0] for r in act] != [r[0] for r in exp]:
        FAILS.append(f'table {n}: row labels/order differ. expected {[r[0] for r in exp]} got {[r[0] for r in act]}'); return
    if not ordered and sorted(r[0] for r in act) != sorted(r[0] for r in exp):
        FAILS.append(f'table {n}: row labels differ. expected {sorted(r[0] for r in exp)} got {sorted(r[0] for r in act)}'); return
    amap = {r[0]: r for r in act}
    for e in exp:
        r = amap[e[0]]
        for j, v in enumerate(e[1:], start=1):
            got = num(r[j]) if j < len(r) else None
            if v is None:
                CELLS[0] += 1
                if got is not None: bad += 1; FAILS.append(f'table {n} row "{e[0]}" col {j}: expected empty, table says {r[j]}')
                continue
            CELLS[0] += 1
            if got is None or abs(got - v) > tols[j - 1]:
                bad += 1; FAILS.append(f'table {n} row "{e[0]}" col {j}: expected {v}, table says {r[j] if j < len(r) else "missing"}')
    print(f'  table {n}: {"PASS" if not bad else "FAIL"}  ({len(exp)} rows)')

def pct(s):  return 100.0 * float((s.nref > 0).sum()) / len(s) if len(s) else None
def mean(s): return float(s.nref.sum()) / len(s) if len(s) else None

# ---- Table 9
def t9():
    s = df[df.selected]; rows = []
    for l in LANGS:
        t = s[s.language == l]
        if len(t): rows.append([l, int((t.grp == 'agent').sum()), int((t.grp == 'human').sum()), len(t), t.repo.nunique()])
    rows.append(['Total', int((s.grp == 'agent').sum()), int((s.grp == 'human').sum()), len(s), s.repo.nunique()])
    compare(9, rows, [0, 0, 0, 0], ordered=False)

# ---- Tables 10 / 11
def rm_table(n, g, name):
    s = df[df.selected & (df.grp == g)]; a_ = an[an.grp == g]
    notan = s[~s.pr_id.isin(a_.pr_id)]
    rows = [['Selected for RM (Table 9)', len(s), s.repo.nunique(), None, None],
            ['Not analysed (no RM results)', -len(notan), notan.repo.nunique(), None, None]]
    def line(label, t): return [label, len(t), t.repo.nunique(), pct(t), mean(t)]
    rows.append(line(f'Analysed {name} PRs', a_))
    rows.append(line('Merged', a_[a_.merged])); rows.append(line('Unmerged', a_[~a_.merged]))
    for l in LANGS: rows.append(line(l, a_[a_.language == l]))
    rows.append(['All commits (mean per commit)', int(a_.nc.sum()), a_.repo.nunique(),
                 100.0 * float(a_.cw.sum()) / float(a_.nc.sum()), float(a_.nref.sum()) / float(a_.nc.sum())])
    rows = [[r[0], r[1], r[2], r[3], r[4]] for r in rows]
    # languages/merge with no analysed PRs come out empty in the table: SQL prints the count 0 and empty %, mean
    compare(n, rows, [0, 0, 0.0501, 0.0051])

# ---- Table 12
def t12():
    A = an[an.grp == 'agent']; H = an[an.grp == 'human']
    def row(label, a_, h_):
        ap_, hp_ = pct(a_), pct(h_)
        gap = (ap_ - hp_) if (ap_ is not None and hp_ is not None) else None
        return [label, len(a_), len(h_), a_.repo.nunique(), h_.repo.nunique(), ap_, hp_, gap, mean(a_), mean(h_)]
    rows = [row('All PRs', A, H), row('Merged', A[A.merged], H[H.merged]), row('Unmerged', A[~A.merged], H[~H.merged])]
    for l in LANGS:
        if (A.language == l).any() or (H.language == l).any(): rows.append(row(l, A[A.language == l], H[H.language == l]))   # the SQL omits a language nobody was analysed in
    rows.append(['All commits', int(A.nc.sum()), int(H.nc.sum()), A.repo.nunique(), H.repo.nunique(),
                 100.0 * float(A.cw.sum()) / float(A.nc.sum()), 100.0 * float(H.cw.sum()) / float(H.nc.sum()),
                 100.0 * float(A.cw.sum()) / float(A.nc.sum()) - 100.0 * float(H.cw.sum()) / float(H.nc.sum()),
                 float(A.nref.sum()) / float(A.nc.sum()), float(H.nref.sum()) / float(H.nc.sum())])
    compare(12, rows, [0, 0, 0, 0, 0.0501, 0.0501, 0.1501, 0.0051, 0.0051])

print('\nTABLES')
t9(); rm_table(10, 'human', 'human'); rm_table(11, 'agent', 'agent'); t12()
print(f'\nCells compared: {CELLS[0]:,}')
if FAILS:
    print('FAILED:'); [print('  -', f) for f in FAILS[:40]]; sys.exit(1)
print('ALL PASS: every cell of Tables 9-12 matches an independent recomputation')
