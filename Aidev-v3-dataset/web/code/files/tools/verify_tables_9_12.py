"""Independent check of Tables 9-12: recomputes every cell with pandas from the classification file, runs/commits of the
database (read-only) and the selection rule, then compares with the CSVs written by build_tables.py.
  python3 verify_tables_9_12.py --labels ~/labels_v4_work/v3_classified_merge.csv --db ~/aidev-v3-pipeline/data/refminer_v3.db --tables-dir ~/labels_v4_work/tables_v5_final
"""
import argparse, csv, glob, json, sqlite3, sys
import pandas as pd

LANGS = ['Java', 'Kotlin', 'Python', 'TypeScript', 'JavaScript', 'C', 'C++']
ap = argparse.ArgumentParser()
ap.add_argument('--labels', required=True); ap.add_argument('--db', required=True); ap.add_argument('--tables-dir', required=True)
ap.add_argument('--manifest', required=True, help='manifest.json written by build_snapshot.py (conflict policy, snapshot id)')
ap.add_argument('--rm-commits', required=True, help='v3_rm_commits.csv.gz of the same classification run')
a = ap.parse_args()
FAILS = []; CELLS = [0]
man = json.load(open(a.manifest))
NEEDED = ('pr_id', 'github_url', 'category', 'subtype', 'merge_status', 'evidence_source', 'completeness', 'snapshot_consistent', 'schema_version', 'head_oid', 'base_oid', 'collected_at',
          'rm_measurement', 'n_rm_eligible', 'classification_version')
lab = pd.read_csv(a.labels, encoding='utf-8-sig', dtype={'pr_id': 'int64', 'schema_version': 'string', 'snapshot_consistent': 'string'}, usecols=lambda c: c in NEEDED)
con = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
pr = pd.read_sql_query('SELECT pr_id, language, selected AS sel_db, snapshot_id AS snap_db, label AS label_db FROM pull_requests', con)
runs = pd.read_sql_query('SELECT pr_id, status FROM runs', con)
com = pd.read_sql_query('SELECT pr_id, COUNT(*) AS nc, SUM(n_refactorings) AS nref, SUM(n_refactorings > 0) AS cw FROM commits GROUP BY pr_id', con)
dbcommits = pd.read_sql_query('SELECT pr_id, sha FROM commits', con)
refs = pd.read_sql_query('SELECT pr_id, type FROM refactorings', con)
con.close()
df = lab.merge(pr, on='pr_id', how='left').merge(runs.drop_duplicates('pr_id'), on='pr_id', how='left').merge(com, on='pr_id', how='left')
df['repo'] = df.github_url.str.extract(r'github\.com/([^/]+/[^/]+)/pull/')[0]
df['canon'] = df.github_url.str.extract(r'github\.com/([^/]+/[^/]+)/pull/(\d+)').apply(lambda r: f'{r[0].lower()}#{r[1]}', axis=1)
df['merged'] = df.merge_status.astype(str).str.lower().eq('merged')

# ---- selection, derived row by row with plain Python (independent of build_snapshot.py's vectorised code)
def cohort(r):
    if r.category == 'agent' and r.subtype == 'agent_primary_authored': return 'agent'
    if r.category == 'human': return 'human'
    return None
def gate(r):
    if pd.isna(r.grp) or r.language not in LANGS: return False
    if not (r.evidence_source == 'github_graphql' and r.completeness == 'complete' and str(r.snapshot_consistent) == '1' and str(r.schema_version) == '2'): return False
    if pd.isna(r.head_oid) or pd.isna(r.base_oid) or pd.isna(r.collected_at): return False
    return r.rm_measurement == 'eligible'
df['grp'] = df.apply(cohort, axis=1)
df['pass_gate'] = df.apply(gate, axis=1)
both = df[df.category.isin(['agent', 'human'])].groupby('canon').category.agg(lambda c: set(c) >= {'agent', 'human'})
conf_keys = set(both[both].index)
if len(conf_keys) != man['counts']['cross_cohort_conflict_prs']: FAILS.append(f'cross-cohort conflicts: recomputed {len(conf_keys)}, manifest says {man["counts"]["cross_cohort_conflict_prs"]}')
df['in_conflict'] = df.canon.isin(conf_keys)
if man['conflict_policy'] != 'exclude' and conf_keys: FAILS.append('conflicts exist but the snapshot was not built with --conflicts exclude')
ok = df[df.pass_gate & ~df.in_conflict].sort_values('pr_id')
keep = ok.drop_duplicates(['canon', 'grp'], keep='first')
df['selected'] = df.pr_id.isin(keep.pr_id)
df.loc[~df.selected, 'grp'] = df.loc[~df.selected, 'grp']      # cohort kept for reporting only

print('SANITY')
print(f'  selected recomputed {int(df.selected.sum()):,} | selected=1 flags in database {int((df.sel_db == 1).sum()):,} | '
      f'{"IDENTICAL" if set(df[df.selected].pr_id) == set(df[df.sel_db == 1].pr_id) else "DIFFERENT"}')
if set(df[df.selected].pr_id) != set(df[df.sel_db == 1].pr_id): FAILS.append('selection differs from the selected=1 flags')
print(f'  cross-cohort conflicts (canonical PRs in both Agent and Human source records): {len(conf_keys):,} | policy: {man["conflict_policy"]}')
if df[df.selected].canon.duplicated().any(): FAILS.append('the same canonical PR is selected twice')
if df.snap_db.nunique() != 1 or df.snap_db.iloc[0] != man['snapshot_id']: FAILS.append('the database rows do not all carry the manifest snapshot id (mixed snapshot)')
if (df.classification_version != man['classification_version']).any(): FAILS.append('classification_version differs from the manifest')
rm = pd.read_csv(a.rm_commits, dtype={'pr_id': 'int64'}); rm = rm[rm.pr_id.isin(df[df.selected].pr_id)]
exp_n = rm.groupby('pr_id').oid.nunique()
if not (df[df.selected].set_index('pr_id').n_rm_eligible.astype(int) == exp_n.reindex(df[df.selected].pr_id).fillna(0).astype(int).values).all(): FAILS.append('n_rm_eligible != measurement rows for some selected PR')
ok_no_commits = df[df.selected & (df.status == 'ok') & df.nc.isna()]
print(f'  selected PRs with status ok but no commit rows: {len(ok_no_commits)}')
if len(ok_no_commits): FAILS.append('selected PRs with status ok but no commit rows')
print(f'  commit rows belonging to PRs that are not selected: {int(df[~df.selected].nc.sum() or 0):,}')
if int(df[~df.selected].nc.sum() or 0): FAILS.append('commit rows for non-selected PRs')
# every loaded commit must belong to the measurement set (merge commits can never appear)
loaded = set(map(tuple, dbcommits.itertuples(index=False, name=None))); expect = set(map(tuple, rm.rename(columns={'oid': 'sha'})[['pr_id', 'sha']].itertuples(index=False, name=None)))
if loaded - expect: FAILS.append(f'{len(loaded - expect):,} loaded commits are not in the measurement set')
# analysed = selected, status ok, and EVERY expected commit loaded
df['n_expected'] = df.pr_id.map(exp_n)
an = df[df.selected & df.nc.notna() & (((df.status == 'ok') & (df.nc == df.n_expected)) | ((df.status == 'partial') & (df.nc > 0)))].copy()
print(f'  analysed PRs {len(an):,} | status ok but commit rows != expected: {int((df.selected & (df.status == "ok") & df.nc.notna() & (df.nc != df.n_expected)).sum()):,}')
if (df.selected & (df.status == 'ok') & df.nc.notna() & (df.nc != df.n_expected)).any(): FAILS.append('status ok but not every measurement commit was loaded')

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

# ---- Tables 10 / 11 / 12: per language, total PRs, total commits, the 10 most frequent refactoring types (Human / Agent / both together)
def lang_table(n, groups):
    t_all = an[an.grp.isin(groups)]; exp = []
    for l in LANGS + ['All languages']:
        t = t_all if l == 'All languages' else t_all[t_all.language == l]
        if not len(t): continue                      # the SQL omits a language nobody was analysed in
        c = refs[refs.pr_id.isin(t.pr_id)].groupby('type').size().reset_index(name='n')
        c = c.sort_values(['n', 'type'], ascending=[False, True], kind='mergesort'); tot = int(c.n.sum()); top = c.head(10)
        if not len(top): exp.append([l, len(t), int(t.nc.sum()), None, None, None, None]); continue
        for i, (ty, k) in enumerate(zip(top.type, top.n), 1): exp.append([l, len(t), int(t.nc.sum()), i, ty, int(k), round(100.0 * int(k) / tot, 1)])
    act = load(n)
    if act is None: return
    bad = 0
    if len(act) != len(exp): FAILS.append(f'table {n}: {len(act)} rows in the table, {len(exp)} recomputed'); bad += 1
    for e, r in zip(exp, act):
        for j, v in enumerate(e):
            CELLS[0] += 1; got = r[j] if j < len(r) else ''
            if v is None: ok_ = got in ('', None)
            elif j in (0, 4): ok_ = got == v
            elif j == 6: ok_ = num(got) is not None and abs(num(got) - v) <= 0.0501
            else: ok_ = num(got) is not None and int(num(got)) == v
            if not ok_: bad += 1; FAILS.append(f'table {n} language "{e[0]}" rank {e[3]} col {j}: expected {v}, table says {got}')
    print(f'  table {n}: {"PASS" if not bad else "FAIL"}  ({len(exp)} rows)')

print('\nTABLES')
t9(); lang_table(10, ['human']); lang_table(11, ['agent']); lang_table(12, ['agent', 'human'])
print(f'\nCells compared: {CELLS[0]:,}')
if FAILS:
    print('FAILED:'); [print('  -', f) for f in FAILS[:40]]; sys.exit(1)
print('ALL PASS: every cell of Tables 9-12 matches an independent recomputation')
