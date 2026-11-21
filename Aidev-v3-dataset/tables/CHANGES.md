# Tables 1-12 after the re-run: what changed

Same as before: Tables 1, 2, 4, 5, 7, 8, 9.
Changed: Tables 3, 6, 10, 11, 12.

| Table | Before | After |
|---|---|---|
| 3 Human PRs by commit | 4,149 PRs, 13,729 commits | 4,310 PRs, 18,174 commits |
| 6 Agent PRs by commit | 35,217 PRs, 97,475 commits | 35,908 PRs, 105,365 commits |
| 10 RefactoringMiner results, human | 4,149 PRs, 13,729 commits | 4,310 PRs, 18,174 commits |
| 11 RefactoringMiner results, agent | 35,217 PRs, 97,475 commits | 35,908 PRs, 105,365 commits |
| 12 RefactoringMiner results, combined | 39,366 PRs, 111,204 commits | 40,218 PRs, 123,539 commits |

Tables 3 and 6 gained a "Not in a size bucket" row (39 human and 63 agent PRs), because the re-run added PRs with more than 50 commits.
Tables 4 and 7 no longer show the two columns that split the status by source (GitHub re-check or AIDev); their numbers are unchanged.
The 23 PRs still pending are not in any table; the tables will change slightly once they finish.
