# AiDev-v3 — Agent vs Human refactoring study (RefactoringMiner 3.1.6)

Everything here matches the final run. Nothing from earlier runs is included.

## Folders
- `labels/` — how every PR is classified (Agent / Human / Hybrid / Unclassified, with subtype and reason). See `labels/README.txt`; tests in `labels/tests`.
- `pipeline/` — RefactoringMiner run scripts, results database (`data/refminer_v3.db`), and the web UI (`python3 6_ui.py`, then open http://127.0.0.1:8001).
- `sql/` — the 12 study tables as SQL (`run_all.sh`).
- `tools/` — table builder, selection script, verifiers, `collect_on_jarvis.sh`, `add_classification_to_db.py`.
- `results/` — the 12 table CSVs, `v3_classified_merge.csv`, the selection lists, verification logs.

## Final numbers
| | PRs | Repos |
|---|---|---|
| Agent | 59,382 | 16,376 |
| Human | 6,618 | 818 |
| Hybrid | 561,324 | 74,498 |
| Unclassified | 312,085 | 34,076 |
| Total | 939,409 | 116,425 |

Selected for RefactoringMiner: 41,904 PRs (37,442 Agent, 4,462 Human) in 9,272 repos — Agent with complete GitHub commit data, or Human; languages Java, Kotlin, Python, TypeScript, JavaScript, C, C++.
Analysed: Human 3,849 (51.2% with ≥1 refactoring, 15.21 per PR); Agent 36,007 (38.8%, 5.52 per PR); gap −12.4 pp.
Tables 1–12 were checked cell by cell against the database (275 + 235 cells, all pass).

## Rebuild the tables
`python3 tools/build_tables_v5.py --labels results/v3_classified_merge.csv --db pipeline/data/refminer_v3.db ...` (see the header of each script), or `sql/run_all.sh`.
