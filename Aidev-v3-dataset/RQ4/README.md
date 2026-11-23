# RQ4: review effort of agentic vs human refactoring PRs

Question: how do agentic refactoring reviews compare to humans' refactoring reviews in terms of code review effort?

Population: merged PRs among the analysed PRs (RefactoringMiner status ok/partial, pure_agent / pure_human): 21,858 Agent and 3,330 Human = 25,188.
Fetched from GitHub (GraphQL): 24,999 PRs (21,684 Agent, 3,315 Human). The other 189 PRs return `not_found` (deleted or inaccessible) and are not in the table.

Metrics and statistics follow the replication scripts `get_pr_metrics.py` and `compare_pr_metrics.py`:
- Time_To_Close = merged_at minus created_at (hours); Description_Length = characters of the PR body; Commits, Changed_Files, Additions, Deletions from the PR; Code_Churn = additions + deletions
- Review_Iterations = number of reviews; Total_Comments = issue comments + inline review comments
- Reviewer_Responsiveness = per review, submitted_at minus the latest earlier review request for that reviewer (else PR creation), averaged per PR; only PRs with at least one review (Agent 7,987, Human 2,276)
- Quantiles: pandas linear interpolation; test: Mann-Whitney U, two-sided; effect size: Cliff's delta, positive = the Agent value is larger; magnitude: Negligible < 0.147, Small < 0.33, Medium < 0.474, Large otherwise

## Folders
- `code/` : `rq4_fetch.py` + `rq4_fetch.sbatch` (PR details, reviews, comments), `rq4_fetch2.py` + `rq4_fetch2.sbatch` (review-request events), `rq4_run_all.py` (metrics, table, statistics)
- `output/` : `rq4_table.csv`, `rq4_table.html` (the table in the template layout), `rq4_pr_metrics.csv` (per-PR metrics), `rq4_run.log`

## Run (JARVIS, from ~/aidev-v6/rq4)
1. `sbatch --export=ALL,N=16 rq4_fetch.sbatch` (16 shards, one GitHub token each, resumable)
2. `sbatch --export=ALL,N=16 rq4_fetch2.sbatch`
3. `srun -p compute-hf --mem=16G python3 rq4_run_all.py --out out`

## Notes
- P-values below 0.001 are reported as "< 0.001" (the script prints values such as 3e-309, which are floating-point underflow).
- Means of Additions, Deletions and Changed_Files are dominated by very large PRs; the medians are the reliable numbers.
- 9 PRs had review or comment lists longer than the fetch limits (flagged `truncated`).
