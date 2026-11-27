# RQ4: review effort of agentic vs human refactoring PRs

Question: how do agentic refactoring reviews compare to humans' refactoring reviews in terms of code review effort?

Population: merged PRs among the PRs that RefactoringMiner analysed (status ok/partial, pure_agent / pure_human) and in which it found at least one refactoring: 6,188 Agent and 1,164 Human = 7,352 merged PRs. "Merged" is taken from the `merge_status` field (merged); for 108 PRs that had no merge date, the date was fetched from GitHub.
Fetched from GitHub (GraphQL): 35 PRs (29 Agent, 6 Human) returned no data and are not in the table. Analysed: 6,159 Agent and 1,158 Human.

Metrics and statistics follow the replication scripts `get_pr_metrics.py` and `compare_pr_metrics.py`:
- Time_To_Close = merged_at minus created_at (hours); Description_Length = characters of the PR body; Commits, Changed_Files, Additions, Deletions from the PR; Code_Churn = additions + deletions
- Review_Iterations = number of reviews; Total_Comments = issue comments + inline review comments
- Reviewer_Responsiveness = per review, submitted_at minus the latest earlier review request for that reviewer (else PR creation), averaged per PR; only PRs with at least one review (Agent 2,239, Human 908)
- Quantiles: pandas linear interpolation; test: Mann-Whitney U, two-sided; effect size: Cliff's delta, positive = the Agent value is larger; magnitude: Negligible < 0.147, Small < 0.33, Medium < 0.474, Large otherwise

## Folders
- `code/` : `rq4_fetch.py` + `rq4_fetch.sbatch` (PR details, reviews, comments), `rq4_fetch2.py` + `rq4_fetch2.sbatch` (review-request events), `rq4_fetch_extra.py` and `rq4_fetch2_extra.py` (the same two fetches for the 108 PRs without a merge date), `rq4_run_all.py` (metrics, table, statistics)
- `output/` : `rq4_table.csv`, `rq4_table.html` (the table in the template layout), `rq4_pr_metrics.csv` (per-PR metrics), `rq4_ms_1300664.log`

## Run (JARVIS, from ~/aidev-v6/rq4)
1. `sbatch --export=ALL,N=16 rq4_fetch.sbatch` (16 shards, one GitHub token each, resumable)
2. `sbatch --export=ALL,N=16 rq4_fetch2.sbatch`
3. `srun -p compute-hf --mem=16G python3 rq4_run_all.py --out out`

## Notes
- P-values below 0.001 are reported as "< 0.001" (the script prints values such as 3e-309, which are floating-point underflow).
- Means of Additions, Deletions and Changed_Files are dominated by very large PRs; the medians are the reliable numbers.
- The results apply to merged PRs only.
- The log lines "fetched ok" and "events fetched" count every fetched record, not only the merged set used in the table.
