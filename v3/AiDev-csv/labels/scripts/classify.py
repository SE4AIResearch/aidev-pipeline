"""Classify every v3 PR as pure_agent / pure_human / hybrid (or unclassifiable) from the fetched commits.
  python3 classify.py --input prs.csv.gz --fetched out --result v3_classified.csv      (full run)
  python3 classify.py --input prs.csv.gz --fetched out --check                         (exit 0 when every PR has a record)

Definition (yours): hybrid = a human AND an agent were both involved (e.g. human opened the PR, agent made the commits).
  agent involved : dataset says an agent, opener is an AI account, any commit author/co-author is AI, AI branch, AI signature.
  human involved : opener is a human account, or any commit is authored by a human account.
  Human Co-authored-by trailers on agent commits are NOT counted as human involvement (recorded in human_cotrailer).
  verified = decided from the real commit list; inferred = PR-level evidence only (deleted PR, no commits, fetch failed).
"""
import argparse, csv, glob, gzip, json, re, sys, collections

csv.field_size_limit(10**9)
AI_EXACT = {'copilot-swe-agent', 'copilot', 'github-copilot', 'devin-ai-integration', 'devin', 'claude', 'cursoragent', 'cursor', 'cursor agent',
            'google-labs-jules', 'jules', 'wildcard-ai-integration', 'superninja-app', 'gru-agent', 'roomote', 'chatgpt-codex-connector',
            'codegen-sh', 'sweep-ai', 'factory-droid', 'openhands-agent', 'openhands', 'amazon-q-developer', 'codex', 'claude code', 'devin ai', 'claudeai', 'aider'}
AI_EMAIL = re.compile(r'(noreply@anthropic\.com|copilot|devin-ai-integration|cursoragent|@cursor\.com|noreply@openai\.com|chatgpt-codex|codex@|google-labs-jules|swe-agent|openhands|amazon-q|aider@)', re.I)
AUTO_RE = re.compile(r'(dependabot|renovate|github-actions|actions-user|dotnet-maestro|pre-commit-ci|mintlify|azure-pipelines|calcom-bot|docs-bot|'
                     r'liam-changeset|allcontributors|snyk|greenkeeper|imgbot|lingo\.dev|co-op-translator|airbyte|weblate|crowdin|transifex|semantic-release|'
                     r'release-please|changeset|\bbot\b|[-_ ]bot$|bot$|\[bot\])', re.I)
NEUTRAL = {'github', 'web-flow', 'noreply@github.com'}
TRAILER_AI = re.compile(r'co-authored-by:[^\n]*(claude|anthropic|copilot|cursor|gemini|devin|codex|chatgpt|openai|jules|windsurf|aider|amazon q|openhands)', re.I)
TRAILER_ANY = re.compile(r'co-authored-by:', re.I)
SIG = re.compile(r'(generated (with|by) \[?(claude|chatgpt|copilot|codex|gemini|cursor|devin|gpt|an? ai|llm|ai)|🤖 generated|claude\.ai/code|claude-session|'
                 r'chatgpt\.com/codex|app\.devin\.ai|devin\.ai/session|created by (devin|jules|copilot)|ai[- ](generated|assisted|written)|llm[- ]generated|'
                 r'(written|authored) (by|with) (an? )?(ai|llm|claude|chatgpt|copilot))', re.I)
BR = re.compile(r'^(?:[\w.]*-)?(codex|copilot|cursor|devin|claude|jules|agent)[/_-]', re.I)


def norm(x): return re.sub(r'\[bot\]$', '', (x or '').strip().lower())


def is_ai(login=None, name=None, email=None):
    for v in (login, name):
        n = norm(v)
        if n and (n in AI_EXACT or n.replace(' ', '-') in AI_EXACT or re.fullmatch(r'(codex|claude|copilot|devin|jules|cursor)[ -]?(bot|agent|ai|code)?', n)):
            return True
    return bool(email and AI_EMAIL.search(email))


def is_auto(*vals):
    return any(v and AUTO_RE.search(v) for v in vals)


def ident(p):
    p = p or {}
    return ((p.get('user') or {}).get('login'), p.get('name'), p.get('email'))


def who(p):
    """'ai' | 'auto' | 'neutral' | 'human' for one commit identity."""
    login, name, email = ident(p)
    if is_ai(login, name, email): return 'ai'
    if is_auto(login, name): return 'auto'
    if norm(login) in NEUTRAL or norm(name) in NEUTRAL or (email or '').lower() in NEUTRAL: return 'neutral'
    return 'human'


def decide(agent_sig, human_sig):
    if agent_sig and human_sig: return 'hybrid'
    if agent_sig: return 'pure_agent'
    if human_sig: return 'pure_human'
    return 'unclassifiable'


def pr_level(row):
    """Evidence available without commits."""
    opener = row.get('user') or ''
    text = (row.get('title') or '') + ' ' + (row.get('body') or '')
    ds_agent = (row.get('agent') or '').strip().lower() not in ('', 'human', 'nan')
    op_ai = is_ai(login=opener)
    op_auto = (not op_ai) and is_auto(opener)
    agent_sig = ds_agent or op_ai or bool(SIG.search(text)) or bool(TRAILER_AI.search(text))
    human_sig = (not op_ai) and (not op_auto) and bool(opener)
    return agent_sig, human_sig, op_auto, ds_agent


def from_record(row, rec):
    """Verified classification from the fetched commits. Returns (category, reason, counts)."""
    cs = rec.get('commits') or []
    opener = rec.get('pr_author') or row.get('user') or ''
    opener_type = rec.get('pr_author_type')
    pl_agent, _, _, ds_agent = pr_level(row)
    op_ai = is_ai(login=opener)
    op_auto = (not op_ai) and (is_auto(opener) or opener_type == 'Bot')
    kinds = collections.Counter()
    cotrailer_human = ai_trailer = False
    for c in cs:
        k = who(c.get('author'))
        if k == 'neutral':                                   # committed through the web UI: look at the committer instead
            k = who(c.get('committer'))
            if k == 'neutral': k = 'human'
        kinds[k] += 1
        for a in ((c.get('authors') or {}).get('nodes') or []):
            if who(a) == 'ai': ai_trailer = True
        m = c.get('message') or ''
        if TRAILER_AI.search(m): ai_trailer = True
        if TRAILER_ANY.search(m) and not TRAILER_AI.search(m): cotrailer_human = True
    branch_ai = bool(BR.search(rec.get('branch') or ''))
    text = (row.get('title') or '') + ' ' + (row.get('body') or '')
    agent_sig = bool(ds_agent or op_ai or kinds['ai'] or ai_trailer or branch_ai or SIG.search(text))
    human_sig = bool(kinds['human'] or (not op_ai and not op_auto and opener))
    if op_auto and not agent_sig and not kinds['human']:
        return 'unclassifiable', 'automation bot (non-AI)', kinds, cotrailer_human
    why = []
    if ds_agent: why.append('dataset agent=' + (row.get('agent') or ''))
    if op_ai: why.append('AI opener')
    elif opener and not op_auto: why.append('human opener')
    if kinds['ai']: why.append(f"{kinds['ai']} AI-authored commit(s)")
    if kinds['human']: why.append(f"{kinds['human']} human-authored commit(s)")
    if ai_trailer: why.append('AI co-author trailer')
    if branch_ai: why.append('agent branch name')
    return decide(agent_sig, human_sig), '; '.join(why), kinds, cotrailer_human


def load_fetched(folder):
    recs = {}
    for f in sorted(glob.glob(folder.rstrip('/') + '/commits_*.jsonl')):
        for line in open(f, encoding='utf-8'):
            try: j = json.loads(line)
            except Exception: continue
            old = recs.get(str(j['pr_id']))
            if old is None or j.get('status') in ('ok', 'not_found') or old.get('status') not in ('ok', 'not_found'):
                recs[str(j['pr_id'])] = j
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', required=True); ap.add_argument('--fetched', required=True)
    ap.add_argument('--result', default='v3_classified.csv'); ap.add_argument('--check', action='store_true')
    ap.add_argument('--dataset-commits', default='pr_commits.csv.gz', help='dataset commit table, used when GitHub no longer has the PR')
    a = ap.parse_args()
    recs = load_fetched(a.fetched)
    good = {k for k, v in recs.items() if v.get('status') in ('ok', 'not_found')}
    if a.check:
        total = missing = 0
        with gzip.open(a.input, 'rt', encoding='utf-8', newline='') as f:
            for r in csv.DictReader(f):
                total += 1
                if str(r['pr_id']) not in good: missing += 1
        print(f'{total - missing}/{total} PRs fetched, {missing} missing')
        sys.exit(0 if missing == 0 else 1)
    dc = {}
    try:
        with gzip.open(a.dataset_commits, 'rt', encoding='utf-8', newline='') as f:
            for r in csv.DictReader(f):
                dc.setdefault(str(r['pr_id']), []).append({
                    'author': {'name': r['author'], 'email': None, 'user': {'login': r['author']}},
                    'committer': {'name': r['committer'], 'email': None, 'user': {'login': r['committer']}},
                    'authors': {'nodes': []}, 'message': r['message']})
        print('dataset commits loaded for', len(dc), 'PRs')
    except FileNotFoundError:
        print('no dataset commit file; deleted PRs will be inferred only')
    stats = collections.Counter()
    with gzip.open(a.input, 'rt', encoding='utf-8', newline='') as f, open(a.result, 'w', newline='', encoding='utf-8') as o:
        w = csv.writer(o)
        w.writerow(['pr_id', 'github_url', 'agent_dataset', 'opener', 'category', 'confidence', 'reason', 'n_commits', 'ai_commits', 'human_commits', 'human_cotrailer'])
        for r in csv.DictReader(f):
            rec = recs.get(str(r['pr_id']))
            if rec and rec.get('status') == 'ok' and (rec.get('commits')):
                cat, why, kinds, cot = from_record(r, rec); conf = 'verified'; n = len(rec['commits'])
                ai, hu = kinds['ai'], kinds['human']
            elif str(r['pr_id']) in dc:
                rec2 = {'status': 'ok', 'pr_author': None, 'branch': None, 'commits': dc[str(r['pr_id'])]}
                cat, why, kinds, cot = from_record(r, rec2); why += '; commits from the dataset table (GitHub no longer has the PR)'
                conf = 'verified_dataset'; n = len(rec2['commits']); ai, hu = kinds['ai'], kinds['human']
            else:
                ag, hu_s, op_auto, _ = pr_level(r)
                if op_auto and not ag: cat, why = 'unclassifiable', 'automation bot (non-AI)'
                else:
                    cat = decide(ag, hu_s)
                    why = {None: 'not fetched', 'not_found': 'PR/repo deleted or private', 'ok': 'no commits'}.get(rec.get('status') if rec else None, 'fetch failed') + '; PR-level evidence only'
                conf = 'inferred'; n = ai = hu = 0; cot = False
            stats[(cat, conf)] += 1
            w.writerow([r['pr_id'], r['html_url'], r['agent'], r['user'], cat, conf, why, n, ai, hu, int(bool(cot))])
    tot = sum(stats.values())
    print('PRs classified:', tot)
    for (cat, conf), n in sorted(stats.items()): print(f'  {cat:15s} {conf:9s} {n:8d}  ({100*n/tot:.1f}%)')


if __name__ == '__main__':
    main()
