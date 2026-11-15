AIDev v3 - label generation (classification_version v5)

FOUR OUTPUTS: category = agent | human | hybrid | unclassified, plus a subtype (column `subtype`) and a readable `reason`.

AGENT  (subtype agent_primary_authored)
  - An identified coding-agent account A opened the PR (documented mapping in scripts/identity.py; GitHub Bot status alone is not enough and is not required;
    ambiguous names such as Copilot / claude / cursor / codex / devin / jules / aider need a Bot account or [bot] login).
  - EVERY PR-contributed commit has A as PRIMARY author (login mapping; an agent email on a human login never counts).
  - No contributed commit has a human, another agent, non-AI automation or unresolved primary author.
  - Human co-author credits, reviewers, prompting, target-branch merging do not exclude.
  - Complete commit set: unique SHAs == GitHub's count and the head commit is among them (consistent snapshot).
  - Merge commits that merge the PR's own base branch (parents>1, "Merge branch '<base>'") are not contributions; merge_cases.txt shows real cases and the effect.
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
OUTPUT: v3_classified.csv -> fetch_status.py --join -> v3_classified_merge.csv (read by 1_select.py; --human-tier dataset|screened picks the human group).
  v3_classification_summary.txt (counts by category / subtype / dataset label), v3_commit_audit.csv.gz, v3_unmapped_accounts.csv, merge_cases.txt, v3_manual_review_sample.csv.

SCRIPTS (run in this order, in scripts/)
  1 prep_input.py              builds prs.csv.gz with FULL PR bodies (no 1,500-character cut)
  2 fetch_commits.py           schema v2: full messages, OIDs, parents, account types, full PR body, snapshot oids; reconciles OIDs with totalCount;
                               per-alias GraphQL errors => 'error' (retried), only NOT_FOUND => not_found (retried with --retry)
    export_dataset_commits.py  dataset commit table, full messages; fallback only
  3 classify.py                v5 classification (+ --legacy-cache to reuse the older v1 cache where no v2 record exists)
  4 fetch_status.py            current merge status from GitHub (records checked_at; --refresh re-reads cached rows), --join into v3_classified_merge.csv
  identity.py                  validated identity mappings (edit / extend with --overrides identity_map.json)
  merge_cases.py              merge-commit check on real collected cases (who authors them, how many labels depend on the rule)
  review_sample.py            random review sample per stratum with empty verdict columns
  verify_output.py             independent re-check: re-derives every agent / hybrid-mixed / screened-human / dataset-agent-indicated row from the per-commit audit file (must print VERIFIED)
  tests/test_cases.py          offline tests of the reviewer's cases (python3 tests/test_cases.py)

NOT YET VALIDATED (open items): RefactoringMiner commit-range heuristic and output-completeness statuses, Python-vs-SQL denominators, resolution of
co-author identities for a strict-vs-lenient sensitivity analysis, review-only AI assistance (needs PR comments, not collected).
