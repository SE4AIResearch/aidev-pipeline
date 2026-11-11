-- Table 10: RefactoringMiner results, pure human
-- Run:  sqlite3 -header -column data/refminer_v3.db < sql/table_10_refactoringminer_results_pure_human.sql

-- Analysed = RefactoringMiner finished (status ok) and commit rows exist. '% with >=1 refactoring' and the mean are per PR;
-- the last row is per commit. Repositories do not subtract: one repository can have both analysed and unanalysed PRs.
WITH c AS (SELECT pr_id, COUNT(*) AS nc, SUM(n_refactorings) AS nref, SUM(n_refactorings>0) AS cw FROM commits GROUP BY pr_id),
a AS (SELECT p.pr_id, p.label, p.repo, p.language, p.merge_status, c.nc, c.nref, c.cw
      FROM pull_requests p JOIN c USING (pr_id) WHERE p.status='ok' AND p.selected=1 AND p.label IN ('pure_human')),
s AS (SELECT pr_id, repo FROM pull_requests WHERE selected=1 AND label='pure_human'),
res AS (
  SELECT 1 AS ord, 'Selected for RM (Table 9)' AS grp, COUNT(*) AS n, COUNT(DISTINCT repo) AS repos, NULL AS pct, NULL AS mean FROM s
  UNION ALL SELECT 2, 'Not analysed (no RM results)', -COUNT(*), COUNT(DISTINCT repo), NULL, NULL FROM s WHERE pr_id NOT IN (SELECT pr_id FROM a)
  UNION ALL SELECT 3, 'Analysed pure human PRs', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a
  UNION ALL SELECT 4, 'Merged', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a WHERE merge_status='merged'
  UNION ALL SELECT 5, 'Unmerged', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a WHERE merge_status='unmerged'
  UNION ALL SELECT 6, 'Java', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a WHERE language='Java'
  UNION ALL SELECT 7, 'Kotlin', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a WHERE language='Kotlin'
  UNION ALL SELECT 8, 'Python', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a WHERE language='Python'
  UNION ALL SELECT 9, 'TypeScript', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a WHERE language='TypeScript'
  UNION ALL SELECT 10, 'JavaScript', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a WHERE language='JavaScript'
  UNION ALL SELECT 11, 'C', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a WHERE language='C'
  UNION ALL SELECT 12, 'C++', COUNT(*), COUNT(DISTINCT repo), ROUND(100.0*SUM(nref>0)/COUNT(*),1), ROUND(1.0*SUM(nref)/COUNT(*),2) FROM a WHERE language='C++'
  UNION ALL SELECT 13, 'All commits (mean per commit)', SUM(nc), COUNT(DISTINCT repo), ROUND(100.0*SUM(cw)/SUM(nc),1), ROUND(1.0*SUM(nref)/SUM(nc),2) FROM a
)
SELECT grp AS "Group", n AS "PRs / commits", repos AS "Repositories", pct AS "% with >=1 refactoring", mean AS "Mean refactorings" FROM res ORDER BY ord;
