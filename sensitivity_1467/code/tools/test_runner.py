"""Offline test of 3_run_refminer.py + 4_build_db.py with a STUB RefactoringMiner and real local git repositories.   python3 tools/test_runner.py   (from the folder root)
Checks: merge commits are never analysed (parent count), each commit runs against its own parent (-c), failures give partial/error (never ok), a stale parent count gives
membership_inconsistent, verified reuse of a stored result, a result with the wrong commit set is NOT reused / NOT loaded."""
import json, os, sqlite3, subprocess, sys, tempfile, textwrap
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); P = os.path.join(ROOT, 'pipeline')
T = tempfile.mkdtemp(); env = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}
def g(cwd, *a): return subprocess.run(['git', '-C', cwd, *a], capture_output=True, text=True, env=env, check=True).stdout.strip()
w = f'{T}/work'; os.makedirs(w); g(w, 'init', '-q', '-b', 'main')
def commit(f, txt, msg):
    open(f'{w}/{f}', 'a').write(txt); g(w, 'add', '.'); g(w, 'commit', '-q', '-m', msg); return g(w, 'rev-parse', 'HEAD')
base = commit('a.py', 'x=1\n', 'base')
g(w, 'checkout', '-q', '-b', 'pr1'); c1 = commit('a.py', 'y=1\n', 'c1'); c2 = commit('a.py', 'z=1\n', 'c2')
g(w, 'checkout', '-q', 'main'); side = commit('b.py', 's=1\n', 'side')
g(w, 'checkout', '-q', 'pr1'); g(w, 'merge', '-q', '--no-edit', 'main'); m = g(w, 'rev-parse', 'HEAD')          # merge commit (2 parents) on the PR branch
g(w, 'checkout', '-q', '-b', 'pr2', base); d1 = commit('c.py', 'q=1\n', 'd1')
g(w, 'checkout', '-q', '-b', 'pr3', base); e1 = commit('e.py', '1\n', 'e1'); e2 = commit('e.py', '2\n', 'e2')
g(w, 'checkout', '-q', '-b', 'pr4', base); f1 = commit('f.py', '1\n', 'f1')
bare = f'{T}/remote/o/r.git'; os.makedirs(os.path.dirname(bare)); subprocess.run(['git', 'clone', '-q', '--bare', w, bare], check=True, env=env)
for n, sha in ((1, m), (2, d1), (3, e2), (4, f1)): g(bare, 'update-ref', f'refs/pull/{n}/head', sha)
stub = f'{T}/RefactoringMiner'; fail = f'{T}/fail.txt'; open(fail, 'w').write(e2 + '\n'); calls = f'{T}/calls.txt'
open(stub, 'w').write(textwrap.dedent(f'''#!{sys.executable}
import sys, json
a = sys.argv[1:]; assert a[0] == '-c', a            # per-commit analysis only
repo, sha, out = a[1], a[2], a[4]
open({calls!r}, 'a').write(sha + '\\n')
if sha in open({fail!r}).read().split(): sys.exit(1)
json.dump({{'commits': [{{'sha1': sha, 'url': 'u/' + sha, 'refactorings': [{{'type': 'Extract Method', 'description': 'd', 'leftSideLocations': [{{'filePath': 'a.py', 'startLine': 1}}], 'rightSideLocations': [{{'filePath': 'a.py', 'startLine': 2}}]}}]}}]}}, open(out, 'w'))
'''))
os.chmod(stub, 0o755)
data = f'{T}/data'; os.makedirs(data); os.environ.update(V3_DATA=data, V3_REMOTE=f'{T}/remote/{{repo}}.git')
sys.path.insert(0, P); import common
con = common.connect(f'{data}/refminer_v3.db')
for i in (1, 2, 3, 4):
    con.execute("INSERT INTO pull_requests(pr_id,version,label,author_type,repo,pr_number,language,selected) VALUES (?,?,?,?,?,?,?,1)", (i, 'v3', 'pure_agent', 'agent', 'o/r', i, 'Python'))
exp = {1: [(c1, 1), (c2, 1)], 2: [(d1, 1)], 3: [(e1, 1), (e2, 1)], 4: [(f1, 2)]}      # PR 4: the snapshot claims 2 parents, git says 1
for k, v in exp.items():
    for oid, pc in v: con.execute('INSERT INTO rm_commits VALUES (?,?,?)', (k, oid, pc))
for i, n in ((1, 2), (2, 1), (3, 2), (4, 1)): con.execute('UPDATE pull_requests SET n_rm_eligible=?, n_contributed=? WHERE pr_id=?', (n, n, i))
con.commit(); con.close()
raw = f'{data}/raw'; os.makedirs(raw)
# a stored OLD result for PR 2 with the correct commit set (-> verified reuse) and one for PR 4 with a wrong commit set (-> must not be reused)
json.dump({'commits': [{'sha1': d1, 'url': 'old', 'refactorings': []}]}, open(f'{raw}/2.json', 'w'))
json.dump({'commits': [{'sha1': f1, 'refactorings': []}, {'sha1': m, 'refactorings': []}]}, open(f'{raw}/4.json', 'w'))
r = subprocess.run([sys.executable, f'{P}/3_run_refminer.py', '--bin', stub, '--clone-dir', f'{T}/clones', '--workers', '1'], capture_output=True, text=True, cwd=P, env=os.environ)
print(r.stdout[-1500:], r.stderr[-800:]) if r.returncode else None
r2 = subprocess.run([sys.executable, f'{P}/4_build_db.py'], capture_output=True, text=True, cwd=P, env=os.environ); print(r2.stdout.strip()); 
runs = {int(json.loads(l)['pr_id']): json.loads(l) for l in open(f'{data}/runs/shard_0.jsonl')}
db = sqlite3.connect(f'{data}/refminer_v3.db')
st = {a: b for a, b in db.execute('SELECT pr_id, status FROM pull_requests')}
called = open(calls).read().split()
bad = 0
def check(name, ok):
    global bad; print(('PASS' if ok else 'FAIL'), name); bad += (not ok)
check('PR1 ok: both single-parent commits analysed', st[1] == 'ok')
check('merge commit never analysed (parent count)', m not in called and side not in called)
check('PR2 reused a verified stored result (stub not called for it)', st[2] == 'ok' and d1 not in called and runs[2]['message'] == 'reused_verified')
check('PR3 partial: one commit failed -> not ok', st[3] == 'partial' and 'failed' in runs[3]['message'])
check('PR4 stale parent count -> membership_inconsistent, wrong stored result not reused', st[4] == 'membership_inconsistent')
a = {r[0]: r[1:] for r in db.execute('SELECT pr_id, attempted, rm_complete, analysed, n_commits FROM pull_requests')}
check('attempted/complete/analysed flags', a[1] == (1, 1, 1, 2) and a[3] == (1, 0, 0, 0) and a[4][2] == 0)
check('commit rows only for the measurement set', {r[0] for r in db.execute('SELECT sha FROM commits')} == {c1, c2, d1})   # partial PR 3 loads nothing
# a stored result with extra commit must not load
json.dump({'commits': [{'sha1': d1, 'refactorings': []}, {'sha1': m, 'refactorings': []}]}, open(f'{raw}/2.json', 'w'))
subprocess.run([sys.executable, f'{P}/4_build_db.py'], capture_output=True, text=True, cwd=P, env=os.environ)
check('result with a different commit set is rejected by the loader', sqlite3.connect(f'{data}/refminer_v3.db').execute('SELECT status FROM pull_requests WHERE pr_id=2').fetchone()[0] == 'membership_inconsistent')
sys.exit(1 if bad else 0)
