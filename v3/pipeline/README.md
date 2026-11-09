# RefactoringMiner on AIDev v3 (pure agent vs pure human)

Input: `~/Desktop/aidev-fresh/v3/*.parquet` (AIDev v3) and `~/Desktop/aidev-fresh/stats/v3_final_labels_v3.csv` (labels).
All 939,409 v3 PRs are stored in the database and listed in the UI with their label (pure agent, pure human, hybrid, automation non-AI,
no commits, deleted). RefactoringMiner runs only on `pure_agent` and `pure_human` PRs that are merged and in a Java, Kotlin, Python or
JavaScript repository. Refactorings are counted in Java/Kotlin/Python/JavaScript files only.
The UI has two tabs: Browse (PR list on the left, details on the right) and Results (the whole-dataset split table).

| Step | Command | What it does |
|---|---|---|
| 1 | `python3 1_select.py` | picks the PRs into `data/refminer_v3.db` (`--per-cell 5` for a pilot, `--include-unmerged`, `--api-languages`) |
| 2 | `./2_setup_refminer.sh` | installs RefactoringMiner 3.1.6 (needs Java 17+, git) |
| 3 | `python3 3_run_refminer.py` or `sbatch run_array.sbatch` | runs RefactoringMiner; restartable; `--shard K --of N` for parallel jobs |
| 4 | `python3 4_build_db.py` | merges results into SQLite (run any time, also while step 3 runs) |
| 5 | `python3 5_statistics.py` | tables and tests (`pip install scipy` for p-values) in `data/stats/` |
| 6 | `python3 6_ui.py` | SpecMine-style browser UI at http://127.0.0.1:8001 |

Quick try: `./run_pilot.sh`.  Full run on JARVIS: copy this folder plus the v3 parquet files and the labels CSV, run steps 1-2 once,
then `sbatch run_array.sbatch`, later steps 4-6.  Use `--v3-dir` and `--labels` if the files are elsewhere; `V3_DATA` changes the output folder.

Definitions: pure agent = an AI-agent account opened the PR and authored every commit (a human Co-authored-by trailer is ignored; flag
`human_cotrailer` allows the strict reading, shown in `06_strict_vs_lenient`). Pure human = human opener and commits, no AI signature.
Database tables: pull_requests, runs, commits, refactorings (+ views v_pr_summary, v_refactorings).
