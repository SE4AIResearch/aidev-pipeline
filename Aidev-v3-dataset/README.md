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
- `tables/` Tables 1-12 as CSV, Table 13 (`table_13_research_question_populations.csv`: how many PRs each step and RQ uses), plus `CHANGES.md` (which tables changed and by how much).
- `code/pipeline/` the RefactoringMiner runner (`3_run_refminer.py`), database loader (`4_build_db.py`), Slurm job files, and the viewer.
- `code/classification/` the agent / human / hybrid / unclassified classification scripts and their tests.
- `code/sql/` the 12 table queries; `./run_all.sh <database> <output folder>` rebuilds all 12 CSV files.
- `code/tools/` snapshot, table-building, verification and comparison tools.
- `results_keep_structure/` sensitivity check for RQ1 and RQ2: the same analysis run on the full description text, with headings and checklists kept.
- `data/` the database (`refminer_v3.db`); not in the repository, download it from the website's Replication Package tab.
- The website's code (`6_ui.py`, `common.py`, `web/`) is at the top level of this repository, next to `Aidev-v3-dataset/` and `Aidev-v5-dataset/`; the pipeline's own copies are in `code/pipeline/`.

## Reproducing the results
Follow `Guide.md`. The full database (`v3_full.db.gz`), the frozen GitHub data and all the code can be downloaded from the
website's Replication Package tab (https://agentic-refactoring.onrender.com). The RefactoringMiner run files (`runs/shard_*.jsonl`) are not part of the release.
