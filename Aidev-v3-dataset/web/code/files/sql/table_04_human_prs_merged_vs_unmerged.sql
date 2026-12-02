-- Table 4: Human PRs (merged vs unmerged)
-- Run:  sqlite3 -header -column pipeline/data/refminer_v3.db < sql/table_04_human_prs_merged_vs_unmerged.sql

SELECT st AS "Status", n AS "PRs", ROUND(100.0*n/(SELECT COUNT(*) FROM pull_requests WHERE label='pure_human'),1) AS "%",
       repos AS "Repositories"
FROM (
  SELECT CASE merge_status WHEN 'merged' THEN 1 ELSE 2 END AS ord, CASE merge_status WHEN 'merged' THEN 'Merged' ELSE 'Unmerged' END AS st,
         COUNT(*) AS n, COUNT(DISTINCT repo) AS repos
  FROM pull_requests WHERE label='pure_human' GROUP BY merge_status
  UNION ALL
  SELECT 3,'Total', COUNT(*), COUNT(DISTINCT repo) FROM pull_requests WHERE label='pure_human'
) ORDER BY ord;
