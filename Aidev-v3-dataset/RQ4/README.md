# RQ4: review effort of agentic vs human refactoring PRs

Question: how do agentic refactoring reviews compare to humans' refactoring reviews in terms of code review effort?

Population: merged PRs among the PRs that RefactoringMiner analysed (status ok/partial, pure_agent / pure_human) and in which it found at least one refactoring: 6,188 Agent and 919 Human = 7,107 merged PRs. The Human group is the 1,141 Human PRs that pass the authorship check (the earlier run with all 1,467 Human PRs, 1,164 merged, is in sensitivity_1467). "Merged" is taken from the `merge_status` field (merged); for 108 PRs that had no merge date, the date was fetched from GitHub.
Fetched from GitHub (GraphQL): 35 PRs (29 Agent, 6 Human) returned no data and are not in the table. Author data (`rq4_fetch3.py`) was not found on GitHub for 3 of these Agent PRs, which are also left out. Analysed: 6,156 Agent and 913 Human.

Metrics and statistics follow the replication scripts `get_pr_metrics.py` and `compare_pr_metrics.py`:
- Time_To_Merge = merged_at minus created_at (hours); Description_Length = characters of the PR body; Commits, Changed_Files, Additions, Deletions from the PR; Code_Churn = additions + deletions
- Review_Iterations = number of submitted reviews; Total_Comments = issue comments + inline review comments. Only reviews and comments by an account other than the PR author that is not a bot are counted (a PENDING review is not a review). Bot = a login ending in `[bot]`, `copilot`, `copilot-pull-request-reviewer`, `coderabbitai`, `CLAassistant`, `wolfSSL-Bot`, `lightdash-bot`, `botberry`, `owidbot`, or an account GitHub types as Bot. The author and account type of every issue comment (all pages), every inline review comment (all threads, all pages) and the first 100 reviews come from `rq4_fetch3.py`.
- Reviewer_Responsiveness = per counted review (same filter), submitted_at minus the latest earlier review request for that reviewer (else PR creation), averaged per PR; only PRs with at least one review (Agent 1,880, Human 600)
- Merged without independent review = Review_Iterations is 0 and Total_Comments is 0 (no review and no comment by a non-author, non-bot account). The code-churn quartiles are the quartiles of Code_Churn over all analysed PRs; the per-agent medians use the resolved agent of each PR.
- Quantiles: pandas linear interpolation; test: Mann-Whitney U, two-sided; effect size: Cliff's delta, positive = the Agent value is larger; magnitude: Negligible < 0.147, Small < 0.33, Medium < 0.474, Large otherwise; the table also has Holm-adjusted p-values over the ten tests

## Folders
- `code/` : `rq4_fetch.py` + `rq4_fetch.sbatch` (PR details, reviews, comments), `rq4_fetch2.py` + `rq4_fetch2.sbatch` (review-request events), `rq4_fetch3.py` + `rq4_fetch3.sbatch` (author of every comment and review), `rq4_fetch_extra.py` and `rq4_fetch2_extra.py` (the same two fetches for the 108 PRs without a merge date), `rq4_run_all.py` (metrics, table, statistics)
- Results (in this folder): `rq4_table.csv`, `rq4_table.html` (the table in the template layout), `rq4_pr_metrics.csv` (per-PR metrics), `rq4_top_logins.csv` (every reviewer and commenter login with counts per group, account type and whether it was treated as a bot), `rq4_v2_run.log` (log of the run with the author filter), `rq4_no_independent_review.csv` (share of merged PRs with no review and no comment by a non-author, non-bot account), `rq4_by_churn_quartile.csv` (Agent vs Human within quartiles of Code_Churn), `rq4_by_agent.csv` (medians per agent)

## Run
Follow Guide.md (in the code zip, and at https://agentic-refactoring.onrender.com/code/files/Guide.md):
- Reproduce the published RQ4 results from the frozen GitHub data (`github_data/` in the code zip): route A, steps 6 and 8.
- Re-collect the GitHub data yourself (results may differ slightly from the paper): route B.

## Notes
- P-values below 0.001 are reported as "< 0.001" (the script prints values such as 3e-309, which are floating-point underflow).
- Means of Additions, Deletions and Changed_Files are dominated by very large PRs; the medians are the reliable numbers.
- The results apply to merged PRs only.
- Only the first 100 reviews of a PR are fetched; the run prints how many PRs have more (0 in the final run).
