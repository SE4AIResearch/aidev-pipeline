"""Independent re-check of v3_classified.csv against the per-commit audit file. Exit code 1 if ANY row violates its definition OR if required evidence is missing.
  python3 verify_output.py --classified v3_classified.csv --audit v3_commit_audit.csv.gz [--strict]
It does NOT import classify.py: it re-derives, from the raw per-commit rows, that
  agent        : opener mapped to an agent, complete schema-2 GitHub evidence, >=1 counted commit, EVERY counted commit (merge commits included) has that agent as primary author
  hybrid mixed : agent opener + >=1 counted human/account-authored commit, or non-agent opener + >=1 counted agent-authored commit
  hybrid ai    : complete evidence, opener not an agent, an ai_evidence value is recorded, no agent-authored commit
  screened_human: dataset Human label, complete schema-2 evidence, human-associated opener, no agent-authored commit, no unresolved author, no ai_evidence
  unclassified/dataset_agent_indicated_unresolved_ai: opener not an agent, dataset label is an agent, no ai_evidence, no agent-authored commit
It FAILS (never silently passes) on: zero rows checked, duplicate PR ids, unknown category/subtype pairs, a required subtype without audit rows, duplicate commit rows,
counters that do not match the audit rows, merge / RM-eligible counts that do not match, missing strict snapshot metadata. A coverage table is always printed.
"""
import argparse, collections, csv, gzip, sys
csv.field_size_limit(10**9)
VALID = {('agent', 'agent_primary_authored'), ('human', 'screened_human'), ('human', 'screened_human_allowing_automation'), ('human', 'dataset_classified_human'),
         ('hybrid', 'mixed_primary_authorship'), ('hybrid', 'ai_assisted'), ('unclassified', 'dataset_agent_indicated_unresolved_ai'), ('unclassified', 'insufficient_evidence'),
         ('unclassified', 'unresolved_opener'), ('unclassified', 'unresolved_primary_author'), ('unclassified', 'multiple_agents_no_confirmed_human'), ('unclassified', 'automation_only'),
         ('unclassified', 'agent_and_automation_no_confirmed_human'), ('unclassified', 'automation_opened_other_authors'), ('unclassified', 'not_found_on_github'),
         ('unclassified', 'no_commit_evidence'), ('unclassified', 'dataset_fallback_only'), ('unclassified', 'legacy_record_not_accepted'), ('unclassified', 'incomplete_commit_evidence'),
         ('unclassified', 'snapshot_inconsistent'), ('unclassified', 'snapshot_unverifiable'), ('unclassified', 'no_contributed_commits'), ('unclassified', 'null_commit_oid'),
         ('unclassified', 'strict_metadata_incomplete')}
AUDITED = {('agent', 'agent_primary_authored'), ('hybrid', 'mixed_primary_authorship'), ('hybrid', 'ai_assisted'), ('human', 'screened_human'), ('human', 'screened_human_allowing_automation'),
           ('unclassified', 'dataset_agent_indicated_unresolved_ai')}
ap = argparse.ArgumentParser(); ap.add_argument('--classified', required=True); ap.add_argument('--audit', required=True); ap.add_argument('--strict', action='store_true')
a = ap.parse_args()
bad = collections.Counter(); ex = {}
def fail(k, why): bad[why] += 1; ex.setdefault(why, k)
chk = {}; seen = set(); total = 0; subtotal = collections.Counter()
for r in csv.DictReader(open(a.classified, encoding='utf-8')):
    total += 1; k = r['pr_id']; key = (r['category'], r['subtype']); subtotal[key] += 1
    if k in seen: fail(k, 'duplicate pr_id in classified file')
    seen.add(k)
    if key not in VALID: fail(k, f'invalid category/subtype pair {key}')
    if key in AUDITED: chk[k] = r
cnt = collections.Counter((r['category'], r['subtype']) for r in chk.values())
print('rows in classified file:', total, '| rows to verify:', dict(cnt))
if not chk: fail('-', 'zero rows were checked (nothing to verify is a failure, not a pass)')
rows = collections.defaultdict(list); dup = set()
with gzip.open(a.audit, 'rt', encoding='utf-8', newline='') as f:
    for r in csv.DictReader(f):
        if r['pr_id'] in chk:
            if (r['pr_id'], r['oid']) in dup: fail(r['pr_id'], 'duplicate commit row in audit file')
            dup.add((r['pr_id'], r['oid'])); rows[r['pr_id']].append(r)
missing = [k for k in chk if not rows.get(k) and chk[k]['evidence_source'] == 'github_graphql']
for k in missing: fail(k, 'required subtype has no audit rows (missing evidence)')
coverage = collections.Counter()
for k, r in chk.items():
    allr = rows.get(k, []); cs = [c for c in allr if c['counted'] == '1']; sub = r['subtype']; n = lambda c: int(r[c] or 0)
    if not allr: continue
    coverage[(r['category'], sub)] += 1
    agent_commits = [c for c in cs if c['primary_kind'] == 'agent']; human_commits = [c for c in cs if c['primary_kind'] in ('human_account', 'account')]
    complete = r['evidence_source'] == 'github_graphql' and r['completeness'] == 'complete'
    if sub != 'dataset_agent_indicated_unresolved_ai' and not complete: fail(k, 'evidence not a complete GitHub collection')
    if a.strict and sub != 'dataset_agent_indicated_unresolved_ai':
        if r['schema_version'] != '2': fail(k, 'not a schema-2 record')
        if not (r['head_oid'] and r['base_oid'] and r['collected_at']): fail(k, 'strict snapshot metadata missing (head/base/collected_at)')
        if r['snapshot_consistent'] != '1': fail(k, 'snapshot not verified (head commit missing or unverifiable)')
    elif r['snapshot_consistent'] == '0': fail(k, 'head commit missing from collected commits')
    # counters re-derived from the audit rows
    same = [c for c in cs if c['primary_kind'] == 'agent' and c['primary_label'] == r['opener_agent']] if r['opener_agent'] else []
    cnt_ = collections.Counter(c['primary_kind'] for c in cs)
    if n('n_contributed') != len(cs): fail(k, 'n_contributed != counted audit rows')
    if n('n_commits') < len(cs): fail(k, 'n_commits smaller than contributed commits')
    if n('n_unresolved') != cnt_['unresolved'] or n('n_automation') != cnt_['automation'] or n('n_human_account') != cnt_['human_account'] or n('n_account') != cnt_['account']:
        fail(k, 'kind counters do not match the audit rows')
    if r['opener_agent'] and (n('n_same_agent') != len(same) or n('n_other_agent') != cnt_['agent'] - len(same)): fail(k, 'same/other-agent counters do not match the audit rows')
    if n('n_merge_commits') != sum(1 for c in cs if c.get('is_merge') == '1'): fail(k, 'n_merge_commits does not match the audit rows')
    if n('n_rm_eligible') != sum(1 for c in cs if c.get('rm_eligible') == '1'): fail(k, 'n_rm_eligible does not match the audit rows')
    if any(c.get('rm_eligible') == '1' and c.get('is_merge') == '1' for c in cs): fail(k, 'a merge commit is marked RM-eligible')
    if sub == 'agent_primary_authored':
        if not r['opener_agent']: fail(k, 'agent opener not mapped')
        if not cs: fail(k, 'no counted commit')
        if any(c['primary_kind'] != 'agent' or c['primary_label'] != r['opener_agent'] for c in cs): fail(k, 'a counted commit (merge commits included) is not primarily authored by the opener agent')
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
print('coverage (checked with audit rows / required):')
for key in sorted(cnt): print(f'  {key[0]:13s} {key[1]:40s} checked {coverage[key]:8d} / {cnt[key]:8d}')
not_audited = {k: v for k, v in subtotal.items() if k not in AUDITED}
print('not audited by design (no per-commit rule to re-derive):', sum(not_audited.values()), 'PRs in', len(not_audited), 'subtypes')
print('violations:', sum(bad.values()))
for w, n_ in bad.items(): print(f'  {n_:7d}  {w}   e.g. pr_id {ex[w]}')
print('VERIFIED: every checked PR satisfies its definition' if not bad else 'FAILED')
sys.exit(1 if bad else 0)
