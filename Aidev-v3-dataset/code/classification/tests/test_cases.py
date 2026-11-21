"""Offline tests: the professor's cases and the new category rules, run through classify.py + verify_output.py end to end.   python3 tests/test_cases.py   (from labels/)"""
import csv, gzip, json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); S = os.path.join(HERE, '..', 'scripts')

def act(login=None, typ='User', email=None, name=None):
    return {'name': name or login, 'email': email, 'user': {'login': login, '__typename': typ} if login else None}
def cm(i, author, committer=None, msg='fix', parents=1, co=(), oid=''):
    c = {'oid': (f'o{i}' if oid == '' else oid), 'message': msg, 'author': author, 'committer': committer or author, 'authors': {'nodes': list(co)}}
    if parents is not None: c['parents'] = {'totalCount': parents}
    return c
COP = act('Copilot', 'Bot', '198982749+Copilot@users.noreply.github.com'); DEV = act('devin-ai-integration', 'Bot'); GHA = act('github-actions', 'Bot'); HUM = act('alice')
COPU = act('Copilot', 'User', '198982749+Copilot@users.noreply.github.com')   # real data: commit authors are typed User even for the Copilot account
WEB = act('github', None, 'noreply@github.com', 'GitHub')
# id, opener, opener_type, dataset label, commits, body, branch, expected category, expected subtype, [extra]
CASES = [
 (1, 'Copilot', 'Bot', 'Copilot', [cm(1, COP)], '', '', 'agent', 'agent_primary_authored'),
 (2, 'Copilot', 'Bot', 'Copilot', [cm(1, DEV)], '', '', 'unclassified', 'multiple_agents_no_confirmed_human'),     # professor case 1: another agent authored it
 (3, 'Copilot', 'Bot', 'Copilot', [cm(1, GHA)], '', '', 'unclassified', 'automation_only'),                          # case 2
 (4, 'Copilot', 'Bot', 'Copilot', [cm(1, COP), cm(2, GHA)], '', '', 'unclassified', 'agent_and_automation_no_confirmed_human'),   # case 3
 (5, 'renovate', 'Bot', 'Copilot', [cm(1, COP)], '', '', 'unclassified', 'automation_opened_other_authors'),         # case 4: Renovate opener
 (6, 'Copilot', 'Bot', 'Copilot', [cm(1, COP), cm(2, WEB, parents=2, msg="Merge branch 'main' into x")], '', '', 'unclassified', 'unresolved_primary_author'),   # a contributed merge counts: its author is unresolved
 (7, 'Copilot', 'Bot', 'Copilot', [cm(1, act(None, None, None, 'someone'))], '', '', 'unclassified', 'unresolved_primary_author'),
 (8, 'Copilot', 'Bot', 'Copilot', [cm(1, COP, co=[HUM])], '', '', 'agent', 'agent_primary_authored'),                # human co-author credit does not exclude
 (9, 'Copilot', 'Bot', 'Copilot', [cm(1, WEB, COP)], '', '', 'unclassified', 'unresolved_primary_author'),          # committer is not the author
 (10, 'bob', 'User', 'Human', [cm(1, act('boxmoji', 'User'))], '', '', 'human', 'screened_human_allowing_automation'),
 (11, 'bob', 'User', 'Human', [cm(1, HUM, msg='Generated with Claude Code')], '', '', 'human', 'dataset_classified_human'),  # AI evidence: kept as dataset human, flagged
 (12, 'bob', 'User', 'Human', [cm(1, HUM)], 'Summary by CodeRabbit\n* new', '', 'human', 'dataset_classified_human'),
 (13, 'bob', 'User', 'Human', [cm(1, HUM)], 'detects AI-generated content', 'codex/parser-format', 'human', 'screened_human'),   # context / branch name do not exclude
 (14, 'Copilot', 'User', 'Copilot', [cm(1, COP)], '', '', 'agent', 'agent_primary_authored'),                      # reserved login: the Copilot account is an agent whatever type GraphQL reports (same rule for openers and authors)
 (15, 'Copilot', 'Bot', 'Copilot', [cm(1, COP), cm(2, HUM, parents=2, msg="Merge branch 'feature2' into x")], '', '', 'hybrid', 'mixed_primary_authorship'),
 (16, 'Copilot', 'Bot', 'Copilot', [cm(1, COP), cm(2, HUM, parents=2, msg="Merge branch 'main' into x")], '', '', 'hybrid', 'mixed_primary_authorship'),   # human-authored synchronization merge disqualifies Agent
 (17, 'Copilot', 'Bot', 'Copilot', [cm(1, COP)], '', '', 'unclassified', 'incomplete_commit_evidence'),                # GitHub says 2 commits, only 1 read
 (18, 'Copilot', 'Bot', 'Copilot', [cm(1, act('alice', 'User', 'noreply@anthropic.com'))], '', '', 'hybrid', 'mixed_primary_authorship'),  # human login; agent email does not make it an agent
 (19, 'Copilot', 'Bot', 'Copilot', [cm(1, COP, msg='fix\n\nCo-authored-by: alice <5+alice@users.noreply.github.com>')], '', '', 'agent', 'agent_primary_authored'),
 (20, 'carol', 'User', 'OpenAI_Codex', [cm(1, act('carol'))], 'fix a bug', '', 'unclassified', 'dataset_agent_indicated_unresolved_ai'),
 (21, 'carol', 'User', 'Claude_Code', [cm(1, act('carol'), msg='fix\n\nCo-Authored-By: Claude <noreply@anthropic.com>')], '', '', 'hybrid', 'ai_assisted'),
 (22, 'carol', 'User', 'Devin', [cm(1, DEV)], '', '', 'hybrid', 'mixed_primary_authorship'),
 (23, 'Copilot', 'Bot', 'Copilot', [cm(1, COP)], '', '', 'unclassified', 'snapshot_inconsistent', {'head': 'zzz'}),   # head commit not among the collected SHAs
 (24, 'devin-ai-integration', 'User', 'Devin', [cm(1, DEV)], '', '', 'agent', 'agent_primary_authored'),            # Bot account type is not required for a mapped agent
 (25, 'bob', 'User', 'Human', [cm(1, act(None, None, None, 'someone'))], '', '', 'human', 'dataset_classified_human'),   # unresolved author: kept as dataset human, not screened
 (26, 'bob', 'User', 'Human', [cm(1, COP)], '', '', 'human', 'dataset_classified_human'),                            # agent-authored commit inside a dataset-human PR: flagged only
 (27, 'carol', 'User', 'Copilot', [cm(1, act('carol'))], 'Generated with Claude Code', '', 'hybrid', 'ai_assisted'),   # explicit AI attribution in the PR description
 (29, 'Copilot', 'Bot', 'Copilot', [cm(1, COPU), cm(2, COPU)], '', '', 'agent', 'agent_primary_authored'),            # real Copilot commits: login Copilot, type User
 (30, 'Copilot', 'Bot', 'Copilot', [cm(1, COPU), cm(2, HUM)], '', '', 'hybrid', 'mixed_primary_authorship'),
 (31, 'Copilot', 'Bot', 'Copilot', [cm(1, COP), cm(2, COP, parents=2, msg="Merge branch 'main' into x")], '', '', 'agent', 'agent_primary_authored', {}, {'n_merge_commits': '1', 'n_rm_eligible': '1', 'rm_measurement': 'eligible'}),
 (32, 'Copilot', 'Bot', 'Copilot', [cm(1, COP), cm(2, HUM, parents=2, msg="Merge branch 'main' into x\n\nConflicts resolved manually")], '', '', 'hybrid', 'mixed_primary_authorship'),
 (33, 'Copilot', 'Bot', 'Copilot', [cm(1, COP), cm(2, HUM, parents=2, msg="Update from upstream")], '', '', 'hybrid', 'mixed_primary_authorship', {}, {'n_merge_commits': '1'}),   # merges are found by parent count, not by message
 (34, 'bob', 'User', 'Human', [cm(1, HUM)], 'This was not generated with Claude', '', 'human', 'screened_human'),                                     # negated attribution
 (35, 'bob', 'User', 'Human', [cm(1, HUM, msg='fix\n\nCo-authored-by: Devin Smith <devin.smith@example.org>')], '', '', 'human', 'screened_human'),      # a person called Devin is not the agent
 (36, 'bob', 'User', 'Human', [cm(1, HUM)], 'created by airmail maintainers', '', 'human', 'screened_human'),                                       # word boundary: 'ai' inside 'airmail'
 (37, 'Copilot', 'Bot', 'Copilot', [cm(1, COP, parents=None)], '', '', 'agent', 'agent_primary_authored', {}, {'rm_measurement': 'parents_unknown'}),  # classification does not need parent counts; the RM set does
 (38, 'Copilot', 'Bot', 'Copilot', [cm(1, COP)], '', '', 'unclassified', 'strict_metadata_incomplete', {'drop': ['base_oid']}),
 (39, 'Copilot', 'Bot', 'Copilot', [cm(1, COP, oid=None)], '', '', 'unclassified', 'null_commit_oid'),
 (40, 'Copilot', 'Bot', 'Copilot', [cm(1, COP), cm(1, COP)], '', '', 'agent', 'agent_primary_authored', {'total': 1}, {'n_contributed': '1'}),                 # duplicate raw rows are not double counted
 (41, 'Copilot', 'Bot', 'Copilot', [cm(1, COP, parents=2, msg='Merge x')], '', '', 'agent', 'agent_primary_authored', {}, {'rm_measurement': 'no_eligible_nonmerge_commits'}),
 (28, 'carol', 'User', 'Copilot', [cm(1, act('carol'))], 'please review with CodeRabbit, uses LLM', '', 'unclassified', 'dataset_agent_indicated_unresolved_ai'),
]
FLAGS = {19: 'human_coauthors', 10: 'flag_automation_commit', 11: 'flag_ai_commit_message', 12: 'flag_ai_pr_description', 13: 'flag_agent_branch_name', 26: 'dataset_human_with_ai_evidence'}
NOFLAG = {13: 'flag_ai_pr_description'}

d = os.environ.get('KEEP_DIR') or tempfile.mkdtemp()
os.makedirs(d, exist_ok=True)
with gzip.open(f'{d}/prs.csv.gz', 'wt', newline='') as f:
    w = csv.writer(f); w.writerow(['pr_id', 'owner', 'repo', 'number', 'agent', 'user', 'state', 'created_at', 'merged_at', 'src', 'html_url', 'title', 'body'])
    for c in CASES: w.writerow([c[0], 'o', 'r', c[0], c[3], c[1], 'closed', '', '', 'all_pull_request', f'https://github.com/o/r/pull/{c[0]}', 't', c[5]])
os.makedirs(f'{d}/v2')
with open(f'{d}/v2/commits_v2_0of1.jsonl', 'w') as f:
    for c in CASES:
        extra = c[9] if len(c) > 9 else {}
        rec = {'pr_id': c[0], 'status': 'ok', 'schema': 2, 'pr_author': c[1], 'pr_author_type': c[2], 'body': c[5], 'branch': c[6], 'base_ref': 'main', 'base_oid': 'b0', 'collected_at': '2026-01-01T00:00:00Z',
               'head_oid': extra.get('head', c[4][-1]['oid'] or 'h0'), 'total_commits': extra.get('total', len(c[4]) + 1 if c[0] == 17 else len(c[4])), 'commits': c[4]}
        for k in extra.get('drop', []): rec.pop(k)
        f.write(json.dumps(rec) + '\n')
subprocess.run([sys.executable, os.path.join(S, 'classify.py'), '--input', f'{d}/prs.csv.gz', '--fetched', f'{d}/v2', '--dataset-commits', f'{d}/none.gz',
                '--result', f'{d}/out.csv', '--summary', f'{d}/s.txt', '--strict', '--commit-audit', f'{d}/audit.csv.gz', '--rm-commits', f'{d}/rm.csv.gz', '--unmapped', f'{d}/um.csv'], check=True, capture_output=True, cwd=S)
rows = {int(r['pr_id']): r for r in csv.DictReader(open(f'{d}/out.csv'))}
bad = 0
for c in CASES:
    r = rows[c[0]]; ok = (r['category'], r['subtype']) == (c[7], c[8])
    if c[0] in FLAGS: ok = ok and r[FLAGS[c[0]]] == '1'
    if c[0] in NOFLAG: ok = ok and r[NOFLAG[c[0]]] == '0'
    if len(c) > 10: ok = ok and all(r[k] == v for k, v in c[10].items())
    print(('PASS' if ok else 'FAIL'), c[0], r['category'], r['subtype'], '|', r['reason'][:60]); bad += (not ok)
v = subprocess.run([sys.executable, os.path.join(S, 'verify_output.py'), '--classified', f'{d}/out.csv', '--audit', f'{d}/audit.csv.gz', '--strict'], capture_output=True, text=True)
print(v.stdout.strip()); bad += v.returncode
sys.exit(1 if bad else 0)
