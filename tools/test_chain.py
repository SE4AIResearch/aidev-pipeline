"""End-to-end offline test of the reporting chain on the emitted classifier output of labels/tests:
build_snapshot -> (simulated RefactoringMiner shard files + raw JSON) -> 4_build_db -> build_tables -> verify_tables_v5 + verify_tables_9_12.    python3 tools/test_chain.py"""
import csv, gzip, json, os, sqlite3, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); P = os.path.join(ROOT, 'pipeline'); Tl = os.path.join(ROOT, 'tools')
d = tempfile.mkdtemp(); subprocess.run([sys.executable, os.path.join(ROOT, 'labels', 'tests', 'test_cases.py')], env={**os.environ, 'KEEP_DIR': d}, check=True, capture_output=True)
rows = list(csv.DictReader(open(f'{d}/out.csv', encoding='utf-8'))); cols = list(rows[0].keys()) + ['merge_status', 'merge_source']
for i, r in enumerate(rows): r['merge_status'] = 'merged' if i % 3 else 'unmerged'; r['merge_source'] = 'github'
with open(f'{d}/lab.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rows)
sys.path.insert(0, P); import common
dbp = f'{d}/src.db'; con = sqlite3.connect(dbp); con.executescript(common.SCHEMA + common.SCHEMA2)
for r in rows: con.execute("INSERT INTO pull_requests(pr_id,version,label,author_type,repo,pr_number,language,title,state,merge_status,merge_source) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           (int(r['pr_id']), 'v3', 'x', 'other', 'o/r', int(r['pr_id']), 'Python' if int(r['pr_id']) % 2 else 'Java', 't', 'closed', r['merge_status'], 'github'))
con.commit(); con.close()
def sh(*a, env=None):
    r = subprocess.run([sys.executable, *a], capture_output=True, text=True, env=env or os.environ); 
    if r.returncode: print(r.stdout[-1500:], r.stderr[-1500:])
    return r
r = sh(f'{Tl}/build_snapshot.py', '--labels', f'{d}/lab.csv', '--rm-commits', f'{d}/rm.csv.gz', '--db', dbp, '--out', f'{d}/snap'); assert r.returncode == 0
snap = f'{d}/snap/snapshot.db'
# simulate RefactoringMiner: shard file + raw JSON for every selected PR (one PR partial)
data = f'{d}/data'; os.makedirs(f'{data}/runs'); os.makedirs(f'{data}/raw'); import shutil; shutil.copy(snap, f'{data}/refminer_v3.db')
con = sqlite3.connect(snap); exp = {}
for pr, oid in con.execute('SELECT pr_id, oid FROM rm_commits'): exp.setdefault(pr, []).append(oid)
sel = sorted(exp); lines = []
for i, pr in enumerate(sel):
    st = 'partial' if i == 1 else 'ok'
    lines.append(json.dumps(dict(pr_id=pr, status=st, seconds=1, message='sim', finished_at='x')))
    json.dump({'commits': [{'sha1': o, 'url': 'u', 'refactorings': ([{'type': 'Extract Method', 'description': 'd', 'leftSideLocations': [{'filePath': 'a.py', 'startLine': 1}], 'rightSideLocations': [{'filePath': 'a.py', 'startLine': 2}]}] if (pr + k) % 2 else [])} for k, o in enumerate(exp[pr])]}, open(f'{data}/raw/{pr}.json', 'w'))
open(f'{data}/runs/shard_0.jsonl', 'w').write('\n'.join(lines) + '\n')
env = {**os.environ, 'V3_DATA': data}
r = subprocess.run([sys.executable, f'{P}/4_build_db.py'], capture_output=True, text=True, env=env, cwd=P); print(r.stdout.strip()); assert r.returncode == 0, r.stderr
fin = f'{data}/refminer_v3.db'
r = sh(f'{Tl}/build_tables.py', '--db', fin, '--out', f'{d}/tables'); assert r.returncode == 0
bad = 0
for name, args in (('tables 1-8', [f'{Tl}/verify_tables_1_8.py', '--labels', f'{d}/lab.csv', '--db', fin, '--tables-dir', f'{d}/tables']),
                   ('tables 9-12', [f'{Tl}/verify_tables_9_12.py', '--labels', f'{d}/lab.csv', '--db', fin, '--tables-dir', f'{d}/tables', '--manifest', f'{d}/snap/manifest.json', '--rm-commits', f'{d}/rm.csv.gz'])):
    r = sh(*args); ok = r.returncode == 0 and 'ALL PASS' in r.stdout; print(('PASS' if ok else 'FAIL'), name, '|', r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ''); bad += (not ok)
r = sh(f'{Tl}/make_stats_json.py', '--tables-dir', f'{d}/tables', '--out', f'{d}/stats.json'); ok = r.returncode == 0
import importlib.util; sp = importlib.util.spec_from_file_location('ui', f'{P}/6_ui.py'); ui = importlib.util.module_from_spec(sp); sp.loader.exec_module(ui)
dash = ui.make_dash(json.load(open(f'{d}/stats.json'))); ok = ok and 'error' not in dash and dash['funnel']['agent']['selected'] > 0
print(('PASS' if ok else 'FAIL'), 'stats.json is generated from the CSVs and the UI dashboard reads it', dash.get('error', '')); bad += (not ok)
# negative: a stale / tampered database must FAIL the verifier
shutil.copy(fin, f'{d}/tamper.db'); c = sqlite3.connect(f'{d}/tamper.db'); c.execute("UPDATE pull_requests SET selected=0 WHERE pr_id=(SELECT pr_id FROM pull_requests WHERE selected=1 LIMIT 1)"); c.commit(); c.close()
r = sh(f'{Tl}/verify_tables_9_12.py', '--labels', f'{d}/lab.csv', '--db', f'{d}/tamper.db', '--tables-dir', f'{d}/tables', '--manifest', f'{d}/snap/manifest.json', '--rm-commits', f'{d}/rm.csv.gz')
ok = r.returncode == 1 and 'selection differs' in r.stdout; print(('PASS' if ok else 'FAIL'), 'tampered selection is detected'); bad += (not ok)
c = sqlite3.connect(f'{d}/tamper2.db') if False else None
shutil.copy(fin, f'{d}/tamper2.db'); c = sqlite3.connect(f'{d}/tamper2.db'); c.execute("UPDATE pull_requests SET snapshot_id='other' WHERE pr_id=(SELECT pr_id FROM pull_requests LIMIT 1)"); c.commit(); c.close()
r = sh(f'{Tl}/verify_tables_9_12.py', '--labels', f'{d}/lab.csv', '--db', f'{d}/tamper2.db', '--tables-dir', f'{d}/tables', '--manifest', f'{d}/snap/manifest.json', '--rm-commits', f'{d}/rm.csv.gz')
ok = r.returncode == 1 and 'mixed snapshot' in r.stdout; print(('PASS' if ok else 'FAIL'), 'mixed snapshot is detected'); bad += (not ok)
r = sh(f'{Tl}/build_tables.py', '--db', f'{d}/tamper2.db', '--out', f'{d}/t2'); ok = r.returncode != 0; print(('PASS' if ok else 'FAIL'), 'build_tables refuses a database that is not one snapshot'); bad += (not ok)
sys.exit(1 if bad else 0)
