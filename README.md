# Refactoring in agentic pull requests (AIDev v3 and v5)

This repository holds the study of refactorings in pull requests (PRs) written by AI coding agents, using the AIDev dataset and RefactoringMiner 3.1.6. It covers two releases of AIDev and the website that presents the results.

**Website:** https://agentic-refactoring.onrender.com. AIDev v3 is at `/` and AIDev v5 at `/v5/`. You can browse every PR and its refactorings, and the site has the statistics, the RQ1–RQ4 results and a Replication Package tab with the databases and code.

## The two studies

| | AIDev v3 | AIDev v5 |
|---|---|---|
| PRs in the release | 939,409 | 7,685,281 |
| Compared | Agent vs Human PRs | Agent PRs |
| Selected for RefactoringMiner / analysed | 40,431 / 40,239 | 908,542 / 901,743 |
| RQ1–RQ3 population | 11,348 PRs (10,207 Agent, 1,141 Human) | 261,986 PRs |
| RQ4 population (merged PRs) | 7,107 | 192,004 |
| Details | [`Aidev-v3-dataset/README.md`](Aidev-v3-dataset/README.md), [`Guide.md`](Aidev-v3-dataset/Guide.md) | [`Aidev-v5-dataset/README.md`](Aidev-v5-dataset/README.md) |

AIDev v5 is a later and larger release (7,685,281 PRs) that includes most of the PRs in AIDev v3 (731,087 of 939,409, 77.8%); we therefore treat it as a second execution of the pipeline on an extended dataset, not as an independent sample.

The research questions are the same in both studies: RQ1 refactoring keywords in PR titles and descriptions, RQ2 quality attributes and code smells mentioned, RQ3 the refactoring operations RefactoringMiner detects, and RQ4 code review effort.

## Folders

| Folder / file | What it holds |
|---|---|
| `Aidev-v3-dataset/` | The v3 study: RQ1–RQ4 scripts and results, Tables 1–13, the pipeline code, and `Guide.md` to reproduce every result |
| `Aidev-v5-dataset/` | The v5 study: the classifier, the RefactoringMiner pipeline, RQ1–RQ4 scripts and results, Tables 1, 5, 6, 7, 9 and 11, and the scripts that build the website's v5 data |
| `sensitivity_1467/` | v3 sensitivity check: all four RQs and the tables rerun on the 1,467 Human PRs before the authorship check (the main v3 results use 1,141) |
| `v3-ExtraFiles/`, `v5-ExtraFiles/` | Working checks and old files kept for the record; not needed to reproduce the results |
| `6_ui.py`, `common.py`, `web/` | The website (one Python server for v3 and v5) and its pages; `web/code/` holds the v3 Replication Package files |
| `data/stats.json` | The numbers behind the v3 Overview and Statistics pages |

The databases are too large for GitHub. Download them from the website's Replication Package tab.
