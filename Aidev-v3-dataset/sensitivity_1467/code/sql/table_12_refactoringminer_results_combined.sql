-- Table 12: RefactoringMiner results per language, Agent and Human PRs together
-- Run:  sqlite3 -header -column pipeline/data/refminer_v3.db < sql/table_12_refactoringminer_results_combined.sql

-- One block per language (and a final "All languages" block): total analysed PRs, total commits, and the 10 most frequent refactoring types
-- with their count and share of that language's refactorings. Only analysed PRs count (status ok with every measurement commit loaded, or partial using only the commits that passed);
-- PRs without a complete result are not zero-refactoring PRs and are not in any number here. Ties in the ranking are broken by type name.
WITH a AS (SELECT pr_id, language FROM pull_requests WHERE selected=1 AND analysed=1 AND status IN ('ok','partial') AND label IN ('pure_agent','pure_human')),
g AS (SELECT pr_id, language AS lang FROM a UNION ALL SELECT pr_id, 'All languages' FROM a),
np AS (SELECT lang, COUNT(*) AS n_pr FROM g GROUP BY lang),
nc AS (SELECT g.lang, COUNT(*) AS n_c FROM g JOIN commits c ON c.pr_id = g.pr_id GROUP BY g.lang),
nr AS (SELECT g.lang, r.type AS t, COUNT(*) AS n FROM g JOIN refactorings r ON r.pr_id = g.pr_id GROUP BY g.lang, r.type),
tot AS (SELECT lang, SUM(n) AS tn FROM nr GROUP BY lang),
rk AS (SELECT lang, t, n, ROW_NUMBER() OVER (PARTITION BY lang ORDER BY n DESC, t) AS rnk FROM nr)
SELECT np.lang AS "Language", np.n_pr AS "Total PRs", COALESCE(nc.n_c, 0) AS "Total commits",
       rk.rnk AS "Rank", rk.t AS "Refactoring type", rk.n AS "Count", ROUND(100.0 * rk.n / tot.tn, 1) AS "% of refactorings"
FROM np LEFT JOIN nc ON nc.lang = np.lang LEFT JOIN tot ON tot.lang = np.lang LEFT JOIN rk ON rk.lang = np.lang AND rk.rnk <= 10
ORDER BY CASE np.lang WHEN 'Java' THEN 1 WHEN 'Kotlin' THEN 2 WHEN 'Python' THEN 3 WHEN 'TypeScript' THEN 4 WHEN 'JavaScript' THEN 5 WHEN 'C' THEN 6 WHEN 'C++' THEN 7 WHEN 'All languages' THEN 9 ELSE 8 END, np.lang, rk.rnk;
