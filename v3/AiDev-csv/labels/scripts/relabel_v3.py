import csv, json, re, sys, collections, os
S = os.path.expanduser('~/Desktop/aidev-fresh/v3/stats/')
AI_EXACT = {'copilot-swe-agent','copilot','github-copilot','devin-ai-integration','devin','claude','cursoragent','cursor',
 'google-labs-jules','jules','wildcard-ai-integration','superninja-app','gru-agent','roomote','chatgpt-codex-connector',
 'codegen-sh','sweep-ai','factory-droid','openhands-agent','amazon-q-developer','codex','codex bot','wildcard bot','claude code','devin ai'}
AUTO_RE = re.compile(r'(dependabot|renovate|github-actions|actions-user|dotnet-maestro|pre-commit-ci|mintlify|azure-pipelines|'
 r'calcom-bot|docs-bot|liam-changeset|allcontributors|snyk|greenkeeper|imgbot|lingo\.dev|co-op-translator|airbyte|'
 r'weblate|crowdin|transifex|semantic-release|release-please|changeset|\bbot\b|[-_ ]bot$|bot$|\[bot\])', re.I)
def norm(x): return re.sub(r'\[bot\]$', '', (x or '').strip().lower())
def is_ai(x):
    n = norm(x)
    return n in AI_EXACT or n.replace(' ', '-') in AI_EXACT or bool(re.search(r'(codex|wildcard|claude|copilot|devin|jules|cursoragent)', n) and 'bot' in (x or '').lower()) or n.startswith('claudeai')
def is_auto(x):
    x = x or ''
    return (not is_ai(x)) and bool(AUTO_RE.search(x))
SIG = re.compile(r'(co-authored-by:[^\n]*(claude|anthropic|copilot|cursor|gemini|devin|codex|chatgpt|openai|jules|windsurf|aider|amazon q|noreply@anthropic)'
 r'|generated (with|by) \[?(claude|chatgpt|copilot|codex|gemini|cursor|devin|gpt|an? ai|llm|ai)'
 r'|🤖 generated|claude code|claude\.ai/code|claude-session|claude\.md|\bclaude\b|anthropic|chatgpt\.com/codex|app\.devin\.ai|devin\.ai/session|created by (devin|jules|copilot)'
 r'|ai[- ](generated|assisted|written)|llm[- ]generated|(written|authored) (by|with) (an? )?(ai|llm|claude|chatgpt|copilot))', re.I)
BR = re.compile(r'^(?:[\w.]*-)?(codex|copilot|cursor|devin|claude|jules|agent)[/_-]', re.I)
LB = re.compile(r'^(codex|copilot|cursor|devin|claude|jules)\b', re.I)
CO = re.compile(r'co-authored-by:', re.I)
def classify(r):
    op = r.get('opener') or ''
    cs = r.get('commits') or []
    if not cs: return 'no_commits', False
    au = [c.get('login') or '' for c in cs]
    msgs = [(c.get('message') or '') for c in cs]
    cot = any(CO.search(m) for m in msgs)
    op_ai = is_ai(op) or (op == '' and all(is_ai(a) for a in au))
    if op_ai and all(is_ai(a) for a in au): return 'pure_agent', cot
    op_auto = is_auto(op) or (r.get('opener_type') == 'Bot' and not is_ai(op))
    if (op_auto or is_ai(op)) and all(is_auto(a) or is_ai(a) or (a == op and r.get('opener_type') == 'Bot') for a in au) and not any(is_ai(a) for a in au) and not is_ai(op): return 'automation_nonai', False
    labs = r.get('labels') or []
    if isinstance(labs, str): labs = [x for x in labs.split(';') if x]
    text = ' '.join([r.get('title') or '', r.get('body') or ''] + msgs)
    sig = SIG.search(text) or BR.search(r.get('branch') or '') or any(LB.search(l.strip()) for l in labs)
    if (not op_ai and not op_auto and not any(is_ai(a) or is_auto(a) for a in au) and not sig): return 'pure_human', False
    return 'hybrid', False
def load_records():
    recs = {}
    for line in open(S + 'v3_fetch.jsonl'):
        try: r = json.loads(line)
        except Exception: continue
        k = str(r.get('pr_id', r.get('id')))
        recs[k] = r
    p = S + 'v3_full.json'
    if os.path.exists(p):
        d = json.load(open(p))
        it = d.items() if isinstance(d, dict) else [(str(x.get('pr_id', x.get('id'))), x) for x in d]
        for k, r in it:
            if isinstance(r, dict) and r.get('status', 'ok') == 'ok': recs[str(k)] = r
    return recs
if __name__ == '__main__':
    recs = load_records(); print('fetched records', len(recs))
    out = []; cnt = collections.Counter(); cot = collections.Counter()
    for row in csv.DictReader(open(S + 'v3_final_labels_v2.csv', encoding='utf-8-sig')):
        pid = row['pr_id']; old = row['label']; new = old; flag = ''
        r = recs.get(pid)
        if row['source'] == 'api' and r and r.get('status', 'ok') == 'ok':
            new, c = classify(r); flag = 'yes' if c else 'no'
        elif old in ('pure_agent', 'pure_human') and row['source'] != 'unavailable':
            new = old   # dataset_commits rows kept as is
        if row['source'] == 'unavailable': new = 'deleted'
        out.append([pid, row['group'], new, row['source'], flag, old])
        cnt[(row['group'], new)] += 1
        if new == 'pure_agent' and flag == 'yes': cot[row['group']] += 1
    with open(S + 'v3_final_labels_v3.csv', 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['pr_id','group','label','source','human_cotrailer','old_label']); w.writerows(out)
    labs = ['pure_agent','pure_human','hybrid','automation_nonai','no_commits','deleted']
    groups = sorted({g for g, _ in cnt})
    print('%-14s' % 'group', *['%16s' % l for l in labs], '%10s' % 'total')
    tot = collections.Counter()
    for g in groups:
        vals = [cnt[(g, l)] for l in labs]
        for l, v in zip(labs, vals): tot[l] += v
        print('%-14s' % g, *['%16s' % format(v, ',') for v in vals], '%10s' % format(sum(vals), ','))
    print('%-14s' % 'TOTAL', *['%16s' % format(tot[l], ',') for l in labs], '%10s' % format(sum(tot.values()), ','))
    print('pure_agent with human co-author trailer (would be hybrid if strict):', dict(cot), sum(cot.values()))
    print('wrote', S + 'v3_final_labels_v3.csv')
