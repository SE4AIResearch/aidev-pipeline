AIDev v3 - label generation (classification_version v6)

FOUR OUTPUTS: category = agent | human | hybrid | unclassified, plus a subtype (column `subtype`) and a readable `reason`.

AGENT  (subtype agent_primary_authored)
  - An identified coding-agent account A opened the PR (documented mapping in scripts/identity.py; GitHub Bot status alone is not enough and is not required;
    ambiguous names such as Copilot / claude / cursor / codex / devin / jules / aider need a Bot account or [bot] login).
  - EVERY PR-contributed commit has A as PRIMARY author (login mapping; an agent email on a human login never counts). Merge commits contributed on the PR branch ARE
    contributed commits and are checked like any other: a human-primary-authored synchronization merge disqualifies Agent (parent count + message cannot show that no human
    resolved conflicts).
  - No contributed commit has a human, another agent, non-AI automation or unresolved primary author.
  - Human co-author credits, reviewers, prompting do not exclude. Inherited base-branch ancestry and the target-branch integration result are not PR contributions.
  - Complete commit set: unique SHAs == GitHub's count and the head commit is among them (consistent snapshot).
  - Sensitivity only: category_if_base_merges_excluded shows the label the OLD rule (dropping base-branch sync merges) would give; the primary label never uses it.

TWO COMMIT SETS (never mixed)
  contribution set  = every distinct validated PR-contributed commit, merges included  -> authorship classification (n_contributed, n_merge_commits)
  measurement set   = contributed commits with exactly ONE parent (parent count, never the message)  -> RefactoringMiner only (n_rm_eligible, v3_rm_commits.csv.gz)
  Root commits (0 parents) and commits with unknown parent count are not in the measurement set. rm_measurement = eligible | no_eligible_nonmerge_commits | parents_unknown | n/a.
  A PR with no eligible commit is NOT a verified zero-refactoring PR: it is not selected. Parent counts come from the record or from the parents_v2_*.jsonl sidecar
  (fetch_parents.py) and are attached only if head / base / count / OID set equal the commit record (otherwise parents_source=drift).
HUMAN  (dataset label Human is retained)
  - dataset_classified_human : kept as the dataset says. AI assistance, automation, missing evidence are audit flags (flag_*, dataset_human_with_ai_evidence). Not claimed human-only.
  - screened_human           : dataset Human + human-associated opener + complete commit evidence + no agent/unresolved primary author + no detectable AI-production evidence
                               in the full PR description / commit messages (contextual mentions, branch names, AI review comments do NOT exclude).
  - screened_human_allowing_automation : same, but Dependabot / GitHub Actions-type primary authors exist. Name it "human-opened PRs without detectable AI production assistance,
                               allowing non-AI automation"; it is not exclusively human-authored.
HYBRID (confirmed human + AI involvement)
  - mixed_primary_authorship : agent opens and >=1 contributed commit has a human primary author, OR a human opens and >=1 contributed commit has an agent primary author.
  - ai_assisted              : human-opened, explicit evidence that AI produced code / commit message / PR description (AI co-author trailer, "Generated with Claude Code",
                               "Summary by CodeRabbit", ...). column ai_evidence says which. Not hybrid: automation alone, branch names, incidental mentions, AI review comments.
UNCLASSIFIED (never silently dropped; subtype tells why)
  unresolved_opener | unresolved_primary_author | no_commit_evidence | not_found_on_github | incomplete_commit_evidence | snapshot_inconsistent | snapshot_unverifiable |
  no_contributed_commits | legacy_record_not_accepted | dataset_fallback_only | automation_only | automation_opened_other_authors | agent_and_automation_no_confirmed_human |
  multiple_agents_no_confirmed_human | dataset_agent_indicated_unresolved_ai (human-opened, dataset label is an agent, no commit-level AI evidence: NOT hybrid; needs the manual review sample) |
  insufficient_evidence

STRICT MODE (final run: classify.py --strict): schema-v2 records only (parents, base branch, head commit, account types, full text).
OUTPUT: v3_classified.csv -> fetch_status.py --join -> v3_classified_merge.csv -> tools/build_snapshot.py (the ONE supported route; versioned input contract, see its docstring).
  v3_classification_summary.txt (counts by category / subtype / dataset label), v3_commit_audit.csv.gz (every commit of every audited subtype), v3_rm_commits.csv.gz (measurement set), v3_unmapped_accounts.csv, merge_cases.txt, v3_manual_review_sample.csv.

SCRIPTS (run in this order, in scripts/)
  1 prep_input.py              builds prs.csv.gz with FULL PR bodies (no 1,500-character cut)
  2 fetch_commits.py           schema v2: full messages, OIDs, parents of EVERY commit, account types, full PR body, snapshot oids; reconciles OIDs with totalCount; a final
                               head/base/count observation must equal what the pages saw (else incomplete);
                               per-alias GraphQL errors => 'error' (retried), only NOT_FOUND => not_found (retried with --retry)
    fetch_parents.py           parent counts for records collected earlier (sidecar, drift-checked)
    export_dataset_commits.py  dataset commit table, full messages; fallback only
  3 classify.py                v6 classification (+ --legacy-cache to reuse the older v1 cache where no v2 record exists)
  4 fetch_status.py            current merge status from GitHub (records checked_at; --refresh re-reads cached rows), --join into v3_classified_merge.csv
  identity.py                  validated identity mappings (edit / extend with --overrides identity_map.json)
  merge_cases.py              merge-commit check on real collected cases (who authors them, how many labels depend on the rule)
  review_sample.py            random review sample per stratum with empty verdict columns
  verify_output.py             independent re-check from the per-commit audit file (must print VERIFIED). FAILS on zero rows checked, missing audit rows, duplicate ids, invalid
                               category/subtype pairs, counters or merge counts that do not match, missing strict snapshot metadata; prints a coverage table.
  tests/test_cases.py          offline tests (reviewer cases + merge handling, negation, word boundaries, strict metadata, null/duplicate OIDs)
  tests/test_verifier.py       negative tests: the verifier must FAIL on absent or inconsistent evidence

KNOWN LIMITS (documented, not hidden)
  - Evidence is read in several GitHub requests; the final head/base/count observation catches a PR that changed in between, but this is not a transactional snapshot.
  - AI-attribution patterns are regular expressions (word boundaries, negation check, trailers resolved through the identity map); they are screening flags, not an accuracy estimate.
    Test fixtures are constructed and cannot estimate dataset error rates: the manual review sample (review_sample.py) is the accuracy evidence.
  - Identity: several logins map to one agent family (identity.py AGENT_LOGIN); the aliases used are listed per run (n_agent_logins) and should be validated by the maintainers.
  - Review-only AI assistance (needs PR comments, not collected).
