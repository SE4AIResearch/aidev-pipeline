AIDev v3 refactoring study: code
Start with Guide.md (in this folder). It explains how to reproduce every published result
(route A: bash run_route_a.sh, about 3 minutes) and how the data were built (routes B and C).
  labels/       classify the PRs (Agent / Human / Hybrid / Unclassified)
  tools/        build_snapshot.py, build_tables.py, check_results.py and other checks
  pipeline/     RefactoringMiner runner and database loader
  sql/          Tables 1-12
  rq1/ ... rq4/ the research-question scripts
  github_data/  the frozen GitHub data used by RQ3 and RQ4
  reference/    the published results that check_results.py compares against
The website's Replication Package tab (https://agentic-refactoring.onrender.com) has the databases and every file.
