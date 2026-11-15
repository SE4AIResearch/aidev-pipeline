"""Random manual-review sample, stratified by (category/subtype, dataset label). Empty verdict columns for the reviewer.
  python3 review_sample.py --classified v3_classified.csv --fetched out_v2 --out v3_manual_review_sample.csv [--n 50]
Default strata: dataset_agent_indicated_unresolved_ai (n per dataset label), ai_assisted (n per label), screened_human (n), mixed_primary_authorship (n per label).
For each PR: link, opener, who authored every commit, trailers, attribution evidence, title and the start of the description, so it can be judged in a minute.
Reviewer fills `reviewer_verdict` (ai_produced / human_only / cannot_tell) and `notes`.
"""
import argparse, collections, csv, glob, json, random, re, sys
csv.field_size_limit(10**9)
ap = argparse.ArgumentParser(); ap.add_argument('--classified', required=True); ap.add_argument('--fetched', required=True)
ap.add_argument('--out', default='v3_manual_review_sample.csv'); ap.add_argument('--n', type=int, default=50); ap.add_argument('--seed', type=int, default=11)
ap.add_argument('--subtypes', default='dataset_agent_indicated_unresolved_ai,ai_assisted,screened_human,screened_human_allowing_automation,mixed_primary_authorship')
a = ap.parse_args(); random.seed(a.seed); want = set(a.subtypes.split(','))
strata = collections.defaultdict(list)
for r in csv.DictReader(open(a.classified, encoding='utf-8')):
    if r['subtype'] in want: strata[(r['subtype'], r['agent_dataset'])].append(r)
pick = {}
for key, rows in sorted(strata.items()):
    random.shuffle(rows)
    for r in rows[:a.n]: pick[r['pr_id']] = r
    print(f'{key[0]:45s} {key[1]:14s} population {len(rows):8d}  sampled {min(a.n, len(rows))}')
rec = {}
for fn in sorted(glob.glob(a.fetched.rstrip('/') + '/commits_v2_*.jsonl')):
    for line in open(fn, encoding='utf-8'):
        try: j = json.loads(line)
        except Exception: continue
        if str(j.get('pr_id')) in pick: rec[str(j['pr_id'])] = j
TR = re.compile(r'^(co-authored-by:.*|.*(generated (with|by)|claude\.ai/code|chatgpt\.com/codex|devin\.ai).*)$', re.I | re.M)
with open(a.out, 'w', newline='', encoding='utf-8') as o:
    w = csv.writer(o)
    w.writerow(['pr_id', 'url', 'category', 'subtype', 'dataset_label', 'opener', 'opener_type', 'n_commits', 'commit_authors', 'first_commit_message', 'trailers_and_attribution_lines',
                'ai_evidence', 'title', 'description_start', 'reviewer_verdict', 'notes'])
    for k, r in pick.items():
        j = rec.get(k, {}); cs = j.get('commits') or []
        who = collections.Counter(((c.get('author') or {}).get('user') or {}).get('login') or (c.get('author') or {}).get('name') or '?' for c in cs)
        lines = []
        for c in cs: lines += [m.group(0).strip()[:160] for m in TR.finditer(c.get('message') or '')]
        body = (j.get('body') or '')
        w.writerow([k, r['github_url'], r['category'], r['subtype'], r['agent_dataset'], r['opener'], r['opener_type'], len(cs),
                    '; '.join(f'{n}x{m}' for m, n in who.most_common(6)), ((cs[0].get('message') if cs else '') or '')[:300].replace('\n', ' | '),
                    ' || '.join(dict.fromkeys(lines))[:600], r['ai_evidence'], (j.get('title') or '')[:200], body[:400].replace('\n', ' | '), '', ''])
print('wrote', a.out, len(pick), 'PRs')
