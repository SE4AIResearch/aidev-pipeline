# AIDev v3: agent vs human refactoring study (RefactoringMiner 3.1.6)

Results after the re-run. 40,431 PRs were selected for RefactoringMiner; 40,239 were analysed (99.53%), 192 errored (0.47%), and none are pending (0.00%).

| RefactoringMiner status | PRs | Share |
|---|---|---|
| analysed | 40,239 | 99.53% |
| error | 192 | 0.47% |
| pending | 0 | 0.00% |
| **Total** | **40,431** | |

| | Agent | Human | Total |
|---|---|---|---|
| Selected (Table 9) | 36,062 | 4,369 | 40,431 |
| Analysed (Tables 10-12) | 35,922 | 4,317 | 40,239 |

A PR counts as analysed when RefactoringMiner produced results for it. If some of its commits could not be processed, it is classified on the commits that passed. The re-run had no time limit and no commit limit. The 175 PRs that failed before the re-run were not re-run, and 15 more failed during it. The 23 PRs that were still pending afterwards (in the largest repositories) have since finished: 21 were analysed and 2 failed, so there are 192 errors and no pending PRs.

## Research questions (RQ1 to RQ4)
RQ1, RQ2 and RQ3 use one population: the **11,348 PRs** (10,207 Agent, 1,141 Human that pass the authorship check) among the analysed PRs in which RefactoringMiner found at least one refactoring. RQ4 uses the merged PRs of that set: **7,107 merged PRs** (6,188 Agent, 919 Human; 6,156 and 913 analysed after 38 PRs returned no GitHub review data).

- `RQ1/` refactoring keywords in the title and description. `RQ2/` quality attributes and code smells in the title and description.
- `RQ3/` refactoring operations: top-10 types (A), refactorings per PR and per commit (B), shared-repository and adjusted comparison (B3), uncertainty and outliers (C), volume and refactoring-type diversity (D), repository overlap and PR size (E1-E3), stratified comparison by language and PR size (F, supplementary), matched comparison within shared repositories (G), and the biggest PRs.
- `RQ4/` code review effort (ten measures, Mann-Whitney U and Cliff's delta); see `RQ4/README.md`.

## Folders
- `RQ1/` to `RQ4/` the research-question scripts and results (above).
- `tables/` Tables 1-12 as CSV, plus `CHANGES.md` (which tables changed and by how much).
- `code/pipeline/` the RefactoringMiner runner (`3_run_refminer.py`), database loader (`4_build_db.py`), Slurm job files, and the viewer.
- `code/classification/` the agent / human / hybrid / unclassified classification scripts and their tests.
- `code/sql/` the 12 table queries; `./run_all.sh <database> <output folder>` rebuilds all 12 CSV files.
- `code/tools/` snapshot, table-building, verification and comparison tools.
- `results_keep_structure/` sensitivity check for RQ1 and RQ2: the same analysis run on the full description text, with headings and checklists kept.
- `sensitivity_1467/` sensitivity check: all four RQs run on the 1,467 Human PRs before the authorship check (the main results use 1,141).
- `web/` the website's pages (HTML, JavaScript, CSS) and the code files it serves.
- `6_ui.py` the code behind the website (https://aidev-v3.onrender.com): serves the pages, the search and the downloads.
- `common.py` shared helper functions for the RefactoringMiner pipeline, used by `3_run_refminer.py`, `4_build_db.py` and `6_ui.py`.

## Reproducing the results
Follow `Guide.md`. The full database (`v3_full.db.gz`), the frozen GitHub data and all the code can be downloaded from the
website's Replication Package tab (https://aidev-v3.onrender.com). The RefactoringMiner run files (`runs/shard_*.jsonl`) are not part of the release.

## Working checks (top level, not needed to reproduce the results)
These one-off checks were used while building the dataset. `Guide.md` does not use them.
- `check_human.py`: looks at the Human PR table of AIDev v3 on Hugging Face and counts how many Human PRs fall in the curated repositories and in repositories with more than 100 stars.
- `find_111.py`: compares the curated `pull_request` table with `all_pull_request` and finds PRs that are in `all_pull_request` (same repositories) but not in the curated table.
- `extra_prs_not_in_curated.csv`: the PRs found by `find_111.py`.
- `compare_curated.py`: compares `pull_request.parquet` between AIDev releases on Hugging Face (the paper's release, 33,596 PRs, and v3, 33,707 PRs) and lists the PRs that were added or removed.
- `fp_check.py`: checks the RQ2 keyword search for false matches of "refactor" that come only from checklist lines (unchecked boxes) or Copilot tip text, for the Agent PRs and both Human sets (1,467 and 1,141).
