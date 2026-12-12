# AIDev v5: refactoring in Agent pull requests (RefactoringMiner 3.1.6)

AIDev v5 has **7,685,281 PRs**. v5 has no Human group, so this study covers Agent PRs only: it applies the v3 analyses that do not compare Agent with Human.

## The numbers

| Step | PRs |
|---|---|
| AIDev v5, all PRs | 7,685,281 |
| Classified Agent (`pure_agent`) / Hybrid / Unclassified | 1,448,890 / 4,782,279 / 1,454,112 |
| Selected for RefactoringMiner (Table 9) | 908,542 |
| Analysed (status ok, or partial with at least one commit analysed) | 901,743 |
| RQ1, RQ2, RQ3: analysed PRs with at least one refactoring | 261,986 |
| RQ4: the merged PRs of that set with GitHub review data | 192,004 |

Selected means: classified Agent with subtype `agent_primary_authored`, complete GitHub commit evidence (schema 2, consistent snapshot), at least one eligible single-parent commit (`rm_measurement = eligible`), in Java, Kotlin, Python, TypeScript, JavaScript, C or C++.

| RefactoringMiner status | PRs |
|---|---|
| ok | 892,043 |
| partial (some commits failed; included if at least one commit was analysed, see `RQ3/rq3_sensitivity_no_partial.csv` for results without them) | 9,700 |
| error | 5,536 |
| timeout (still running, left out of this release) | 1,262 |
| skipped | 1 |

4,156,858 refactorings were loaded from the 901,743 analysed PRs. 14,646 refactorings in files of other languages are left out.

## Which agents are in v5

The agent of a PR is `agent_resolved`: the agent identity resolved from the PR's GitHub evidence (the opener account and the commit authors). RQ3 and RQ4 both use this field, so their per-agent rows can be compared. The dataset's own `agent` column differs for about 600 PRs (for example, 279 PRs that AIDev labels Claude_Code resolve to Codegen).

Most Agent PRs are GitHub Copilot, then Jules and Devin. **OpenAI Codex is almost absent (67 Agent PRs), and this is not a time-period or filter effect.** AIDev v5 has about 3.84 million Codex PRs, but Codex opens PRs from the developer's own GitHub account, so the classification counts them as human-opened and AI-assisted: 2,962,125 are `hybrid / ai_assisted`, about 870,000 are `unclassified` (mostly `not_found_on_github` and `dataset_agent_indicated_unresolved_ai`), and 67 are `pure_agent`. Copilot, Jules and Devin open PRs from their own bot accounts and stay Agent. So "Agent" in v5 mostly means Copilot.

Agents with few PRs (Claude_Code: 5 merged PRs in RQ4; Codegen: 69) are kept and shown with their n, marked `small_sample = yes` (fewer than 100 PRs) in `RQ3/rq3_by_agent.csv` and `RQ4/rq4_by_agent.csv`. Compare those rows with care.

## Research questions

- `RQ1/` refactoring keywords in the PR title and description.
- `RQ2/` quality attributes and code smells in the title and description.
- `RQ3/` refactoring operations: top-10 types (A), refactorings per PR and per commit (B), volume and type diversity (D), PR size (E2), and four checks: without partial PRs, per agent, repeated detections (`rq3_repeat_sensitivity.csv`: each type + description + files counted once per PR; 33.3% of detections are repeats) and the biggest PRs (`rq3_biggest_prs.csv`).
- `RQ4/` review effort of the merged PRs (ten measures; descriptive only, since there is no Human group).
- `results_keep_structure/` sensitivity check for RQ1 and RQ2: the same analysis on the full description, with headings and checklists kept (the main run removes them), as in v3.

Left out because they compare Agent with Human: RQ3 B3, C, E1, E3, F, G and the RQ4 significance tests.

### RQ4 data notes
- **Bots.** Reviews and comments by bots are not counted. Bots are accounts whose login ends in `[bot]`, GitHub type Bot, or a login in `BOT_LOGINS` in `RQ4/rq4_v5.py`. `codecov-commenter` (GitHub type User, but the Codecov bot, 296 PRs) is in that list.
- **Accounts with exactly one review per PR.** `RQ4/rq4_single_review_accounts.csv` lists non-bot accounts that left exactly one review on each of 100 or more PRs. There are two: henrylkirk (353 PRs, all in SimulatorLife/GMLoop) and earlb710 (159 PRs, his own repositories). Every review is an approval of a Copilot PR, given a median of 28 minutes and 3.7 hours after the PR opened, never within 2 minutes. These are repository owners approving the agent's work, not automated approvals, so they are counted as reviewers. To treat an account as a bot anyway: `python3 RQ4/rq4_v5.py --out RQ4 --extra-bots LOGIN`.
- **Dates.** Time to merge uses GitHub's `createdAt` and `mergedAt` from the fetch. 6 PRs that GitHub reports as not merged are left out of RQ4: their GitHub record no longer matches the AIDev PR (the repository was recreated and the PR number reused), so their review data would belong to another PR (`RQ4/rq4_github_not_merged.csv`). For 3 PRs GitHub itself gives a creation time 30 to 50 minutes after the merge time. They have no time to merge, and their other measures are kept (`RQ4/rq4_negative_merge_time.csv`).

## Folders

| Folder | What it holds |
|---|---|
| `pipeline/classification/` | the classifier: fetches every commit of every AIDev v5 PR from GitHub and labels each PR Agent / Hybrid / Unclassified (`scripts/classify.py`; rules in `README.txt`; tests in `tests/`) |
| `pipeline/prep_v5.py` | joins the classification with the AIDev v5 files and writes the base database plus `labels.csv.gz` and `rm_commits.csv.gz` |
| `pipeline/tools/build_snapshot.py` | loads the classification and the measurement commits into the database (label, selected, subtype, rm_measurement, n_rm_eligible, agent_resolved; table rm_commits) |
| `pipeline/3_run_refminer.py`, `4_build_db.py` | run RefactoringMiner on the selected PRs and load the results; `run_*.sbatch` are the Slurm job files used |
| `pipeline/add_all_prs_v5.py` | adds the other 6.2 million AIDev v5 PRs (Hybrid, Unclassified) to a copy of the database for the website's Browse tab |
| `extract_text.py` | titles and descriptions of the analysed PRs, for RQ1 and RQ2 |
| `RQ1/` to `RQ4/` | scripts and results; the `*_fetch*_v5.py` scripts collect the GitHub data for RQ3 (PR size) and RQ4 |
| `tables/` | Tables 1, 5, 6, 7, 9, 11 (`make_tables_v5.py`; Table 1 from `table_01_dataset_split.py`) |
| `site/` | builds `stats.json` and the download files for the website |

## Reproducing

Run every command from the `Aidev-v5-dataset` folder (Python 3.9+, `pip install pandas pyarrow numpy`; RefactoringMiner needs Java 17+). Settings:

| Setting | Meaning | Default |
|---|---|---|
| `AIDEV_V5_RAW` | folder with the AIDev v5 parquet files (`all_pull_request.parquet`, `all_repository.parquet`) | `data/aidev_v5` |
| `AIDEV_V5_LABELS` | folder with the classification output (`g*_classified.csv`, `g*_rm_commits.csv.gz`) | `data/classify_out` |
| `~/.gh_tokens` | GitHub tokens, one per line (never printed) | |
| `VENV` | Python virtual environment used by the job files | `.venv` |

**Route A: from the released database.** Download `refminer_v5.db` (website, Replication Package tab) into `data/`, then:
```
python3 extract_text.py
python3 RQ1/rq1_v5.py --out RQ1 --no-github          # uses RQ1/rq1_filled_text.csv
python3 RQ2/rq2_v5.py --rq1 RQ1 --out RQ2
python3 RQ3/rq3_v5.py --out RQ3                      # PR size from RQ3/rq3_size
python3 RQ4/rq4_v5.py --out RQ4                      # GitHub data from RQ4/rq4_fetch, rq4_events, rq4_fetch3
cp RQ1/rq1_filled_text.csv results_keep_structure/RQ1/
python3 RQ1/rq1_v5.py --out results_keep_structure/RQ1 --keep-structure --no-github
python3 RQ2/rq2_v5.py --rq1 results_keep_structure/RQ1 --out results_keep_structure/RQ2 --keep-structure
python3 tables/make_tables_v5.py data/refminer_v5.db tables/output
```
To collect the GitHub data again instead of using the frozen files, run `RQ3/rq3_size_fetch_v5.py`, `RQ4/rq4_fetch_v5.py`, `rq4_fetch2_v5.py` and `rq4_fetch3_v5.py` first (job files `run_rq3_size.sbatch`, `run_rq4_f1/f2/f3.sbatch`; one token per shard, resumable).

**Route B: full rebuild from AIDev v5.** This takes weeks of cluster time.
1. Classify every PR with `run_labels_v5.sh` in `pipeline/classification/scripts` (the commands used for the v5 run): `prep` writes `work/prs.csv.gz` with all 7.7M PRs (`prep_input_v5.py`); `fetch` submits the GitHub fetch (`run_fetch_v5.sbatch`, 16 Slurm workers, one per token, resumable); `classify` classifies the PRs in 8 groups (`split_classify.py` + `classify.py`, about 120 GB of memory per group, because a single run over all PRs ran out of memory). Output in `work/classify_out`: `g*_classified.csv` and `g*_rm_commits.csv.gz`, which `prep_v5.py` reads (set `AIDEV_V5_LABELS` to that folder), plus `g*_summary.txt`, `g*_commit_audit.csv.gz` and `g*_unmapped.csv`. The v5 run did not use `--strict` or the AIDev commit-table fallback; `run_labels.sh` is the v3 version.
2. `python3 pipeline/prep_v5.py --mode full --project . --work work` writes the base database and `work/labels.csv.gz`, `work/rm_commits.csv.gz`; it prints `selectable PRs: 908,542`.
3. `python3 pipeline/tools/build_snapshot.py --labels work/labels.csv.gz --rm-commits work/rm_commits.csv.gz --db pipeline/data/refminer_v5.db --out snapshot --expect-version $(cat work/expect_version.txt)`, then use `snapshot/snapshot.db` as `pipeline/data/refminer_v5.db`.
4. In `pipeline/`: `sbatch run_full.sbatch` (96 shards; 900 s per PR, 300 s per commit), then re-run the PRs that timed out or ran out of memory with `run_timeout_nolimit.sbatch` / `run_oom*.sbatch` (`--only-status timeout,skipped`), then `python3 4_build_db.py`.
5. Copy `pipeline/data/refminer_v5.db` to `data/` and follow Route A.
