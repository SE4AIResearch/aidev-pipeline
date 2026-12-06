-- Table 9: PRs selected for RefactoringMiner, by language (v5: Agent PRs only; the v3 Human column is left out)
-- Run:  sqlite3 -header -column data/refminer_v5.db < tables/table_09_selected_for_refactoringminer.sql

-- Selected = agent PR with a verified label in Java, Kotlin, Python, TypeScript, JavaScript, C or C++ (selected = 1).
SELECT grp AS "Language", ag AS "Agent", repos AS "Repositories"
FROM (
  SELECT -SUM(label='pure_agent') AS ord, language AS grp, SUM(label='pure_agent') AS ag, COUNT(DISTINCT repo) AS repos
  FROM pull_requests WHERE selected=1 GROUP BY language
  UNION ALL SELECT 1, 'Total', SUM(label='pure_agent'), COUNT(DISTINCT repo) FROM pull_requests WHERE selected=1
) ORDER BY ord;
