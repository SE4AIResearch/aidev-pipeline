"""Offline test of build_snapshot.py on the emitted classifier CSV of labels/tests (a real small output, not a hand-written one).   python3 tools/test_build_snapshot.py   (from the folder root)"""
import csv, gzip, json, os, sqlite3, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
import common
d = tempfile.mkdtemp(); subprocess.run([sys.executable, os.path.join(ROOT, 'labels', 'tests', 'test_cases.py')], env={**os.environ, 'KEEP_DIR': d}, check=True, capture_output=True)
rows = list(csv.DictReader(open(f'{d}/out.csv', encoding='utf-8'))); cols = list(rows[0].keys()) + ['merge_status']
for r in rows: r['merge_status'] = 'merged'
def write(path, rs):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rs)
def mkdb(path, rs):
    con = sqlite3.connect(path); con.executescript(common.SCHEMA + common.SCHEMA2)
    for r in rs: con.execute("INSERT INTO pull_requests(pr_id,version,label,author_type,repo,pr_number,language,title,state) VALUES(?,?,?,?,?,?,?,?,?)", (int(r['pr_id']), 'v3', 'x', 'other', 'o/r', int(r['pr_id']), 'Python', 't', 'closed'))
    con.execute("INSERT INTO runs VALUES (1,'ok',1,'old',''), (2,'ok',1,'old','')"); con.commit(); con.close()
def run(labels, db, out, *extra): return subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build_snapshot.py'), '--labels', labels, '--rm-commits', f'{d}/rm.csv.gz', '--db', db, '--out', out, *extra], capture_output=True, text=True)
fail = 0
def check(name, ok, info=''):
    global fail; print(('PASS' if ok else 'FAIL'), name, info if not ok else ''); fail += (not ok)

# 1) clean input -> snapshot
write(f'{d}/l1.csv', rows); mkdb(f'{d}/db1.db', rows)
r = run(f'{d}/l1.csv', f'{d}/db1.db', f'{d}/o1')
check('clean build succeeds', r.returncode == 0, r.stdout[-300:] + r.stderr[-300:])
con = sqlite3.connect(f'{d}/o1/snapshot.db')
sel = {x[0] for x in con.execute('SELECT pr_id FROM pull_requests WHERE selected=1')}
exp = {int(x['pr_id']) for x in rows if x['category'] in ('agent', 'human') and x['rm_measurement'] == 'eligible' and x['completeness'] == 'complete' and x['snapshot_consistent'] == '1'
       and (x['category'] == 'human' or x['subtype'] == 'agent_primary_authored')}
check('selection == independently derived set', sel == exp, f'{sorted(sel ^ exp)}')
check('old runs are not carried over', con.execute('SELECT COUNT(*) FROM runs').fetchone()[0] == 0)
check('all migrated columns set together', con.execute("SELECT COUNT(*) FROM pull_requests WHERE label IS NULL OR classification_version IS NULL OR canonical_pr IS NULL OR snapshot_id IS NULL").fetchone()[0] == 0)
check('Agent / Human merge-only PR (rm_eligible 0) excluded', not any(x[0] for x in con.execute("SELECT 1 FROM pull_requests WHERE selected=1 AND n_rm_eligible=0")))
check('measurement rows == sum(n_rm_eligible) of selected', con.execute('SELECT COUNT(*) FROM rm_commits').fetchone()[0] == con.execute('SELECT SUM(n_rm_eligible) FROM pull_requests WHERE selected=1').fetchone()[0])
man = json.load(open(f'{d}/o1/manifest.json')); check('manifest has hashes', len(man['outputs']['snapshot.db']) == 64 and len(man['inputs']['labels']['sha256']) == 64)

# 2) cross-cohort conflict: the same PR URL once as Agent, once as Human
a1 = dict(next(x for x in rows if x['pr_id'] == '1')); h1 = dict(next(x for x in rows if x['category'] == 'human' and x['subtype'] == 'screened_human'))
dupe = dict(h1); dupe['pr_id'] = '9001'; dupe['github_url'] = a1['github_url']
rows2 = rows + [dupe]; write(f'{d}/l2.csv', rows2); mkdb(f'{d}/db2.db', rows2)
r = run(f'{d}/l2.csv', f'{d}/db2.db', f'{d}/o2'); check('conflict stops by default', r.returncode != 0 and 'cross-cohort' in (r.stdout + r.stderr).lower() and not os.path.exists(f'{d}/o2/snapshot.db'), r.stdout[-200:] + r.stderr[-200:])
check('conflict file lists both source ids', open(f'{d}/o2/cross_cohort_conflicts.csv').read().count('\n') == 3)
r = run(f'{d}/l2.csv', f'{d}/db2.db', f'{d}/o3', '--conflicts', 'exclude'); con = sqlite3.connect(f'{d}/o3/snapshot.db')
check('--conflicts exclude removes both records from the cohorts', r.returncode == 0 and not con.execute("SELECT 1 FROM pull_requests WHERE pr_id IN (1, 9001) AND selected=1").fetchall()
      and con.execute("SELECT COUNT(*) FROM pull_requests WHERE exclusion_reason='cross_cohort_conflict'").fetchone()[0] == 2, r.stdout[-300:])

# 3) contract violations
bad = [{k: v for k, v in x.items() if k != 'rm_measurement'} for x in rows]
with open(f'{d}/l4.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, [c for c in cols if c != 'rm_measurement']); w.writeheader(); w.writerows(bad)
r = run(f'{d}/l4.csv', f'{d}/db1.db', f'{d}/o4'); check('missing contract column is rejected', r.returncode != 0 and 'rm_measurement' in (r.stdout + r.stderr))
rows5 = [dict(x, classification_version='v5') for x in rows]; write(f'{d}/l5.csv', rows5)
r = run(f'{d}/l5.csv', f'{d}/db1.db', f'{d}/o5'); check('wrong classification version is rejected', r.returncode != 0)
sys.exit(1 if fail else 0)
