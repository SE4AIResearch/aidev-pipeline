Label files and the scripts that generate them (AIDev v3)

Files (copied in from ~/Desktop/aidev-fresh/v3/stats/):
  v3_final_labels_v3.csv    final label per PR (pure_agent / pure_human / hybrid / non-AI bot)
  v3_classified_merge.csv   commit-based classification + merge status; confidence = verified / verified_dataset / inferred

Scripts (run in this order, in scripts/):
  1 prep_input.py              builds the PR list
  2 fetch_commits.py           fetches each PR's commits from GitHub
    export_dataset_commits.py  commits from the AIDev table for PRs GitHub no longer has
  3 classify.py                classifies each PR from opener + every commit author
  4 fetch_status.py            re-checks merged/unmerged on GitHub, joins into v3_classified_merge.csv
  5 relabel_v3.py              label corrections: v3_final_labels_v2.csv -> v3_final_labels_v3.csv
