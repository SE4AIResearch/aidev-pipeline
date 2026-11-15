"""Add subtype / reason / ai_evidence from v3_classified_merge.csv to a COPY of the results database,
so the web UI can show why each pull request got its label.
  python3 add_classification_to_db.py --labels v3_classified_merge.csv --db pipeline/data/refminer_v3.db
Edits the given DB in place (run it on the bundle copy, not the production file)."""
import argparse, sqlite3
import pandas as pd
ap = argparse.ArgumentParser(); ap.add_argument('--labels', required=True); ap.add_argument('--db', required=True); a = ap.parse_args()
want = ('pr_id', 'subtype', 'reason', 'ai_evidence')
lab = pd.read_csv(a.labels, encoding='utf-8-sig', dtype={'pr_id': 'int64'}, usecols=lambda c: c in want)
cols = [c for c in want[1:] if c in lab.columns]
con = sqlite3.connect(a.db)
have = {r[1] for r in con.execute('PRAGMA table_info(pull_requests)')}
for c in cols:
    if c not in have:
        con.execute(f'ALTER TABLE pull_requests ADD COLUMN {c} TEXT')
lab[['pr_id'] + cols].to_sql('cls_tmp', con, index=False, if_exists='replace')
con.execute('CREATE INDEX cls_i ON cls_tmp(pr_id)')
con.execute('UPDATE pull_requests SET ' + ', '.join(f'{c}=(SELECT t.{c} FROM cls_tmp t WHERE t.pr_id=pull_requests.pr_id)' for c in cols))
con.execute('DROP TABLE cls_tmp'); con.commit(); con.execute('VACUUM'); con.close()
print('added', cols, 'for', len(lab), 'rows')
