Authorship check for the Human group

The dataset's human table holds 1,467 PRs that reach the refactoring set. Each PR was screened when it was classified; the result is stored in the pull_requests table (column reason, plus ai_evidence). A PR passes when reason is "human-associated opener, complete commit evidence, no detectable AI-production evidence". This script reads that column and writes the two lists.

Run from ~/aidev-v6:
  python3 rerun_1141/authorship_check.py --db pipeline/data/refminer_v3.db --out rerun_1141/authorship_check

Output:
  human_1141_ids.csv  the 1,141 pr_id that pass (this is the file passed to --human-ids in rq3_run_all.py and rq4_run_all.py)
  excluded_326.csv    the 326 excluded PRs, one reason category each:
    agent_primary_author        37
    ai_evidence                 193  (AI evidence, no agent author)
    unresolved_primary_author   73
    opener_automation           23
  The first two together are the 230 PRs with AI involvement detected; the last two are the 96 whose human authorship is not confirmed.
