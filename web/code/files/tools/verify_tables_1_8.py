"""Independent check of Tables 1-8: recomputes every cell with pandas from the classification file and the ORIGINAL database
(opened read-only), then compares with the CSVs written by build_tables.py.
  python3 verify_tables_1_8.py --labels ~/labels_v4_work/v3_classified_merge.csv --db ~/aidev-v3-pipeline/data/refminer_v3.db --tables-dir ~/labels_v4_work/tables_v5
"""
import argparse, csv, glob, sqlite3, sys
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument('--labels', required=True); ap.add_argument('--db', required=True); ap.add_argument('--tables-dir', required=True)
a = ap.parse_args()
FAILS = []; CELLS = [0]

lab = pd.read_csv(a.labels, encoding='utf-8-sig', dtype={'pr_id': 'int64'},
                  usecols=lambda c: c in ('pr_id', 'github_url', 'category', 'merge_status', 'merge_source'))
con = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
pr = pd.read_sql_query('SELECT pr_id, repo AS repo_db, language, merge_source AS ms_db FROM pull_requests', con)
runs = pd.read_sql_query('SELECT pr_id, status FROM runs', con)
com = pd.read_sql_query('SELECT pr_id, COUNT(*) AS nc FROM commits GROUP BY pr_id', con)
con.close()

df = lab.merge(pr, on='pr_id', how='left').merge(runs.drop_duplicates('pr_id'), on='pr_id', how='left').merge(com, on='pr_id', how='left')
df['repo'] = df.github_url.str.extract(r'github\.com/([^/]+/[^/]+)/pull/')[0]
df['merged'] = df.merge_status.astype(str).str.lower().eq('merged')
df['lang'] = df.language.where(df.language.notna() & (df.language.astype(str) != ''), '(unknown)')
df['ms'] = df['merge_source'] if 'merge_source' in df.columns else df['ms_db']
df['gh'] = df['ms'].astype(str).eq('github')

print('SANITY')
chk = [('rows in classification file', len(df)), ('distinct pr_id', df.pr_id.nunique()),
       ('PRs missing from the database', int(df.repo_db.isna().sum())),
       ('repo from github_url differs from database repo', int((df.repo != df.repo_db).sum())),
       ('PRs with no repo parsed from the URL', int(df.repo.isna().sum()))]
for k, v in chk: print(f'  {k}: {v:,}')
if len(df) != df.pr_id.nunique(): FAILS.append('duplicate pr_id in the classification file')
if int(df.repo_db.isna().sum()): FAILS.append('PRs missing in database')
if int((df.repo != df.repo_db).sum()): FAILS.append('repo from URL differs from database repo (SQL uses the database column)')

def load(n):
    f = glob.glob(f'{a.tables_dir}/table_{n:02d}_*.csv')
    if len(f) != 1: FAILS.append(f'table {n}: file not found'); return None
    rows = list(csv.reader(open(f[0], encoding='utf-8')))
    return rows[1:]

def num(x):
    try: return float(x)
    except Exception: return None

def compare(n, exp):
    """exp: list of [label, v1, v2, ...] in the table's row order; None = must be empty / not compared."""
    act = load(n)
    if act is None: return
    bad = 0
    if [r[0] for r in act] != [r[0] for r in exp]:
        FAILS.append(f'table {n}: row labels differ. expected {[r[0] for r in exp]} got {[r[0] for r in act]}'); return
    for e, r in zip(exp, act):
        for j, v in enumerate(e[1:], start=1):
            if v is None: continue
            CELLS[0] += 1
            got = num(r[j]) if j < len(r) else None
            tol = 0.0501 if isinstance(v, float) else 0.0
            if got is None or abs(got - v) > tol:
                bad += 1; FAILS.append(f'table {n} row "{e[0]}" col {j}: expected {v}, table says {r[j] if j < len(r) else "missing"}')
    print(f'  table {n}: {"PASS" if not bad else "FAIL"}  ({len(exp)} rows)')

def pct(x, y): return 100.0 * x / y if y else None   # unrounded; cells may differ by the 0.1 rounding only

# ---- Table 1
def t1():
    g = lambda c: df[df.category == c]
    rows = []
    for c, name in [('agent', 'Agent'), ('human', 'Human'), ('hybrid', 'Hybrid (human + agent)'), ('unclassified', 'Unclassified')]:
        s = g(c); rows.append([name, len(s), pct(len(s), len(df)), int(s.merged.sum()), int((~s.merged).sum()), s.repo.nunique()])
    rows.append(['Total', len(df), 100.0, int(df.merged.sum()), int((~df.merged).sum()), df.repo.nunique()])
    compare(1, rows)

# ---- Tables 2 / 5
def lang_table(n, cat, topn):
    s = df[df.category == cat]
    cnt = s.groupby('lang').size().reset_index(name='n').sort_values(['n', 'lang'], ascending=[False, True]).reset_index(drop=True)
    cnt['r'] = cnt.index + 1
    s = s.merge(cnt[['lang', 'r']], on='lang')
    s['grp'] = s.apply(lambda x: x['lang'] if x['r'] <= topn else 'All other languages', axis=1)
    s['ord'] = s['r'].where(s['r'] <= topn, 1000)
    rows = []
    for (o, gname), t in sorted(s.groupby(['ord', 'grp']), key=lambda z: z[0][0]):
        rows.append([gname, len(t), pct(len(t), len(s)), int(t.merged.sum()), int((~t.merged).sum()), pct(int(t.merged.sum()), len(t)), t.repo.nunique()])
    rows.append(['Total', len(s), 100.0, int(s.merged.sum()), int((~s.merged).sum()), pct(int(s.merged.sum()), len(s)), s.repo.nunique()])
    compare(n, rows)

# ---- Tables 3 / 6
def commit_table(n, cat):
    s = df[(df.category == cat) & df.status.isin(['ok', 'partial']) & df.nc.notna()].copy()
    s['b'] = s.nc.map(lambda c: 1 if c == 1 else 2 if 2 <= c <= 5 else 3 if 6 <= c <= 20 else 4 if 21 <= c <= 50 else 5)
    names = {1: '1 commit', 2: '2–5 commits', 3: '6–20 commits', 4: '21–50 commits', 5: 'Not in a size bucket'}
    rows = [[names[b], len(t), pct(len(t), len(s)), t.repo.nunique()] for b, t in sorted(s.groupby('b'), key=lambda z: z[0])]
    rows += [['Total PRs', len(s), 100.0, s.repo.nunique()], ['Total commits', int(s.nc.sum()), None, s.repo.nunique()],
             ['Commits per PR (mean)', float(s.nc.sum()) / len(s), None, None]]
    compare(n, rows)

# ---- Tables 4 / 7
def merged_table(n, cat):
    s = df[df.category == cat]; rows = []
    for name, m in [('Merged', s[s.merged]), ('Unmerged', s[~s.merged])]:
        if len(m): rows.append([name, len(m), pct(len(m), len(s)), m.repo.nunique(), int(m.gh.sum()), int((~m.gh).sum())])
    rows.append(['Total', len(s), 100.0, s.repo.nunique(), int(s.gh.sum()), int((~s.gh).sum())])
    compare(n, rows)

# ---- Table 8
def t8():
    s = df[df.category.isin(['agent', 'human'])].copy()
    ag = s[s.category == 'agent'].groupby('lang').size()
    langs = pd.DataFrame({'lang': s.lang.unique()}); langs['ag'] = langs.lang.map(ag).fillna(0)
    langs = langs.sort_values(['ag', 'lang'], ascending=[False, True]).reset_index(drop=True); langs['r'] = langs.index + 1
    s = s.merge(langs[['lang', 'r']], on='lang')
    s['grp'] = s.apply(lambda x: x['lang'] if (x['r'] <= 10 or x['lang'] == 'C') else 'All other languages', axis=1)
    s['ord'] = s.apply(lambda x: x['r'] if x['r'] <= 10 else 11 if x['lang'] == 'C' else 1000, axis=1)
    rows = []
    for (o, gname), t in sorted(s.groupby(['ord', 'grp']), key=lambda z: z[0][0]):
        a_, h_ = int((t.category == 'agent').sum()), int((t.category == 'human').sum())
        rows.append([gname, a_, h_, a_ + h_, t.repo.nunique()])
    a_, h_ = int((s.category == 'agent').sum()), int((s.category == 'human').sum())
    rows.append(['Total', a_, h_, a_ + h_, s.repo.nunique()])
    compare(8, rows)

print('\nTABLES')
t1(); lang_table(2, 'human', 7); commit_table(3, 'human'); merged_table(4, 'human')
lang_table(5, 'agent', 10); commit_table(6, 'agent'); merged_table(7, 'agent'); t8()

print(f'\nCells compared: {CELLS[0]:,}')
if FAILS:
    print('FAILED:'); [print('  -', f) for f in FAILS[:40]]; sys.exit(1)
print('ALL PASS: every cell of Tables 1-8 matches an independent recomputation')
