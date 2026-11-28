-- Table 1: v3 Dataset split (classification)
-- Run:  sqlite3 -header -column pipeline/data/refminer_v3.db < sql/table_01_dataset_split.sql

-- Every PR of v3 by label, with merged / unmerged (GitHub re-check where available) and distinct repositories.
-- Group rows count repositories by name. Total = 116,213: repo_id count of the authors' table (116,211) + 2 repositories only in the human table (see repo_count_by_id.py).
SELECT grp AS "Group", n AS "PRs", ROUND(100.0*n/(SELECT COUNT(*) FROM pull_requests),1) AS "% of total",
       merged AS "Merged", unmerged AS "Unmerged", repos AS "Repositories"
FROM (
  SELECT CASE label WHEN 'pure_agent' THEN 1 WHEN 'pure_human' THEN 2 WHEN 'hybrid' THEN 3 ELSE 4 END AS ord,
         CASE label WHEN 'hybrid' THEN 'Hybrid (human + agent)' WHEN 'pure_agent' THEN 'Agent'
                    WHEN 'pure_human' THEN 'Human' ELSE 'Unclassified' END AS grp,
         COUNT(*) AS n, SUM(merge_status='merged') AS merged, SUM(merge_status='unmerged') AS unmerged, COUNT(DISTINCT repo) AS repos
  FROM pull_requests GROUP BY label
  UNION ALL
  SELECT 5, 'Total', COUNT(*), SUM(merge_status='merged'), SUM(merge_status='unmerged'), 116213 FROM pull_requests
) ORDER BY ord;
