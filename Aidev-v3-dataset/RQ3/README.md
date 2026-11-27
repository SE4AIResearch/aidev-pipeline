# RQ3: refactorings per PR, Agent vs Human

Population: the 11,674 Agent and Human PRs with at least one detected refactoring (the same as RQ1 and RQ2), in Java, Kotlin, Python, TypeScript, JavaScript, C and C++.
Everything is produced by `rq3_run_all.py`.

## Uncertainty in Analyses F and G

- The 1,000 balanced draws (F) and matched draws (G) show how much the result depends on which PRs are drawn. Their spread is reported as `draw_range_low` and `draw_range_high`. It is not the full sampling uncertainty.
- `CI_low` and `CI_high` come from a bootstrap that resamples whole repositories with replacement (5,000 resamples) and repeats the balanced draw (F) or the matching (G) inside every resample. This includes repository-level variation.
- Every row reports `repos_contributing` (distinct repositories whose PRs are used), `valid_replicates` (resamples in which both groups were present) and `bootstrap_replicates`.
- An interval is not reported, and `ci_status` says why, when: fewer than 20 PRs per group are matched (G); fewer than 5 repositories contribute; fewer than 90% of the resamples are valid; or the bootstrap distribution is degenerate (almost no variation, or fewer than 20 distinct values). The limits are the options `--min-matched`, `--min-repos`, `--min-valid-share` and `--min-unique`.
- In G, rows with fewer than 20 matched PRs per group show only counts (shared repositories, PRs in shared repositories, repositories with matched PRs, matched PRs per group). Means, difference and interval are left empty.

## Matched comparison (Analysis G): procedure and balance

Procedure. Only repositories that contain both Agent and Human PRs are used. Inside these repositories PRs are matched exactly on repository, PR-size quartile (quartiles of lines added plus deleted, computed within each language) and commit bin (1, 2, 3-4, 5 or more commits). In every cell the same number of Agent and Human PRs is drawn at random, so each matched sample has equal numbers per group. This is repeated 1,000 times; the reported means and the signed balance are averages over the draws.

Balance on the two measured characteristics (standardized mean difference, SMD, Agent minus Human). The signed SMD is averaged over the 1,000 draws, so draws with opposite signs could cancel. To show that balance holds in every draw, the table also gives the mean absolute SMD over the 1,000 draws and the 95th percentile of the absolute SMD (the imbalance in the 5% of draws with the most imbalance). An absolute SMD below 0.10 is usually read as good balance. Language groups with at least 20 matched PRs per group:

| Group | Matched PRs per group | Repositories | Log size: SMD before / after | Log size: mean abs / 95th pct | Log commits: SMD before / after | Log commits: mean abs / 95th pct |
|---|---|---|---|---|---|---|
| All languages | 354 | 42 | -0.279 / 0.017 | 0.018 / 0.039 | -0.308 / -0.089 | 0.089 / 0.106 |
| Python | 105 | 12 | -0.024 / 0.114 | 0.114 / 0.153 | -0.188 / -0.156 | 0.156 / 0.187 |
| TypeScript | 229 | 27 | -0.473 / -0.032 | 0.032 / 0.056 | -0.420 / -0.071 | 0.071 / 0.089 |

The signed values did not hide imbalance: the SMD kept the same sign across draws, so the mean absolute SMD is about the absolute value of the average. In the pooled matched sample, log PR size is balanced in every draw (mean 0.018, 95th percentile 0.039). Log commits is balanced on average (0.089) but reaches 0.106 in the 5% of draws with the most imbalance, slightly above 0.10. TypeScript is below 0.10 for both measures, also at the 95th percentile. Python is above 0.10 for both measures after matching (mean 0.114 and 0.156), so matching was not fully sufficient there; for log size it is worse after matching than before (-0.024).

Where matching was insufficient. Java (3 matched PRs per group), JavaScript (14), C++ (3), C (0) and Kotlin (0, no shared repositories) have too few matched PRs for any estimate; their balance rows are shown for completeness but are not interpretable (for example the 95th percentile of the absolute SMD of log commits is 0.278 for JavaScript). Of the 90 shared repositories, only 42 contribute matched PRs in the pooled sample.

Limits. Matching balances only PR size and commits. It does not establish balance on unmeasured characteristics, for example the type of task, the author, repository conventions or how the PR was reviewed. The matched sample is a small part of all Agent PRs (354 of 10,207), so the result applies to shared repositories only. The pooled interval (-35.83 to 7.02) includes zero.

## Extreme PRs

`rq3_extreme_prs_check.py` reads the database for the PRs with the most detected refactorings (top 10 per group and top 3 per language and group) and writes `rq3_extreme_prs_check.csv`: detections, types, commits, files, repeated detections (same type, file and description) and the share in generated or vendored paths.
