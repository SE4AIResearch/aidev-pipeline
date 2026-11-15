"""Merge-commit check for the professor: how often do agent-opened PRs contain merge commits, who authors them, and does counting them change the label?
Reads only the collected records (works while the fetch is still running).
  python3 merge_cases.py --fetched ~/labels_v4_work/out_v2 --input ~/labels_v4_work/prs.csv.gz --samples 12 --out merge_cases.txt
"""
import argparse, collections, csv, glob, gzip, json, random, re, sys
from identity import Resolver, norm
csv.field_size_limit(10**9)
ap = argparse.ArgumentParser(); ap.add_argument('--fetched', required=True); ap.add_argument('--input', required=True)
ap.add_argument('--samples', type=int, default=12); ap.add_argument('--out', default='merge_cases.txt'); ap.add_argument('--seed', type=int, default=7)
a = ap.parse_args(); rs = Resolver(); random.seed(a.seed)
url = {}
with gzip.open(a.input, 'rt', encoding='utf-8', newline='') as f:
    for r in csv.DictReader(f): url[str(r['pr_id'])] = r['html_url']
tot = collections.Counter(); kinds = collections.Counter(); cases = collections.defaultdict(list); flips = collections.Counter()
for fn in sorted(glob.glob(a.fetched.rstrip('/') + '/commits_v2_*.jsonl')):
    for line in open(fn, encoding='utf-8'):
        try: j = json.loads(line)
        except Exception: continue
        if j.get('status') != 'ok' or not j.get('commits'): continue
        okind, oname = rs.opener(j.get('pr_author'), j.get('pr_author_type'))
        if okind != 'agent': continue
        tot['agent-opened PRs with complete commit data'] += 1
        base = (j.get('base_ref') or '').strip(); merges = []
        for c in j['commits']:
            head = (c.get('message') or '').split('\n')[0]
            if re.match(r'^\s*Merge ', head):
                par = (c.get('parents') or {}).get('totalCount')
                is_base = bool(re.match(r"^\s*Merge (remote-tracking )?branch '(origin/|upstream/)?" + re.escape(base) + r"'", head, re.I))
                merges.append((c, head, par, is_base))
        if not merges: continue
        tot['agent-opened PRs with at least one commit whose message starts with "Merge "'] += 1
        prim = [rs.identity(c.get('author')) for c in j['commits']]
        non_merge_ids = {id(m[0]) for m in merges}
        ign = [m for m in merges if m[3] and m[2] is not None and m[2] > 1]
        ign_ids = {id(m[0]) for m in ign}
        for c, head, par, is_base in merges:
            ak = rs.identity(c.get('author')); ck = rs.identity(c.get('committer'))
            tot['merge commits total'] += 1
            tot['  ignored (parents>1 and merges the PR base branch)' if id(c) in ign_ids else '  counted as contribution'] += 1
            tot['  parents missing (not fetched)'] += par is None
            kinds[('ignored' if id(c) in ign_ids else 'counted', ak[0] + (':' + ak[1] if ak[0] == 'agent' else ''))] += 1
        def pure(excl):
            ks = [rs.identity(c.get('author')) for c in j['commits'] if id(c) not in excl]
            return bool(ks) and all(k == ('agent', oname) for k in ks)
        a_ign, a_all = pure(ign_ids), pure(set())
        flips[(a_ign, a_all)] += 1
        if ign:
            for m in ign[:1]:
                cases['ignored'].append((j, m, oname))
        for m in merges:
            if id(m[0]) not in ign_ids: cases['counted'].append((j, m, oname)); break
lines = ['MERGE-COMMIT CHECK  (agent-opened PRs, collected so far)', '']
for k_, v in tot.items(): lines.append(f'{v:9d}  {k_}')
lines += ['', 'who is the primary author of the merge commits (ignored/counted, author kind):']
for (st, k_), v in kinds.most_common(): lines.append(f'{v:9d}  {st:8s} {k_}')
lines += ['', 'effect on the AGENT label for PRs that have merge commits:',
          f'{flips[(True, True)]:9d}  agent either way (merge commits authored by the same agent)',
          f'{flips[(True, False)]:9d}  agent only because the base-branch merge is ignored (would leave agent if counted)',
          f'{flips[(False, False)]:9d}  not agent either way (other authors regardless of merges)', '']
for st in ('ignored', 'counted'):
    lines.append(f'--- sample of {st} merge commits ---')
    pool = cases[st]; random.shuffle(pool)
    for j, (c, head, par, is_base), oname in pool[:a.samples]:
        u = (c.get('author') or {}).get('user') or {}; cu = (c.get('committer') or {}).get('user') or {}
        lines.append(f"{url.get(str(j['pr_id']), j['pr_id'])}  opener={j.get('pr_author')}({oname}) base={j.get('base_ref')}")
        lines.append(f"    commit {str(c.get('oid'))[:10]}  parents={par}  base_branch_merge={is_base}  message: {head[:90]}")
        lines.append(f"    author={u.get('login') or (c.get('author') or {}).get('name')}({u.get('__typename')})  committer={cu.get('login') or (c.get('committer') or {}).get('name')}({cu.get('__typename')})")
    lines.append('')
open(a.out, 'w', encoding='utf-8').write('\n'.join(lines)); print('\n'.join(lines))
