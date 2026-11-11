-- Table 1: v3 Dataset split (classification)
-- Run:  sqlite3 -header -column data/refminer_v3.db < sql/table_01_dataset_split.sql

-- Every PR of v3 by label, with merged / unmerged (GitHub re-check where available) and distinct repositories.
SELECT grp AS "Group", n AS "PRs", ROUND(100.0*n/(SELECT COUNT(*) FROM pull_requests),1) AS "% of total",
       merged AS "Merged", unmerged AS "Unmerged", repos AS "Repositories"
FROM (
  SELECT CASE label WHEN 'hybrid' THEN 1 WHEN 'pure_agent' THEN 2 WHEN 'pure_human' THEN 3 ELSE 4 END AS ord,
         CASE label WHEN 'hybrid' THEN 'Hybrid (human + agent)' WHEN 'pure_agent' THEN 'Pure agent'
                    WHEN 'pure_human' THEN 'Pure human' ELSE 'Unclassifiable (non-AI bots only)' END AS grp,
         COUNT(*) AS n, SUM(merge_status='merged') AS merged, SUM(merge_status='unmerged') AS unmerged, COUNT(DISTINCT repo) AS repos
  FROM pull_requests GROUP BY label
  UNION ALL
  SELECT 5, 'Total', COUNT(*), SUM(merge_status='merged'), SUM(merge_status='unmerged'), COUNT(DISTINCT repo) FROM pull_requests
) ORDER BY ord;
