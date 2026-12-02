-- Table 6: Agent PRs by commit
-- Run:  sqlite3 -header -column pipeline/data/refminer_v3.db < sql/table_06_agent_prs_by_commit.sql

-- Only PRs that RefactoringMiner analysed (status ok and commit rows stored) have a commit count.
WITH c AS (SELECT pr_id, COUNT(*) AS nc FROM commits GROUP BY pr_id),
a AS (SELECT p.pr_id, p.repo, c.nc,
             CASE WHEN c.nc=1 THEN 1 WHEN c.nc BETWEEN 2 AND 5 THEN 2 WHEN c.nc BETWEEN 6 AND 20 THEN 3
                  WHEN c.nc BETWEEN 21 AND 50 THEN 4 ELSE 5 END AS b
      FROM pull_requests p JOIN c USING (pr_id) WHERE p.status IN ('ok','partial') AND p.label='pure_agent')
SELECT item AS "PR size / commit measure", v AS "PRs / value", pct AS "% of PRs", repos AS "Repositories"
FROM (
  SELECT b AS ord, CASE b WHEN 1 THEN '1 commit' WHEN 2 THEN '2–5 commits' WHEN 3 THEN '6–20 commits' WHEN 4 THEN '21–50 commits' ELSE 'Not in a size bucket' END AS item,
         COUNT(*) AS v, ROUND(100.0*COUNT(*)/(SELECT COUNT(*) FROM a),1) AS pct, COUNT(DISTINCT repo) AS repos
  FROM a GROUP BY b
  UNION ALL SELECT 6,'Total PRs', COUNT(*), 100, COUNT(DISTINCT repo) FROM a
  UNION ALL SELECT 7,'Total commits', SUM(nc), NULL, COUNT(DISTINCT repo) FROM a
  UNION ALL SELECT 8,'Commits per PR (mean)', ROUND(1.0*SUM(nc)/COUNT(*),1), NULL, NULL FROM a
) ORDER BY ord;
