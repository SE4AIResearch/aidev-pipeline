-- Table 1: v5 Dataset split (classification)
-- Run:  sqlite3 -header -column data/refminer_v5.db < tables/table_01_dataset_split.sql

-- Every PR of v5 by label, with merged / unmerged (GitHub re-check where available) and distinct repositories.
-- Repositories counted by name (in v3 the total used the authors' repo_id count; v5 has no such adjustment).
SELECT grp AS "Group", n AS "PRs", ROUND(100.0*n/(SELECT COUNT(*) FROM pull_requests),1) AS "% of total",
       merged AS "Merged", unmerged AS "Unmerged", repos AS "Repositories"
FROM (
  SELECT CASE label WHEN 'pure_agent' THEN 1 WHEN 'pure_human' THEN 2 WHEN 'hybrid' THEN 3 ELSE 4 END AS ord,
         CASE label WHEN 'hybrid' THEN 'Hybrid (human + agent)' WHEN 'pure_agent' THEN 'Agent'
                    WHEN 'pure_human' THEN 'Human' ELSE 'Unclassified' END AS grp,
         COUNT(*) AS n, SUM(merge_status='merged') AS merged, SUM(merge_status='unmerged') AS unmerged, COUNT(DISTINCT repo) AS repos
  FROM pull_requests GROUP BY label
  UNION ALL
  SELECT 5, 'Total', COUNT(*), SUM(merge_status='merged'), SUM(merge_status='unmerged'), COUNT(DISTINCT repo) FROM pull_requests
) ORDER BY ord;
