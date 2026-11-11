-- Table 5: Pure agent PRs
-- Run:  sqlite3 -header -column data/refminer_v3.db < sql/table_05_pure_agent_prs.sql

-- All pure agent PRs by repository language: the 10 biggest languages, the rest grouped. '(unknown)' = no language recorded.
WITH g AS (SELECT COALESCE(NULLIF(language,''),'(unknown)') AS lang, merge_status, repo FROM pull_requests WHERE label='pure_agent'),
rk AS (SELECT lang, ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC, lang) AS r FROM g GROUP BY lang),
m AS (SELECT CASE WHEN rk.r<=10 THEN g.lang ELSE 'All other languages' END AS grp,
             CASE WHEN rk.r<=10 THEN rk.r ELSE 1000 END AS ord, g.merge_status, g.repo
      FROM g JOIN rk USING (lang))
SELECT grp AS "Language", n AS "PRs", ROUND(100.0*n/(SELECT COUNT(*) FROM g),1) AS "% of pure agent",
       merged AS "Merged", unmerged AS "Unmerged", ROUND(100.0*merged/n,1) AS "% merged", repos AS "Repositories"
FROM (
  SELECT ord, grp, COUNT(*) AS n, SUM(merge_status='merged') AS merged, SUM(merge_status='unmerged') AS unmerged, COUNT(DISTINCT repo) AS repos
  FROM m GROUP BY ord, grp
  UNION ALL
  SELECT 2000, 'Total', COUNT(*), SUM(merge_status='merged'), SUM(merge_status='unmerged'), COUNT(DISTINCT repo) FROM g
) ORDER BY ord;
