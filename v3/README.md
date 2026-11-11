# AIDev v3: pure agent vs pure human refactorings

| Folder | What |
|---|---|
| `labeling/` | scripts that label every v3 PR (fetch commits from GitHub, relabel with the final rules) |
| `stats/` | labels (`v3_final_labels_v3.csv`), hand-check samples and counts |
| `pipeline/` | select PRs, run RefactoringMiner 3.1.6, SQLite, statistics, web UI (see `pipeline/README.md`) |
| `*.parquet` | AIDev v3 data (not pushed to GitHub) |

Definitions: pure agent = an AI-agent account opened the PR and made every commit; pure human = human opener and commits, no AI
signature; hybrid = everything else; automation (non-AI) = dependabot, renovate and similar bots. Later versions go in `v4/` and `v5/`
next to this folder with the same layout.


## AiDev-v3 update (pure agent vs pure human, RefactoringMiner)

# AiDev-v3

AIDev v3 study: refactoring in pure-agent vs pure-human pull requests (RefactoringMiner 3.1.6).

```
AiDev-v3/
├── pipeline/        all pipeline scripts and data (your existing files) + the updated UI
│   ├── 6_ui.py            web UI (Browse, Results, Statistics)   ->  python3 6_ui.py  ->  http://127.0.0.1:8001
│   ├── web/               UI front end (index.html, app.js, extra.css, style.css)
│   ├── common.py, 5_statistics.py, 1_... 4_...   pipeline steps
│   └── data/
│       ├── refminer_v3.db     working database (pull requests, runs, commits, refactorings)
│       └── stats.json         the 12 study tables shown on the Results and Statistics pages
└── sql/             one SQL file per table (Tables 1-12)
    ├── table_01_dataset_split.sql ... table_12_refactoringminer_results_combined.sql
    ├── run_all.sh         runs all 12 against refminer_v3.db, writes sql/output/*.csv and checks them against stats.json
    └── compare.py
```

## The 12 tables
1 v3 dataset split · 2 pure human PRs · 3 pure human PRs by commit · 4 pure human PRs (merged vs unmerged) ·
5 pure agent PRs · 6 pure agent PRs by commit · 7 pure agent PRs (merged vs unmerged) · 8 pure human and pure agent by language ·
9 PRs selected for RefactoringMiner · 10 RM results, pure human · 11 RM results, pure agent · 12 RM results, combined.
Every table counts distinct repositories.

## Definitions
- Labels: pure agent, pure human, hybrid, unclassifiable (non-AI bots only). 939,409 PRs in total.
- Selected = pure PR with a verified label in Java, Kotlin, Python, TypeScript, JavaScript, C or C++ (40,486).
- Analysed = RefactoringMiner finished (status ok) and commit rows exist (38,506: 35,452 agent, 3,054 human). PRs over 50 commits were skipped.
- Unmerged = not merged (closed or open).
- Table 12 p-values and Cliff's delta come from 5_statistics.py, not from SQL.

## Run
    cd pipeline && ~/venv-aidev/bin/python3 6_ui.py
    bash sql/run_all.sh        # needs the sqlite3 command (built into macOS)

Note: the working database (pipeline/data/refminer_v3.db, 563 MB) is too large for git and is shared on the drive. RefactoringMiner 3.1.6 is downloaded separately into pipeline/tools/RefactoringMiner.
