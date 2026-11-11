-- Table 9: PRs selected for RefactoringMiner (40,486), by language
-- Run:  sqlite3 -header -column data/refminer_v3.db < sql/table_09_selected_for_refactoringminer.sql

-- Selected = pure agent or pure human PR with a verified label in Java, Kotlin, Python, TypeScript, JavaScript, C or C++ (selected = 1).
SELECT grp AS "Language", ag AS "Pure agent", hu AS "Pure human", ag+hu AS "Total", repos AS "Repositories"
FROM (
  SELECT -SUM(label='pure_agent') AS ord, language AS grp, SUM(label='pure_agent') AS ag, SUM(label='pure_human') AS hu, COUNT(DISTINCT repo) AS repos
  FROM pull_requests WHERE selected=1 GROUP BY language
  UNION ALL SELECT 1, 'Total', SUM(label='pure_agent'), SUM(label='pure_human'), COUNT(DISTINCT repo) FROM pull_requests WHERE selected=1
) ORDER BY ord;
