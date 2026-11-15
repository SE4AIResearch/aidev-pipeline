"""Rebuilds the 12 study tables for the new split (Agent / Human / Hybrid / Unclassified).
Works on a COPY of the database; the original refminer_v3.db is never opened for writing.
  python3 build_tables_v5.py --labels ~/labels_v4_work/v3_classified_merge.csv \
      --db ~/aidev-v3-pipeline/data/refminer_v3.db --work ~/labels_v4_work/refminer_v5.db --out ~/labels_v4_work/tables_v5
Selected for RefactoringMiner: Agent (complete GitHub evidence) or Human, in Java/Kotlin/Python/TypeScript/JavaScript/C/C++.
Analysed / skipped / timeout come from the existing RefactoringMiner runs; PRs not run yet show as 'Not analysed' in Tables 10-12.
"""
import argparse, csv, glob, os, shutil, sqlite3, sys
from pathlib import Path
import pandas as pd

LANGS = ['Java', 'Kotlin', 'Python', 'TypeScript', 'JavaScript', 'C', 'C++']
MAP = {'agent': 'pure_agent', 'human': 'pure_human', 'hybrid': 'hybrid', 'unclassified': 'unclassified'}
RENAME = [('Pure human', 'Human'), ('Pure agent', 'Agent'), ('pure human', 'human'), ('pure agent', 'agent'),
          ('Unclassifiable (non-AI bots only)', 'Unclassified'),
          ("CASE label WHEN 'hybrid' THEN 1 WHEN 'pure_agent' THEN 2 WHEN 'pure_human' THEN 3 ELSE 4 END",
           "CASE label WHEN 'pure_agent' THEN 1 WHEN 'pure_human' THEN 2 WHEN 'hybrid' THEN 3 ELSE 4 END")]
ap = argparse.ArgumentParser()
ap.add_argument('--labels', required=True); ap.add_argument('--db', required=True)
ap.add_argument('--work', required=True); ap.add_argument('--out', required=True)
ap.add_argument('--tables', default='1-12', help='e.g. 1-8 or 3,6')
ap.add_argument('--sql', default=str(Path(__file__).resolve().parent / 'sql'))
a = ap.parse_args()
print('sqlite version', sqlite3.sqlite_version)
if tuple(int(x) for x in sqlite3.sqlite_version.split('.')[:2]) < (3, 25):
    sys.exit('SQLite older than 3.25 (no window functions). Use: module load sqlite or a newer python.')

shutil.copyfile(a.db, a.work)
lab = pd.read_csv(a.labels, encoding='utf-8-sig', dtype={'pr_id': 'int64'},
                  usecols=lambda c: c in ('pr_id', 'category', 'merge_status', 'merge_source', 'evidence_source', 'completeness'))
con = sqlite3.connect(a.work)
lang = pd.read_sql_query('SELECT pr_id, language FROM pull_requests', con)
df = lab.merge(lang, on='pr_id', how='left')
df['label'] = df['category'].map(MAP)
df['merge_status'] = df['merge_status'].astype(str).str.lower().map(lambda s: 'merged' if s == 'merged' else 'unmerged')
inl = df.language.isin(LANGS)
agent_ok = (df.category == 'agent') & (df.evidence_source == 'github_graphql') & (df.completeness == 'complete')
df['selected'] = ((agent_ok | (df.category == 'human')) & inl).astype(int)
cols = ['label', 'merge_status', 'selected']
if 'merge_source' in df.columns: cols.append('merge_source')
con.execute('DROP TABLE IF EXISTS new_labels')
df[['pr_id'] + cols].to_sql('new_labels', con, index=False)
con.execute('CREATE INDEX nl ON new_labels(pr_id)')
sets = ', '.join(f'{c}=(SELECT n.{c} FROM new_labels n WHERE n.pr_id=pull_requests.pr_id)' for c in cols)
con.execute(f'UPDATE pull_requests SET {sets} WHERE pr_id IN (SELECT pr_id FROM new_labels)')
con.execute("UPDATE pull_requests SET status=(SELECT r.status FROM runs r WHERE r.pr_id=pull_requests.pr_id) WHERE pr_id IN (SELECT pr_id FROM runs)")
con.execute("UPDATE pull_requests SET status='not run' WHERE selected=1 AND pr_id NOT IN (SELECT pr_id FROM runs)")
con.commit()
print('labels now:', con.execute('SELECT label, COUNT(*) FROM pull_requests GROUP BY 1').fetchall())
print('selected:', con.execute('SELECT label, COUNT(*) FROM pull_requests WHERE selected=1 GROUP BY 1').fetchall())

Path(a.out).mkdir(parents=True, exist_ok=True)
want = set()
for part in a.tables.split(','):
    lo, _, hi = part.partition('-'); want |= set(range(int(lo), int(hi or lo) + 1))
for f in sorted(glob.glob(os.path.join(a.sql, 'table_*.sql'))):
    if int(Path(f).stem.split('_')[1]) not in want: continue
    q = open(f, encoding='utf-8').read()
    for x, y in RENAME: q = q.replace(x, y)
    cur = con.execute(q)
    rows = cur.fetchall(); head = [d[0] for d in cur.description]
    name = Path(f).stem
    with open(Path(a.out) / (name + '.csv'), 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh); w.writerow(head); w.writerows(rows)
    print('\n==', name.replace('_', ' '))
    print(pd.DataFrame(rows, columns=head).to_string(index=False))
print('\nCSV files in', a.out, '| p-values and Cliff delta for Table 12 come from 5_statistics.py, not SQL.')
