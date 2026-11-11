-- Table 12: RefactoringMiner results, combined (pure agent vs pure human)
-- Run:  sqlite3 -header -column data/refminer_v3.db < sql/table_12_refactoringminer_results_combined.sql

-- PR level for every row except the last, which is commit level. Gap = agent minus human in percentage points (negative = agents refactor less often).
-- p-values and Cliff's delta are not in SQL: they come from 5_statistics.py / the Statistics page.
WITH c AS (SELECT pr_id, COUNT(*) AS nc, SUM(n_refactorings) AS nref, SUM(n_refactorings>0) AS cw FROM commits GROUP BY pr_id),
a AS (SELECT p.pr_id, p.label, p.repo, p.language, p.merge_status, c.nc, c.nref, c.cw
      FROM pull_requests p JOIN c USING (pr_id) WHERE p.status='ok' AND p.selected=1 AND p.label IN ('pure_agent','pure_human')),
g AS (
  SELECT 1 AS ord, 'All PRs' AS grp, label, repo, nref FROM a
  UNION ALL SELECT 2, 'Merged', label, repo, nref FROM a WHERE merge_status='merged'
  UNION ALL SELECT 3, 'Unmerged', label, repo, nref FROM a WHERE merge_status='unmerged'
  UNION ALL SELECT 4, 'Java', label, repo, nref FROM a WHERE language='Java'
  UNION ALL SELECT 5, 'Kotlin', label, repo, nref FROM a WHERE language='Kotlin'
  UNION ALL SELECT 6, 'Python', label, repo, nref FROM a WHERE language='Python'
  UNION ALL SELECT 7, 'TypeScript', label, repo, nref FROM a WHERE language='TypeScript'
  UNION ALL SELECT 8, 'JavaScript', label, repo, nref FROM a WHERE language='JavaScript'
  UNION ALL SELECT 9, 'C', label, repo, nref FROM a WHERE language='C'
  UNION ALL SELECT 10, 'C++', label, repo, nref FROM a WHERE language='C++'
),
x AS (
  SELECT ord, grp,
         SUM(label='pure_agent') AS an, SUM(label='pure_human') AS hn,
         COUNT(DISTINCT CASE WHEN label='pure_agent' THEN repo END) AS ar, COUNT(DISTINCT CASE WHEN label='pure_human' THEN repo END) AS hr,
         ROUND(100.0*SUM(label='pure_agent' AND nref>0)/SUM(label='pure_agent'),1) AS ap, ROUND(100.0*SUM(label='pure_human' AND nref>0)/SUM(label='pure_human'),1) AS hp,
         ROUND(1.0*SUM(CASE WHEN label='pure_agent' THEN nref END)/SUM(label='pure_agent'),2) AS am, ROUND(1.0*SUM(CASE WHEN label='pure_human' THEN nref END)/SUM(label='pure_human'),2) AS hm
  FROM g GROUP BY ord, grp
  UNION ALL
  SELECT 20, 'All commits',
         SUM(CASE WHEN label='pure_agent' THEN nc END), SUM(CASE WHEN label='pure_human' THEN nc END),
         COUNT(DISTINCT CASE WHEN label='pure_agent' THEN repo END), COUNT(DISTINCT CASE WHEN label='pure_human' THEN repo END),
         ROUND(100.0*SUM(CASE WHEN label='pure_agent' THEN cw END)/SUM(CASE WHEN label='pure_agent' THEN nc END),1),
         ROUND(100.0*SUM(CASE WHEN label='pure_human' THEN cw END)/SUM(CASE WHEN label='pure_human' THEN nc END),1),
         ROUND(1.0*SUM(CASE WHEN label='pure_agent' THEN nref END)/SUM(CASE WHEN label='pure_agent' THEN nc END),2),
         ROUND(1.0*SUM(CASE WHEN label='pure_human' THEN nref END)/SUM(CASE WHEN label='pure_human' THEN nc END),2)
  FROM a
)
SELECT grp AS "Group", an AS "Agent n", hn AS "Human n", ar AS "Agent repos", hr AS "Human repos",
       ap AS "Agent % >=1", hp AS "Human % >=1", ROUND(ap-hp,1) AS "Gap (pp)", am AS "Agent mean", hm AS "Human mean"
FROM x ORDER BY ord;
