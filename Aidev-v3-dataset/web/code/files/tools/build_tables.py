"""Builds the 12 study tables from the SNAPSHOT database only. The database is opened read-only; nothing is relabelled or re-selected here.
  python3 build_tables.py --db snapshot.db --out tables_dir [--tables 1-12]
Tables 1-8 describe the source records (all 939,409 PRs / Agent and Human records); Tables 9-12 describe the selected unique PRs and the RefactoringMiner results; Tables 10-12 give, per language, the total PRs, total commits and the 10 most frequent refactoring types (Human, Agent, both together)."""
import argparse, csv, glob, os, sqlite3, sys
from pathlib import Path
import pandas as pd

RENAME = [('Pure human', 'Human'), ('Pure agent', 'Agent'), ('pure human', 'human'), ('pure agent', 'agent'), ('Unclassifiable (non-AI bots only)', 'Unclassified'),
          ("CASE label WHEN 'hybrid' THEN 1 WHEN 'pure_agent' THEN 2 WHEN 'pure_human' THEN 3 ELSE 4 END",
           "CASE label WHEN 'pure_agent' THEN 1 WHEN 'pure_human' THEN 2 WHEN 'hybrid' THEN 3 ELSE 4 END")]
ap = argparse.ArgumentParser()
ap.add_argument('--db', required=True); ap.add_argument('--out', required=True); ap.add_argument('--tables', default='1-12')
ap.add_argument('--sql', default=str(Path(__file__).resolve().parent.parent / 'sql'))
a = ap.parse_args()
if tuple(int(x) for x in sqlite3.sqlite_version.split('.')[:2]) < (3, 25): sys.exit('SQLite older than 3.25 (no window functions).')
con = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
sid = {r[0] for r in con.execute('SELECT DISTINCT snapshot_id FROM pull_requests')}
if len(sid) != 1 or None in sid: sys.exit(f'the database is not one coherent snapshot (snapshot ids: {sid})')
print('snapshot', next(iter(sid)), '| sqlite', sqlite3.sqlite_version)
Path(a.out).mkdir(parents=True, exist_ok=True)
want = set()
for part in a.tables.split(','):
    lo, _, hi = part.partition('-'); want |= set(range(int(lo), int(hi or lo) + 1))
for f in sorted(glob.glob(os.path.join(a.sql, 'table_*.sql'))):
    if int(Path(f).stem.split('_')[1]) not in want: continue
    q = open(f, encoding='utf-8').read()
    for x, y in RENAME: q = q.replace(x, y)
    cur = con.execute(q); rows = cur.fetchall(); head = [d[0] for d in cur.description]
    with open(Path(a.out) / (Path(f).stem + '.csv'), 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh); w.writerow(head); w.writerows(rows)
    print('\n==', Path(f).stem.replace('_', ' ')); print(pd.DataFrame(rows, columns=head).to_string(index=False))
print('\nCSV files in', a.out)
