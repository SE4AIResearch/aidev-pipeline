-- Table 8: Pure human and pure agent PRs by language
-- Run:  sqlite3 -header -column data/refminer_v3.db < sql/table_08_pure_human_and_pure_agent_by_language.sql

-- Both groups by repository language: the 10 languages with most pure agent PRs, plus C (a RefactoringMiner language), the rest grouped.
WITH g AS (SELECT COALESCE(NULLIF(language,''),'(unknown)') AS lang, label, repo FROM pull_requests WHERE label IN ('pure_agent','pure_human')),
rk AS (SELECT lang, ROW_NUMBER() OVER (ORDER BY SUM(label='pure_agent') DESC, lang) AS r FROM g GROUP BY lang),
m AS (SELECT CASE WHEN rk.r<=10 OR g.lang='C' THEN g.lang ELSE 'All other languages' END AS grp, CASE WHEN rk.r<=10 THEN rk.r WHEN g.lang='C' THEN 11 ELSE 1000 END AS ord, g.label, g.repo
      FROM g JOIN rk USING (lang))
SELECT grp AS "Language", ag AS "Pure agent", hu AS "Pure human", ag+hu AS "Total", repos AS "Repositories"
FROM (
  SELECT ord, grp, SUM(label='pure_agent') AS ag, SUM(label='pure_human') AS hu, COUNT(DISTINCT repo) AS repos FROM m GROUP BY ord, grp
  UNION ALL SELECT 2000,'Total', SUM(label='pure_agent'), SUM(label='pure_human'), COUNT(DISTINCT repo) FROM g
) ORDER BY ord;
