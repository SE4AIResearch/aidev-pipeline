"""Table 9 and the list of PRs to run RefactoringMiner on (read-only; writes only CSV files).
Selected = Agent PR (complete GitHub evidence) or Human PR, repository language Java/Kotlin/Python/TypeScript/JavaScript/C/C++.
  python3 select_for_rm.py --labels ~/labels_v4_work/v3_classified_merge.csv --db ~/aidev-v3-pipeline/data/refminer_v3.db --out ~/labels_v4_work/rm_selection
"""
import argparse, sqlite3, sys
from pathlib import Path
import pandas as pd

LANGS = ['Java', 'Kotlin', 'Python', 'TypeScript', 'JavaScript', 'C', 'C++']
ap = argparse.ArgumentParser(); ap.add_argument('--labels', required=True); ap.add_argument('--db', required=True); ap.add_argument('--out', required=True)
a = ap.parse_args(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

lab = pd.read_csv(a.labels, encoding='utf-8-sig', dtype={'pr_id': 'int64'},
                  usecols=lambda c: c in ('pr_id', 'github_url', 'category', 'evidence_source', 'completeness'))
con = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
pr = pd.read_sql_query('SELECT pr_id, language FROM pull_requests', con)
runs = pd.read_sql_query('SELECT pr_id, status FROM runs', con)
con.close()
df = lab.merge(pr, on='pr_id', how='left').merge(runs.drop_duplicates('pr_id'), on='pr_id', how='left')
df['repo'] = df.github_url.str.extract(r'github\.com/([^/]+/[^/]+)/pull/')[0]
agent_ok = (df.category == 'agent') & (df.evidence_source == 'github_graphql') & (df.completeness == 'complete')
df['group'] = None
df.loc[agent_ok, 'group'] = 'Agent'; df.loc[df.category == 'human', 'group'] = 'Human'
sel = df[df.group.notna() & df.language.isin(LANGS)].copy()

print('SELECTION RULE')
print(f'  Agent PRs total {int((df.category == "agent").sum()):,}; with complete GitHub evidence {int(agent_ok.sum()):,} '
      f'({int(((df.category == "agent") & ~agent_ok).sum()):,} dropped for incomplete evidence)')
print(f'  Human PRs total {int((df.category == "human").sum()):,}')
print(f'  in the 7 languages -> selected: Agent {int((sel.group == "Agent").sum()):,}, Human {int((sel.group == "Human").sum()):,}, total {len(sel):,}')

# Table 9
rows = []
for l in LANGS:
    t = sel[sel.language == l]; rows.append([l, int((t.group == 'Agent').sum()), int((t.group == 'Human').sum()), len(t), t.repo.nunique()])
rows.sort(key=lambda r: (-r[1], r[0]))
rows.append(['Total', int((sel.group == 'Agent').sum()), int((sel.group == 'Human').sum()), len(sel), sel.repo.nunique()])
t9 = pd.DataFrame(rows, columns=['Language', 'Agent', 'Human', 'Total', 'Repositories'])
t9.to_csv(out / 'table_09_selected_for_refactoringminer.csv', index=False)
print(f'\n== Table 9. PRs selected for RefactoringMiner ({len(sel):,}), by language'); print(t9.to_string(index=False))

# what already has a result
st = sel.status.fillna('not run')
print('\nRESULTS ALREADY IN THE DATABASE (old run) for these selected PRs')
print(pd.crosstab(sel.group, st, margins=True).to_string())
todo = sel[sel.status.isna()]
print(f'\nStill to run: {len(todo):,}  (Agent {int((todo.group == "Agent").sum()):,}, Human {int((todo.group == "Human").sum()):,}) in {todo.repo.nunique():,} repositories')
todo[['pr_id', 'github_url', 'group', 'language']].sort_values('pr_id').to_csv(out / 'prs_to_run.csv', index=False)
sel[['pr_id', 'github_url', 'group', 'language', 'status']].sort_values('pr_id').to_csv(out / 'selected_all.csv', index=False)
print('\nwrote', out / 'table_09_selected_for_refactoringminer.csv', '|', out / 'prs_to_run.csv', '|', out / 'selected_all.csv')

# cross-check with the flags in the working database built for Tables 1-8, if it exists
w = Path(a.db).parent
for cand in [Path.home() / 'labels_v4_work' / 'refminer_v5.db']:
    if cand.exists():
        c2 = sqlite3.connect(f'file:{cand}?mode=ro', uri=True)
        flag = set(r[0] for r in c2.execute('SELECT pr_id FROM pull_requests WHERE selected=1'))
        mine = set(sel.pr_id)
        print(f'\nCROSS-CHECK vs selected=1 flags in {cand.name}: {len(flag):,} flagged, {len(mine):,} recomputed, '
              f'{"IDENTICAL" if flag == mine else "DIFFERENT: only-flag %d, only-recomputed %d" % (len(flag - mine), len(mine - flag))}')
        c2.close()
