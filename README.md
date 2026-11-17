# AiDev-v3 — Agent vs Human refactoring study (RefactoringMiner 3.1.6), pipeline v6

**Status:** the v6 code is complete and tested offline. The v6 run on the real data has NOT been done yet, so `results/` holds the previous (v5) run and its numbers will change (merge commits are now counted for authorship, Human needs a verified commit set, cross-cohort conflicts are handled). Start with `docs/RUN_PLAN.md`; the answer to the 7 review items is `docs/REVIEW_RESPONSE.md`.

## The one supported route
`labels/scripts/classify.py` → `tools/build_snapshot.py` → `pipeline/3_run_refminer.py` → `pipeline/4_build_db.py` → `tools/build_tables.py` → `tools/verify_tables_1_8.py` + `verify_tables_9_12.py` → `tools/collect_on_jarvis.sh`.
- Contribution set (all validated PR commits, merges included) classifies authorship; measurement set (single-parent commits by parent count) feeds RefactoringMiner.
- Unit of analysis: unique GitHub PR (`owner/repo#number`); source ids kept. Cross-cohort conflicts stop the build (`--conflicts exclude` to drop and report them).
- Everything downstream reads one snapshot database with a manifest (sha256 of inputs/outputs).

## Folders
- `labels/` classification (README, scripts, tests) · `pipeline/` RM runner, loader, UI, snapshot DB location · `sql/` Tables 1–12 · `tools/` snapshot builder, table builder, verifiers, tests, bundle script · `docs/` run plan + review response · `results/` previous-run outputs (to be replaced).

## Tests (all offline)
`python3 labels/tests/test_cases.py; python3 labels/tests/test_verifier.py; python3 tools/test_build_snapshot.py; python3 tools/test_chain.py; python3 tools/test_runner.py` (needs pandas, git).

