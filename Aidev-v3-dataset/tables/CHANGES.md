# Tables 1-12 after the final re-run: what changed

Same as before: Tables 1, 2, 4, 5, 7, 8, 9.
Changed: Tables 3, 6, 10, 11, 12.

| Table | Before | After |
|---|---|---|
| 3 Human PRs by commit | 4,310 PRs, 18,174 commits | 4,317 PRs, 18,296 commits |
| 6 Agent PRs by commit | 35,908 PRs, 105,365 commits | 35,922 PRs, 105,399 commits |
| 10 RefactoringMiner results, human | 4,310 PRs, 18,174 commits | 4,317 PRs, 18,296 commits |
| 11 RefactoringMiner results, agent | 35,908 PRs, 105,365 commits | 35,922 PRs, 105,399 commits |
| 12 RefactoringMiner results, combined | 40,218 PRs, 123,539 commits | 40,239 PRs, 123,695 commits |

All 40,431 selected PRs are now finished: 40,239 analysed and 192 errored. No PR is pending.

## Research-question populations (added after the final RQ1-RQ4 runs)
Tables 1-12 are unchanged and describe the 40,431 selected / 40,239 analysed PRs.

| Step | Agent | Human | Total |
|---|---|---|---|
| Analysed (Tables 10-12) | 35,922 | 4,317 | 40,239 |
| With at least one detected refactoring (RQ1, RQ2, RQ3) | 10,207 | 1,141 | 11,348 |
| Merged among those (RQ4) | 6,188 | 919 | 7,107 |

Human group = the 1,141 PRs that pass the authorship check (human-associated opener, complete commit evidence, no detectable AI-production evidence). The earlier run with all 1,467 Human PRs (1,164 merged) is kept in sensitivity_1467.
