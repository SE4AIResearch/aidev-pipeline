"""Negative tests: verify_output.py must FAIL when evidence is absent or inconsistent.   python3 tests/test_verifier.py   (from labels/)"""
import csv, gzip, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); S = os.path.join(HERE, '..', 'scripts')
base = tempfile.mkdtemp(); subprocess.run([sys.executable, os.path.join(HERE, 'test_cases.py')], env={**os.environ, 'KEEP_DIR': base}, check=True, capture_output=True)
def load():
    rows = list(csv.DictReader(open(f'{base}/out.csv', encoding='utf-8'))); au = list(csv.DictReader(gzip.open(f'{base}/audit.csv.gz', 'rt', encoding='utf-8')))
    return rows, au
def save(rows, au, d):
    os.makedirs(d, exist_ok=True)
    with open(f'{d}/out.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
    with gzip.open(f'{d}/audit.csv.gz', 'wt', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, au[0].keys()); w.writeheader(); w.writerows(au)
def run(d): return subprocess.run([sys.executable, os.path.join(S, 'verify_output.py'), '--classified', f'{d}/out.csv', '--audit', f'{d}/audit.csv.gz', '--strict'], capture_output=True, text=True).returncode
def case(name, mut):
    rows, au = load(); rows, au = mut(rows, au); d = tempfile.mkdtemp(); save(rows, au, d); rc = run(d)
    print(('PASS' if rc == 1 else 'FAIL'), name); return rc != 1
def drop_audit(rows, au): return rows, [a for a in au if a['pr_id'] != '1']                                                   # PR 1 loses its audit rows
def blank_snap(rows, au):
    for r in rows:
        if r['pr_id'] == '1': r['snapshot_consistent'] = ''
    return rows, au
def bad_counter(rows, au):
    for r in rows:
        if r['pr_id'] == '1': r['n_contributed'] = '5'
    return rows, au
def bad_pair(rows, au):
    rows[0]['subtype'] = 'made_up_subtype'; return rows, au
def dup_id(rows, au): return rows + [dict(rows[0])], au
def zero(rows, au): return [r for r in rows if r['category'] == 'unclassified' and r['subtype'] != 'dataset_agent_indicated_unresolved_ai'], au
def merge_cnt(rows, au):
    for r in rows:
        if r['pr_id'] == '31': r['n_merge_commits'] = '0'
    return rows, au
def human_commit_in_agent(rows, au):
    for a in au:
        if a['pr_id'] == '1': a['primary_kind'] = 'human_account'
    return rows, au
bad = 0
for name, m in [('missing audit rows', drop_audit), ('blank strict snapshot flag', blank_snap), ('inconsistent counter', bad_counter), ('invalid category/subtype pair', bad_pair),
                ('duplicate pr_id', dup_id), ('zero checked rows', zero), ('merge counter mismatch', merge_cnt), ('human-authored commit under an Agent label', human_commit_in_agent)]:
    bad += case(name, m)
sys.exit(1 if bad else 0)
