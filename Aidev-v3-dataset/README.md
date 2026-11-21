# AIDev v3: agent vs human refactoring study (RefactoringMiner 3.1.6)

Results after the re-run. 40,431 PRs were selected for RefactoringMiner; 40,218 were analysed (99.47%), 190 errored (0.47%), and 23 are still pending (0.06%).

| RefactoringMiner status | PRs | Share |
|---|---|---|
| analysed | 40,218 | 99.47% |
| error | 190 | 0.47% |
| pending | 23 | 0.06% |
| **Total** | **40,431** | |

| | Agent | Human | Total |
|---|---|---|---|
| Selected (Table 9) | 36,062 | 4,369 | 40,431 |
| Analysed (Tables 10-12) | 35,908 | 4,310 | 40,218 |

A PR counts as analysed when RefactoringMiner produced results for it. If some of its commits could not be processed, it is classified on the commits that passed. The re-run had no time limit and no commit limit. The 175 PRs that failed before the re-run were not re-run, and 15 more failed during it; together they are the 190 errors. The 23 pending PRs are in the largest repositories and were still running when the run was stopped.

## Folders
- `tables/` Tables 1-12 as CSV, plus `AIDev_v3_tables_1-12.xlsx` (one tab per table and a summary tab) and `CHANGES.md` (which tables changed and by how much).
- `outputs/` the status summary and the PRs-used summary above.
- `code/pipeline/` the RefactoringMiner runner (`3_run_refminer.py`), database loader (`4_build_db.py`), Slurm job files, and the viewer.
- `code/classification/` the agent / human / hybrid / unclassified classification scripts and their tests.
- `code/sql/` the 12 table queries; `./run_all.sh <database> <output folder>` rebuilds all 12 CSV files.
- `code/tools/` snapshot, table-building, verification and comparison tools.
- `docs/earlier_notes/` the earlier run plan and review response (written before the re-run).

## Not in this folder (on JARVIS, in `~/aidev-v6/pipeline/data/`)
The database `refminer_v3.db` and the RefactoringMiner run files `runs/shard_*.jsonl` are too large for this folder and stay on JARVIS.
