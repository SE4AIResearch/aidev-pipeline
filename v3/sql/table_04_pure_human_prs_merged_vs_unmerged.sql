-- Table 4: Pure human PRs (merged vs unmerged)
-- Run:  sqlite3 -header -column data/refminer_v3.db < sql/table_04_pure_human_prs_merged_vs_unmerged.sql

-- 'github' = status taken from the GitHub re-check, 'aidev' = status kept from AIDev (not re-checked).
SELECT st AS "Status", n AS "PRs", ROUND(100.0*n/(SELECT COUNT(*) FROM pull_requests WHERE label='pure_human'),1) AS "%",
       repos AS "Repositories", gh AS "Status from GitHub re-check", ai AS "Status from AIDev (not re-checked)"
FROM (
  SELECT CASE merge_status WHEN 'merged' THEN 1 ELSE 2 END AS ord, CASE merge_status WHEN 'merged' THEN 'Merged' ELSE 'Unmerged' END AS st,
         COUNT(*) AS n, COUNT(DISTINCT repo) AS repos, SUM(merge_source='github') AS gh, SUM(COALESCE(merge_source,'')<>'github') AS ai
  FROM pull_requests WHERE label='pure_human' GROUP BY merge_status
  UNION ALL
  SELECT 3,'Total', COUNT(*), COUNT(DISTINCT repo), SUM(merge_source='github'), SUM(COALESCE(merge_source,'')<>'github') FROM pull_requests WHERE label='pure_human'
) ORDER BY ord;
