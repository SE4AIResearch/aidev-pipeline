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
