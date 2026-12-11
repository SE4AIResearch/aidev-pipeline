"""Turns the table CSVs (tools/build_tables.py output) into pipeline/data/stats.json for the web UI. Every number and every sentence of the notes is computed from the CSVs:
nothing is typed in by hand, so the UI cannot drift away from the verified tables.
  python3 make_stats_json.py --tables-dir tables_dir --out pipeline/data/stats.json"""
import argparse, csv, glob, json, re
from pathlib import Path

ap = argparse.ArgumentParser(); ap.add_argument('--tables-dir', required=True); ap.add_argument('--out', required=True); a = ap.parse_args()
TITLES = {1: 'v3 Dataset split (classification)', 2: 'Human PRs', 3: 'Human PRs by commit', 4: 'Human PRs, merged vs unmerged', 5: 'Agent PRs', 6: 'Agent PRs by commit', 7: 'Agent PRs, merged vs unmerged',
          8: 'Agent and Human PRs by language', 9: 'PRs selected for RefactoringMiner', 10: 'RefactoringMiner results per language, Human', 11: 'RefactoringMiner results per language, Agent',
          12: 'RefactoringMiner results per language, combined (Agent and Human)'}
f = lambda n: f'{int(n):,}'
def raw(n):
    p = glob.glob(f'{a.tables_dir}/table_{n:02d}_*.csv')
    if len(p) != 1: return None
    r = list(csv.reader(open(p[0], encoding='utf-8'))); return r[0], r[1:]
def fnum(x):
    try: return float(x)
    except Exception: return None
def cell(col, v):
    if v in ('', None): return '–'
    x = fnum(v)
    if x is None: return v
    if '%' in col: return '100%' if x == 100 else f'{x:.1f}%'
    if col.startswith('Gap'): return ('+' if x > 0 else '−' if x < 0 else '') + f'{abs(x):.1f}'
    return f'{int(x):,}' if float(x).is_integer() and '.' not in v else v
def head(c): return c.replace('>=', '≥')
out = []; notes = {}
tabs = {n: raw(n) for n in range(1, 13)}
def row(n, i, j): return fnum(tabs[n][1][i][j])
if tabs[1]:
    r = tabs[1][1]; tot = fnum(r[-1][1]); g = {x[0].split(' ')[0]: x for x in r[:-1]}
    notes[1] = (f"Of {f(tot)} PRs, {g['Agent'][2]}% are Agent (an agent opened the PR and every contributed commit, merge commits included, is primary-authored by that agent) and {g['Human'][2]}% are Human "
                f"(the dataset's Human label). {g['Hybrid'][2]}% are Hybrid (human and agent contributions) and {g['Unclassified'][2]}% are Unclassified because the evidence is not sufficient. "
                "Tables 1-8 describe the source dataset records; a PR that appears under two dataset ids is counted twice here and once in the selected cohorts (Tables 9-12).")
if tabs[2]:
    r = tabs[2][1]; top2 = fnum(r[0][2]) + fnum(r[1][2]); notes[2] = f"The {f(r[-1][1])} Human PRs come from {f(r[-1][-1])} repositories. {r[0][0]} and {r[1][0]} make up {top2:.1f}% of the PRs, and {r[-1][5]}% were merged."
if tabs[3]:
    r = tabs[3][1]; b = {x[0]: x for x in r}; notes[3] = (f"Human PRs analysed by RefactoringMiner: {f(b['Total PRs'][1])} PRs hold {f(b['Total commits'][1])} measurement commits ({b['Commits per PR (mean)'][1]} per PR) in {f(b['Total PRs'][3])} repositories. "
                                                       "Only single-parent contributed commits are counted; merge commits are excluded by parent count. PRs with more than 50 commits are listed under 'Not in a size bucket'. A repository can appear in several size rows.")
if tabs[4]:
    r = tabs[4][1]; notes[4] = f"{r[0][2]}% of the {f(r[2][1])} Human PRs were merged. Merge status is the current status on GitHub."
if tabs[5]:
    r = tabs[5][1]; notes[5] = f"The {f(r[-1][1])} Agent PRs come from {f(r[-1][-1])} repositories; {r[-1][5]}% were merged overall. “(unknown)” means the dataset has no repository language for the PR."
if tabs[6]:
    r = tabs[6][1]; b = {x[0]: x for x in r}; notes[6] = (f"Agent PRs analysed by RefactoringMiner: {f(b['Total PRs'][1])} PRs hold {f(b['Total commits'][1])} measurement commits ({b['Commits per PR (mean)'][1]} per PR) in {f(b['Total PRs'][3])} repositories. "
                                                       "Merge commits are excluded by parent count. PRs with more than 50 commits are listed under 'Not in a size bucket'.")
if tabs[7]:
    r = tabs[7][1]; notes[7] = f"{r[0][2]}% of the {f(r[2][1])} Agent PRs were merged. Merge status is the current status on GitHub."
if tabs[8]:
    r = tabs[8][1]; notes[8] = f"Agent and Human records together: {f(r[-1][3])} PRs from {f(r[-1][4])} repositories, by repository language."
if tabs[9]:
    r = tabs[9][1]; notes[9] = (f"RefactoringMiner was run on {f(r[-1][3])} unique PRs from {f(r[-1][4])} repositories ({f(r[-1][1])} Agent, {f(r[-1][2])} Human): PRs with a complete, snapshot-consistent commit set and at least one "
                                "eligible single-parent commit, in the seven supported languages. Hybrid and Unclassified PRs are not analysed.")
for n, who in ((10, 'Human'), (11, 'Agent'), (12, 'Agent and Human')):
    if tabs[n]:
        r = tabs[n][1]; tot = next((x for x in r if x[0] == 'All languages'), None); nl = len({x[0] for x in r}) - 1
        if tot: notes[n] = (f"{who} PRs analysed by RefactoringMiner: {f(tot[1])} PRs with {f(tot[2])} measurement commits in {nl} languages. Each language lists its 10 most frequent refactoring types with the count and the share of that language's refactorings; "
                            f"the most frequent type overall is {tot[4]} ({tot[6]}%). Analysed PRs are those RefactoringMiner finished, including PRs where some commits could not be processed (they count on the commits that passed). PRs with an error or still pending are not zero-refactoring PRs and are not counted.")
for n in range(1, 13):
    if not tabs[n]: continue
    cols, rows = tabs[n]; cols2 = [head(c) for c in cols]
    body = [[cell(cols[j], v) if j else v for j, v in enumerate(r)] for r in rows]
    bold, subs = [], []
    if n in (1, 2, 4, 5, 7, 8, 9): bold = [len(body) - 1]
    if n in (10, 11, 12): bold = [i for i, x in enumerate(body) if x[0] == 'All languages']
    if n in (3, 6):
        i = [x[0] for x in body].index('Total PRs'); bold = [i]; body.insert(i + 1, ['Commit measure', 'Value', '', 'Repositories']); subs = [i + 1]
    out.append(dict(n=n, title=TITLES[n], cols=cols2, rows=[[str(c) for c in r] for r in body], bold=bold, subs=subs, note=notes.get(n, '')))
json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print('wrote', a.out, len(out), 'tables')
