"""Independent re-check of v3_classified.csv against the per-commit audit file. Exit code 1 if ANY row violates its definition.
  python3 verify_output.py --classified v3_classified.csv --audit v3_commit_audit.csv.gz [--strict]
It does NOT import classify.py: it re-derives, from the raw per-commit rows, that
  agent        : opener mapped to an agent, complete schema-2 GitHub evidence, >=1 counted commit, EVERY counted commit has that agent as primary author, no other-kind counters
  hybrid mixed : agent opener + >=1 counted human/account-authored commit, or non-agent opener + >=1 counted agent-authored commit
  hybrid ai    : complete evidence, opener not an agent, an ai_evidence value is recorded, no agent-authored commit
  screened_human: dataset Human label, complete schema-2 evidence, human-associated opener, no agent-authored commit, no unresolved author, no ai_evidence
  unclassified/dataset_agent_indicated_unresolved_ai: opener not an agent, dataset label is an agent, no ai_evidence, no agent-authored commit
"""
import argparse, collections, csv, gzip, sys
csv.field_size_limit(10**9)
ap = argparse.ArgumentParser(); ap.add_argument('--classified', required=True); ap.add_argument('--audit', required=True); ap.add_argument('--strict', action='store_true')
a = ap.parse_args()
chk = {}
for r in csv.DictReader(open(a.classified, encoding='utf-8')):
    key = (r['category'], r['subtype'])
    if key == ('agent', 'agent_primary_authored') or key == ('hybrid', 'mixed_primary_authorship') or key[1] in ('ai_assisted', 'screened_human', 'screened_human_allowing_automation', 'dataset_agent_indicated_unresolved_ai'):
        chk[r['pr_id']] = r
cnt = collections.Counter((r['category'], r['subtype']) for r in chk.values())
print('rows to verify:', dict(cnt))
counted = collections.defaultdict(list)
with gzip.open(a.audit, 'rt', encoding='utf-8', newline='') as f:
    for r in csv.DictReader(f):
        if r['pr_id'] in chk and r['counted'] == '1': counted[r['pr_id']].append(r)
bad = collections.Counter(); ex = {}
def fail(k, why): bad[why] += 1; ex.setdefault(why, k)
for k, r in chk.items():
    cs = counted.get(k, []); sub = r['subtype']; n = lambda c: int(r[c] or 0)
    agent_commits = [c for c in cs if c['primary_kind'] == 'agent']; human_commits = [c for c in cs if c['primary_kind'] in ('human_account', 'account')]
    complete = r['evidence_source'] == 'github_graphql' and r['completeness'] == 'complete'
    if sub != 'dataset_agent_indicated_unresolved_ai' and not complete: fail(k, 'evidence not a complete GitHub collection')
    if a.strict and sub != 'dataset_agent_indicated_unresolved_ai' and r['schema_version'] != '2': fail(k, 'not a schema-2 record')
    if r['snapshot_consistent'] == '0': fail(k, 'head commit missing from collected commits')
    if sub == 'agent_primary_authored':
        if not r['opener_agent']: fail(k, 'agent opener not mapped')
        if not cs: fail(k, 'no counted commit')
        if len(cs) != n('n_contributed'): fail(k, 'counted commits != n_contributed')
        if any(c['primary_kind'] != 'agent' or c['primary_label'] != r['opener_agent'] for c in cs): fail(k, 'a counted commit is not primarily authored by the opener agent')
        if len({c['oid'] for c in cs}) != len(cs): fail(k, 'duplicate commit OID')
        if n('n_other_agent') or n('n_automation') or n('n_human_account') or n('n_account') or n('n_unresolved'): fail(k, 'non-same-agent counters not zero')
    elif sub == 'mixed_primary_authorship':
        if r['opener_agent'] and not human_commits: fail(k, 'agent-opened hybrid without a human-authored counted commit')
        if not r['opener_agent'] and not agent_commits: fail(k, 'human-opened hybrid without an agent-authored counted commit')
    elif sub == 'ai_assisted':
        if r['opener_agent'] or agent_commits: fail(k, 'ai_assisted row should have a human opener and no agent-authored commit')
        if not r['ai_evidence']: fail(k, 'ai_assisted without recorded evidence')
    elif sub in ('screened_human', 'screened_human_allowing_automation'):
        if r['agent_dataset'].lower() != 'human': fail(k, 'screened human without dataset Human label')
        if r['opener_agent'] or r['opener_kind'] not in ('human_account', 'account'): fail(k, 'screened human opener not human-associated')
        if agent_commits or n('n_unresolved') or r['ai_evidence']: fail(k, 'screened human with agent commit / unresolved author / AI evidence')
        if sub == 'screened_human' and n('n_automation'): fail(k, 'automation commit in plain screened_human')
    elif sub == 'dataset_agent_indicated_unresolved_ai':
        if r['agent_dataset'].lower() == 'human' or r['opener_agent'] or agent_commits or r['ai_evidence']: fail(k, 'dataset_agent_indicated row has agent opener / agent commit / AI evidence / Human label')
print('violations:', sum(bad.values()))
for w, n_ in bad.items(): print(f'  {n_:7d}  {w}   e.g. pr_id {ex[w]}')
print('VERIFIED: every checked PR satisfies its definition' if not bad else 'FAILED')
sys.exit(1 if bad else 0)
